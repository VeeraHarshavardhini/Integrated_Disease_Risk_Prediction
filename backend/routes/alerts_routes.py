"""Early Warnings and Alerts REST API routes."""

from datetime import datetime
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.auth import get_current_user
from backend.database import get_db
from backend.models import Alert, Location, User
from backend.schemas import AlertOut
from backend.services.alert_service import serialize_alert

router = APIRouter(prefix="/api/alerts", tags=["Early Warnings & Alerts"])


@router.get("", response_model=List[AlertOut])
def list_alerts(
    severity: Optional[str] = Query(None),
    disease: Optional[str] = Query(None),
    location_id: Optional[int] = Query(None),
    date_from: Optional[str] = Query(None),
    date_to: Optional[str] = Query(None),
    limit: int = Query(100, ge=1, le=500),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Retrieve alerts for the logged-in user with optional filters."""
    query = (
        db.query(Alert, Location.display_name)
        .join(Location, Alert.location_id == Location.id)
        .filter(Alert.user_id == current_user.id)
    )

    if severity:
        query = query.filter(Alert.severity == severity)
    if disease:
        query = query.filter(Alert.disease_or_factor.ilike(f"%{disease}%"))
    if location_id:
        query = query.filter(Alert.location_id == location_id)
    if date_from:
        try:
            dt_from = datetime.fromisoformat(date_from)
            query = query.filter(Alert.created_at >= dt_from)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid date_from format (use YYYY-MM-DD).") from exc
    if date_to:
        try:
            dt_to = datetime.fromisoformat(f"{date_to}T23:59:59") if len(date_to) == 10 else datetime.fromisoformat(date_to)
            query = query.filter(Alert.created_at <= dt_to)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="Invalid date_to format (use YYYY-MM-DD).") from exc

    rows = query.order_by(Alert.created_at.desc(), Alert.id.desc()).limit(limit).all()
    return [serialize_alert(alert, loc_name) for alert, loc_name in rows]


@router.get("/{alert_id}", response_model=AlertOut)
def get_alert_detail(
    alert_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Retrieve details of a specific alert."""
    row = (
        db.query(Alert, Location.display_name)
        .join(Location, Alert.location_id == Location.id)
        .filter(Alert.id == alert_id, Alert.user_id == current_user.id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found.")
    return serialize_alert(row[0], row[1])


@router.patch("/{alert_id}/read", response_model=AlertOut)
def mark_alert_read(
    alert_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Mark an alert as acknowledged/read."""
    row = (
        db.query(Alert, Location.display_name)
        .join(Location, Alert.location_id == Location.id)
        .filter(Alert.id == alert_id, Alert.user_id == current_user.id)
        .first()
    )
    if not row:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found.")
    alert, loc_name = row
    alert.is_read = True
    db.commit()
    db.refresh(alert)
    return serialize_alert(alert, loc_name)


@router.delete("/{alert_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_alert(
    alert_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete an alert belonging to the current user."""
    alert = db.query(Alert).filter(Alert.id == alert_id, Alert.user_id == current_user.id).first()
    if not alert:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alert not found.")
    db.delete(alert)
    db.commit()
