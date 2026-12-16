"""Authentication routes: register, login, Google Sign-In, and current user."""

import os
import secrets
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status
from google.auth.transport import requests as google_requests
from google.oauth2 import id_token as google_id_token
from sqlalchemy.orm import Session

from backend.auth import create_access_token, get_current_user, hash_password, verify_password
from backend.database import get_db
from backend.models import Location, User, UserPreference
from backend.schemas import GoogleAuthRequest, TokenResponse, UserLogin, UserOut, UserRegister

router = APIRouter(prefix="/api/auth", tags=["Authentication"])

_GOOGLE_CLIENT_ID_FILE = (
    Path(__file__).resolve().parent.parent.parent / "database" / "google_client_id.txt"
)


def _get_google_client_id() -> Optional[str]:
    env_cid = os.getenv("GOOGLE_CLIENT_ID", "").strip().strip('"').strip("'")
    if env_cid:
        return env_cid
    if _GOOGLE_CLIENT_ID_FILE.exists():
        for raw_line in _GOOGLE_CLIENT_ID_FILE.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip().strip('"').strip("'")
            if line and not line.startswith("#"):
                return line
    return None


def _ensure_user_preferences(db: Session, user_id: int) -> None:
    if db.query(UserPreference).filter(UserPreference.user_id == user_id).first():
        return
    default_loc = db.query(Location).order_by(Location.id.asc()).first()
    db.add(
        UserPreference(
            user_id=user_id,
            preferred_location_id=default_loc.id if default_loc else None,
            alert_threshold="Medium",
            email_notifications=True,
            temperature_unit="C",
        )
    )
    db.commit()


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
def register(payload: UserRegister, db: Session = Depends(get_db)):
    """Register a new user account and initialize default preferences."""
    normalized_email = payload.email.strip().lower()
    existing = db.query(User).filter(User.email == normalized_email).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists.",
        )

    user = User(
        full_name=payload.full_name,
        email=normalized_email,
        hashed_password=hash_password(payload.password),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    default_loc = db.query(Location).order_by(Location.id.asc()).first()
    pref = UserPreference(
        user_id=user.id,
        preferred_location_id=default_loc.id if default_loc else None,
        alert_threshold="Medium",
        email_notifications=True,
        temperature_unit="C",
    )
    db.add(pref)
    db.commit()

    token = create_access_token(user_id=user.id, email=user.email)
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.post("/login", response_model=TokenResponse)
def login(payload: UserLogin, db: Session = Depends(get_db)):
    """Authenticate an existing user and issue a bearer JWT."""
    normalized_email = payload.email.strip().lower()
    user = db.query(User).filter(User.email == normalized_email).first()
    if not user or not verify_password(payload.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid email or password.",
        )
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated.",
        )

    token = create_access_token(user_id=user.id, email=user.email)
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.get("/google-config")
def get_google_auth_config():
    """Return public Google OAuth Client ID status for the Login/Register UI."""
    client_id = _get_google_client_id()
    return {"enabled": bool(client_id), "client_id": client_id}


@router.post("/google", response_model=TokenResponse)
def google_sign_in(payload: GoogleAuthRequest, db: Session = Depends(get_db)):
    """Verify a Google Identity Services ID token and sign in or register the user."""
    client_id = _get_google_client_id()
    if not client_id:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=(
                "Google Sign-In is not configured yet. Add your Google OAuth Web Client ID "
                "to database/google_client_id.txt or set the GOOGLE_CLIENT_ID environment variable."
            ),
        )

    try:
        id_info = google_id_token.verify_oauth2_token(
            payload.credential,
            google_requests.Request(),
            client_id,
        )
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Invalid Google sign-in token: {exc}",
        ) from exc

    email = str(id_info.get("email") or "").strip().lower()
    if not email or not id_info.get("email_verified"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Google account email is missing or not verified.",
        )

    user = db.query(User).filter(User.email == email).first()
    if not user:
        full_name = str(id_info.get("name") or email.split("@")[0]).strip()[:120]
        user = User(
            full_name=full_name if len(full_name) >= 2 else "Google User",
            email=email,
            hashed_password=hash_password(secrets.token_urlsafe(32)),
        )
        db.add(user)
        db.commit()
        db.refresh(user)
        _ensure_user_preferences(db, user.id)
    elif not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Account is deactivated.",
        )

    token = create_access_token(user_id=user.id, email=user.email)
    return TokenResponse(access_token=token, user=UserOut.model_validate(user))


@router.get("/me", response_model=UserOut)
def get_me(current_user: User = Depends(get_current_user)):
    """Return the authenticated user's profile."""
    return current_user
