"""Profile and user preferences routes."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.auth import get_current_user, hash_password, verify_password
from backend.database import get_db
from backend.models import Location, User, UserPreference
from backend.schemas import (
    LocationOut,
    PasswordChange,
    ProfileResponse,
    ProfileUpdate,
    UserOut,
    UserPreferencesOut,
)

router = APIRouter(prefix="/api/profile", tags=["Profile & Settings"])


def _ensure_preferences(db: Session, user: User) -> UserPreference:
    pref = db.query(UserPreference).filter(UserPreference.user_id == user.id).first()
    if not pref:
        default_loc = db.query(Location).order_by(Location.id.asc()).first()
        pref = UserPreference(
            user_id=user.id,
            preferred_location_id=default_loc.id if default_loc else None,
        )
        db.add(pref)
        db.commit()
        db.refresh(pref)
    return pref


def _build_profile_response(db: Session, user: User) -> ProfileResponse:
    pref = _ensure_preferences(db, user)
    pref_loc = None
    if pref.preferred_location_id:
        loc = db.query(Location).filter(Location.id == pref.preferred_location_id).first()
        if loc:
            pref_loc = LocationOut.model_validate(loc)
    return ProfileResponse(
        user=UserOut.model_validate(user),
        preferences=UserPreferencesOut(
            preferred_location_id=pref.preferred_location_id,
            preferred_location=pref_loc,
            alert_threshold=pref.alert_threshold,
            email_notifications=pref.email_notifications,
            temperature_unit=pref.temperature_unit,
        ),
    )


@router.get("", response_model=ProfileResponse)
def get_profile(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Get current user's profile and preferences."""
    return _build_profile_response(db, current_user)


@router.put("", response_model=ProfileResponse)
def update_profile(
    payload: ProfileUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Update user profile information and application preferences."""
    if payload.full_name is not None:
        current_user.full_name = payload.full_name.strip()

    pref = _ensure_preferences(db, current_user)
    if payload.preferred_location_id is not None:
        loc = db.query(Location).filter(Location.id == payload.preferred_location_id).first()
        if not loc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Preferred location not found.")
        pref.preferred_location_id = loc.id
    if payload.alert_threshold is not None:
        pref.alert_threshold = payload.alert_threshold
    if payload.email_notifications is not None:
        pref.email_notifications = payload.email_notifications
    if payload.temperature_unit is not None:
        pref.temperature_unit = payload.temperature_unit

    db.commit()
    db.refresh(current_user)
    return _build_profile_response(db, current_user)


@router.put("/password")
def change_password(
    payload: PasswordChange,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Change user password after verifying the current password."""
    if not verify_password(payload.current_password, current_user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Current password is incorrect.",
        )

    current_user.hashed_password = hash_password(payload.new_password)
    db.commit()
    return {"message": "Password updated successfully."}
