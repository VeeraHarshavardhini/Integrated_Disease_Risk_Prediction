"""Pydantic request and response schemas for API validation."""

from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, EmailStr, Field, field_validator


# --- Authentication & Profile ---

class UserRegister(BaseModel):
    full_name: str = Field(..., min_length=2, max_length=120)
    email: EmailStr
    password: str = Field(..., min_length=8, max_length=72)
    confirm_password: str = Field(..., min_length=8, max_length=72)

    @field_validator("full_name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        cleaned = v.strip()
        if len(cleaned) < 2:
            raise ValueError("Full name must contain at least 2 characters.")
        return cleaned

    @field_validator("confirm_password")
    @classmethod
    def passwords_match(cls, v: str, info) -> str:
        if "password" in info.data and v != info.data["password"]:
            raise ValueError("Passwords do not match.")
        return v


class UserLogin(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=1, max_length=72)


class GoogleAuthRequest(BaseModel):
    credential: str = Field(..., min_length=10)


class LocationOut(BaseModel):
    id: int
    name: str
    display_name: str
    latitude: float
    longitude: float
    country: Optional[str] = None
    state: Optional[str] = None
    source: str

    model_config = {"from_attributes": True}


class UserOut(BaseModel):
    id: int
    full_name: str
    email: EmailStr
    is_active: bool
    created_at: datetime

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class UserPreferencesOut(BaseModel):
    preferred_location_id: Optional[int] = None
    preferred_location: Optional[LocationOut] = None
    alert_threshold: str = "Medium"
    email_notifications: bool = True
    temperature_unit: str = "C"


class ProfileResponse(BaseModel):
    user: UserOut
    preferences: UserPreferencesOut


class ProfileUpdate(BaseModel):
    full_name: Optional[str] = Field(None, min_length=2, max_length=120)
    preferred_location_id: Optional[int] = None
    alert_threshold: Optional[str] = Field(None, pattern="^(Low|Medium|High)$")
    email_notifications: Optional[bool] = None
    temperature_unit: Optional[str] = Field(None, pattern="^(C|F)$")


class PasswordChange(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=72)
    new_password: str = Field(..., min_length=8, max_length=72)
    confirm_new_password: str = Field(..., min_length=8, max_length=72)

    @field_validator("confirm_new_password")
    @classmethod
    def match_new_passwords(cls, v: str, info) -> str:
        if "new_password" in info.data and v != info.data["new_password"]:
            raise ValueError("New passwords do not match.")
        return v


# --- Locations ---

class LocationCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    display_name: str = Field(..., min_length=1, max_length=300)
    latitude: float = Field(..., ge=-90.0, le=90.0)
    longitude: float = Field(..., ge=-180.0, le=180.0)
    country: Optional[str] = None
    state: Optional[str] = None
    source: str = "nominatim"


# --- Predictions ---

SUPPORTED_DISEASES = [
    "Dengue",
    "Malaria",
    "Chikungunya",
    "Cholera",
    "Acute Diarrheal Diseases",
    "Influenza",
    "Respiratory Infections",
    "COVID-19",
    "RSV",
    "HMPV",
    "Nipah",
    "Mpox",
    "Asthma/COPD risk",
    "Heat-related illness",
]

ADVISORY_VIRUSES = {"HMPV", "Nipah", "Mpox"}


class PredictionRequest(BaseModel):
    location_id: int = Field(..., gt=0)
    disease_name: str
    prediction_period: str = Field("current", pattern="^(current|24h_forecast|7d_outlook)$")

    @field_validator("disease_name")
    @classmethod
    def validate_disease(cls, v: str) -> str:
        if v not in SUPPORTED_DISEASES:
            raise ValueError(f"Unsupported disease. Choose one of: {', '.join(SUPPORTED_DISEASES)}")
        return v


class ContributingFactor(BaseModel):
    feature: str
    value: str
    impact: str


class PredictionOut(BaseModel):
    id: int
    location_id: int
    location_name: str
    disease_name: str
    prediction_period: str
    risk_level: str
    confidence_score: Optional[float]
    model_used: str
    input_summary: Dict[str, Any]
    explanation: str
    contributing_factors: List[ContributingFactor]
    recommendations: List[str]
    data_limitations: str
    epidemiological_available: bool
    created_at: datetime
    generated_alert_id: Optional[int] = None


# --- Alerts ---

class AlertOut(BaseModel):
    id: int
    location_id: int
    location_name: str
    prediction_id: Optional[int] = None
    title: str
    disease_or_factor: str
    severity: str
    reason: str
    recommendations: List[str]
    is_read: bool
    created_at: datetime
