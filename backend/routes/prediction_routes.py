"""Disease risk prediction and ML model metadata routes."""

from typing import Dict
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.auth import get_current_user
from backend.database import get_db
from backend.ml.hmis_loader import inspect_hmis_files
from backend.ml.predict import load_model_metrics
from backend.models import Location, Prediction, User
from backend.schemas import ADVISORY_VIRUSES, PredictionOut, PredictionRequest, SUPPORTED_DISEASES
from backend.services.prediction_service import (
    execute_prediction,
    scan_location_present_and_future,
    serialize_prediction,
)

router = APIRouter(prefix="/api/predictions", tags=["Disease Risk Prediction"])


@router.get("/models-status")
def get_models_status(_current_user: User = Depends(get_current_user)):
    """Return availability and real evaluation metrics for each trained disease model."""
    metrics_data = load_model_metrics()
    models = metrics_data.get("models") or {}
    hmis_info = inspect_hmis_files()

    disease_status = {}
    for disease in SUPPORTED_DISEASES:
        if disease in ADVISORY_VIRUSES:
            disease_status[disease] = {
                "available": True,
                "is_advisory": True,
                "selected_algorithm": "Surveillance & Climate Rules (Non-ML)",
                "metrics": None,
                "model_comparison": None,
                "dataset_source": "Environmental & Local HMIS Surveillance Rules",
                "total_samples": None,
                "feature_names": ["temperature_mean_c", "relative_humidity", "precipitation_mm", "us_aqi"],
                "limitations": "Advisory rule-based assessment (no open historical climate ML dataset available).",
            }
            continue

        meta = models.get(disease)
        disease_status[disease] = {
            "available": bool(meta),
            "is_advisory": False,
            "selected_algorithm": meta.get("selected_algorithm") if meta else None,
            "metrics": meta.get("metrics") if meta else None,
            "model_comparison": meta.get("model_comparison") if meta else None,
            "dataset_source": meta.get("dataset_source") if meta else None,
            "total_samples": meta.get("total_samples") if meta else None,
            "feature_names": meta.get("feature_names") if meta else None,
            "limitations": meta.get("limitations") if meta else "Model not yet trained.",
        }

    return {
        "trained_at": metrics_data.get("trained_at"),
        "supported_diseases": SUPPORTED_DISEASES,
        "models": disease_status,
        "hmis_local_data": hmis_info,
    }


@router.post("/run", response_model=PredictionOut, status_code=status.HTTP_201_CREATED)
async def run_prediction(
    payload: PredictionRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Run trained ML risk classification for a selected location and disease."""
    location = db.query(Location).filter(Location.id == payload.location_id).first()
    if not location:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Selected location not found.")

    return await execute_prediction(
        db=db,
        user=current_user,
        location=location,
        disease_name=payload.disease_name,
        prediction_period=payload.prediction_period,
    )


@router.post("/scan-location")
async def scan_location(
    location_id: int = Query(..., gt=0),
    force: bool = Query(False),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Automatically run Present (current) and Future (7-day) ML risk scan + climate alerts for a location."""
    location = db.query(Location).filter(Location.id == location_id).first()
    if not location:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Location not found.")

    return await scan_location_present_and_future(
        db=db,
        user=current_user,
        location=location,
        force=force,
    )


@router.get("/latest-by-location")
def latest_predictions_by_location(
    location_id: int = Query(..., gt=0),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return the user's latest prediction (present & future) for each supported disease at a location."""
    location = db.query(Location).filter(Location.id == location_id).first()
    if not location:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Location not found.")

    rows = (
        db.query(Prediction)
        .filter(
            Prediction.user_id == current_user.id,
            Prediction.location_id == location_id,
        )
        .order_by(Prediction.created_at.desc(), Prediction.id.desc())
        .all()
    )

    latest_map: Dict[str, dict] = {}
    present_map: Dict[str, dict] = {}
    future_map: Dict[str, dict] = {}

    for row in rows:
        serialized = serialize_prediction(row, location.display_name)
        if row.disease_name not in latest_map:
            latest_map[row.disease_name] = serialized
        if row.prediction_period == "current" and row.disease_name not in present_map:
            present_map[row.disease_name] = serialized
        if row.prediction_period in ("7d_outlook", "24h_forecast") and row.disease_name not in future_map:
            future_map[row.disease_name] = serialized

    return {
        "location_id": location_id,
        "location_name": location.display_name,
        "predictions": {disease: latest_map.get(disease) for disease in SUPPORTED_DISEASES},
        "present": {disease: present_map.get(disease) for disease in SUPPORTED_DISEASES},
        "future": {disease: future_map.get(disease) for disease in SUPPORTED_DISEASES},
    }
