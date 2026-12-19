"""Prediction History REST API routes."""

from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.auth import get_current_user
from backend.database import get_db
from backend.models import Location, Prediction, User
from backend.schemas import PredictionOut
from backend.services.prediction_service import serialize_prediction

router = APIRouter(prefix="/api/history", tags=["Prediction History"])


class BulkDeleteRequest(BaseModel):
    ids: List[int] = Field(..., min_length=1, max_length=500)


@router.get("", response_model=List[PredictionOut])
def list_prediction_history(
    search: Optional[str] = Query(None),
    disease: Optional[str] = Query(None),
    location_id: Optional[int] = Query(None),
    risk_level: Optional[str] = Query(None),
    prediction_period: Optional[str] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Retrieve stored prediction history for the logged-in user with filters."""
    query = (
        db.query(Prediction, Location.display_name)
        .join(Location, Prediction.location_id == Location.id)
        .filter(Prediction.user_id == current_user.id)
    )

    if search:
        term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Prediction.disease_name.ilike(term),
                Location.display_name.ilike(term),
                Prediction.explanation.ilike(term),
            )
        )
    if disease:
        query = query.filter(Prediction.disease_name == disease)
    if location_id:
        query = query.filter(Prediction.location_id == location_id)
    if risk_level:
        query = query.filter(Prediction.risk_level == risk_level)
    if prediction_period:
        query = query.filter(Prediction.prediction_period == prediction_period)
    if date_from:
        try:
            dt_from = datetime.fromisoformat(date_from)
            query = query.filter(Prediction.created_at >= dt_from)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid date_from format (use YYYY-MM-DD).") from exc
    if date_to:
        try:
            dt_to = datetime.fromisoformat(f"{date_to}T23:59:59") if len(date_to) == 10 else datetime.fromisoformat(date_to)
            query = query.filter(Prediction.created_at <= dt_to)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid date_to format (use YYYY-MM-DD).") from exc

    rows = query.order_by(Prediction.created_at.desc(), Prediction.id.desc()).limit(limit).all()
    return [serialize_prediction(pred, loc_name) for pred, loc_name in rows]


@router.get("/{prediction_id}", response_model=PredictionOut)
def get_prediction_detail(
    prediction_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Retrieve details of a single prediction record."""
    row = (
        db.query(Prediction, Location.display_name)
        .join(Location, Prediction.location_id == Location.id)
        .filter(Prediction.id == prediction_id, Prediction.user_id == current_user.id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prediction record not found.")
    return serialize_prediction(row[0], row[1])


@router.post("/bulk-delete")
def bulk_delete_prediction_records(
    payload: BulkDeleteRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete multiple prediction records belonging to the logged-in user."""
    deleted_count = (
        db.query(Prediction)
        .filter(Prediction.user_id == current_user.id, Prediction.id.in_(payload.ids))
        .delete(synchronize_session=False)
    )
    db.commit()
    return {"deleted_count": int(deleted_count)}


@router.delete("/{prediction_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_prediction_record(
    prediction_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete a prediction record from SQLite."""
    pred = db.query(Prediction).filter(Prediction.id == prediction_id, Prediction.user_id == current_user.id).first()
    if not pred:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Prediction record not found.")
    db.delete(pred)
    db.commit()
