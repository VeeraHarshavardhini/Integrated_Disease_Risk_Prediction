"""Location management, Open-Meteo Weather, and Air Quality API routes."""

import asyncio
from typing import List
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.auth import get_current_user
from backend.database import get_db
from backend.models import Location, Prediction, User
from backend.schemas import LocationCreate, LocationOut
from backend.services.air_quality_service import AirQualityServiceError, fetch_air_quality
from backend.services.location_service import (
    LocationServiceError,
    fetch_nearby_places,
    reverse_geocode_nominatim,
    search_locations_nominatim,
)
from backend.services.weather_service import WeatherServiceError, fetch_weather

router = APIRouter(prefix="/api", tags=["Locations & Environmental Monitoring"])

# A place searched again (map click, header search, dashboard search) often comes back from
# Nominatim with slightly different coordinates. Without these rules it was saved as a NEW
# location every time, which split one place's history across several location ids.
COORD_MATCH_DEG = 0.002   # ~200 m  -> same spot
NAME_MATCH_DEG = 0.08     # ~9 km   -> same-named place = same place


def find_existing_location(db: Session, name: str, lat: float, lon: float):
    """Return the already-saved Location for this place (oldest id wins), or None."""
    nearby = (
        db.query(Location)
        .filter(
            Location.latitude.between(lat - COORD_MATCH_DEG, lat + COORD_MATCH_DEG),
            Location.longitude.between(lon - COORD_MATCH_DEG, lon + COORD_MATCH_DEG),
        )
        .order_by(Location.id.asc())
        .first()
    )
    if nearby:
        return nearby

    clean = (name or "").strip().lower()
    if not clean:
        return None
    return (
        db.query(Location)
        .filter(
            func.lower(Location.name) == clean,
            Location.latitude.between(lat - NAME_MATCH_DEG, lat + NAME_MATCH_DEG),
            Location.longitude.between(lon - NAME_MATCH_DEG, lon + NAME_MATCH_DEG),
        )
        .order_by(Location.id.asc())
        .first()
    )


@router.get("/locations", response_model=List[LocationOut])
def list_locations(
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    """Return all saved/preset locations."""
    return db.query(Location).order_by(Location.id.asc()).all()


def _local_matches(db: Session, q: str, limit: int = 5):
    """Instant lookup in saved/preset places (e.g. Benz Circle, Patamata) before any web call."""
    term = q.split(",")[0].strip().lower().replace("%", "").replace("_", "")
    if len(term) < 2:
        return []
    rows = (
        db.query(Location)
        .filter(func.lower(Location.name).like(f"%{term}%"))
        .order_by(Location.id.asc())
        .limit(40)
        .all()
    )
    rows.sort(key=lambda r: (0 if r.name.lower().startswith(term) else 1, len(r.name)))
    return [
        {
            "name": r.name,
            "display_name": r.display_name,
            "latitude": r.latitude,
            "longitude": r.longitude,
            "country": r.country,
            "state": r.state,
            "source": r.source,
        }
        for r in rows[:limit]
    ]


@router.get("/locations/search")
async def search_locations(
    q: str = Query(..., min_length=2, max_length=120),
    limit: int = Query(6, ge=1, le=10),
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    """Search saved places first, then worldwide places via Open-Meteo + Nominatim / OpenStreetMap."""
    try:
        results = await search_locations_nominatim(q, limit=limit, local_results=_local_matches(db, q))
    except LocationServiceError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return {"source": "Saved places + Open-Meteo + Nominatim / OpenStreetMap", "query": q, "results": results}


@router.get("/locations/reverse", response_model=LocationOut)
async def reverse_and_save_location(
    lat: float = Query(..., ge=-90.0, le=90.0),
    lon: float = Query(..., ge=-180.0, le=180.0),
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    """Reverse-geocode a clicked map coordinate or live GPS coordinate and save/return it."""
    existing = find_existing_location(db, "", lat, lon)
    if existing:
        return existing

    geo = await reverse_geocode_nominatim(lat, lon)
    existing = find_existing_location(db, geo["name"], geo["latitude"], geo["longitude"])
    if existing:
        return existing
    loc = Location(
        name=geo["name"],
        display_name=geo["display_name"],
        latitude=geo["latitude"],
        longitude=geo["longitude"],
        country=geo.get("country"),
        state=geo.get("state"),
        source=geo.get("source", "nominatim_map"),
    )
    db.add(loc)
    db.commit()
    db.refresh(loc)
    return loc


@router.get("/locations/nearby")
async def get_nearby_places(
    location_id: int = Query(..., gt=0),
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    """Return nearby neighborhoods, localities, and towns around the selected location."""
    loc = _resolve_location(db, location_id)
    overpass_places = await fetch_nearby_places(
        latitude=loc.latitude,
        longitude=loc.longitude,
        city_name=loc.name,
        state_name=loc.state or "",
        country_name=loc.country or "India",
    )

    # Supplement with any saved DB locations within ~35 km if Overpass returned few/none
    if len(overpass_places) < 4:
        nearby_db = (
            db.query(Location)
            .filter(
                Location.id != loc.id,
                Location.latitude.between(loc.latitude - 0.35, loc.latitude + 0.35),
                Location.longitude.between(loc.longitude - 0.35, loc.longitude + 0.35),
            )
            .all()
        )
        seen = {p["short_name"].lower() for p in overpass_places}
        for item in nearby_db:
            short = item.name.split(",")[0].strip()
            if short.lower() in seen:
                continue
            seen.add(short.lower())
            overpass_places.append({
                "id": item.id,
                "name": item.name,
                "short_name": short,
                "place_type": "area",
                "display_name": item.display_name,
                "latitude": item.latitude,
                "longitude": item.longitude,
                "country": item.country,
                "state": item.state,
                "source": item.source,
            })

    return {
        "center": LocationOut.model_validate(loc),
        "nearby_places": overpass_places[:14],
    }


@router.get("/locations/risk-summary")
def list_locations_with_risk(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return saved locations with the user's highest latest saved risk level per location."""
    rank = {"Low": 1, "Medium": 2, "High": 3}
    locations = db.query(Location).order_by(Location.id.asc()).all()
    preds = (
        db.query(Prediction)
        .filter(Prediction.user_id == current_user.id)
        .order_by(Prediction.created_at.desc(), Prediction.id.desc())
        .all()
    )

    latest_per_loc_disease = {}
    for p in preds:
        key = (p.location_id, p.disease_name)
        if key not in latest_per_loc_disease:
            latest_per_loc_disease[key] = p

    loc_summary = {}
    for (loc_id, _dis), p in latest_per_loc_disease.items():
        cur = loc_summary.get(loc_id)
        if not cur or rank.get(p.risk_level, 0) > rank.get(cur["highest_risk"], 0):
            loc_summary[loc_id] = {
                "highest_risk": p.risk_level,
                "top_disease": p.disease_name,
            }

    return [
        {
            "id": loc.id,
            "name": loc.name,
            "display_name": loc.display_name,
            "latitude": loc.latitude,
            "longitude": loc.longitude,
            "country": loc.country,
            "state": loc.state,
            "source": loc.source,
            "highest_risk": (loc_summary.get(loc.id) or {}).get("highest_risk"),
            "top_disease": (loc_summary.get(loc.id) or {}).get("top_disease"),
        }
        for loc in locations
    ]


@router.post("/locations", response_model=LocationOut, status_code=status.HTTP_201_CREATED)
def save_location(
    payload: LocationCreate,
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    """Save a selected Nominatim location into SQLite (reusing the same place if already saved)."""
    existing = find_existing_location(db, payload.name, payload.latitude, payload.longitude)
    if existing:
        return existing

    loc = Location(
        name=payload.name,
        display_name=payload.display_name,
        latitude=payload.latitude,
        longitude=payload.longitude,
        country=payload.country,
        state=payload.state,
        source=payload.source,
    )
    db.add(loc)
    db.commit()
    db.refresh(loc)
    return loc


def _resolve_location(db: Session, location_id: int) -> Location:
    loc = db.query(Location).filter(Location.id == location_id).first()
    if not loc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Location not found.")
    return loc


@router.get("/weather")
async def get_weather(
    location_id: int = Query(..., gt=0),
    forecast_days: int = Query(7, ge=1, le=14),
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    """Fetch live Open-Meteo weather data for a saved location."""
    loc = _resolve_location(db, location_id)
    try:
        data = await fetch_weather(loc.latitude, loc.longitude, forecast_days=forecast_days)
    except WeatherServiceError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return {"location": LocationOut.model_validate(loc), "weather": data}


@router.get("/air-quality")
async def get_air_quality(
    location_id: int = Query(..., gt=0),
    forecast_days: int = Query(5, ge=1, le=5),
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    """Fetch live Open-Meteo air quality data for a saved location."""
    loc = _resolve_location(db, location_id)
    try:
        data = await fetch_air_quality(loc.latitude, loc.longitude, forecast_days=forecast_days)
    except AirQualityServiceError as exc:
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail=str(exc)) from exc
    return {"location": LocationOut.model_validate(loc), "air_quality": data}


@router.get("/monitoring")
async def get_monitoring_bundle(
    location_id: int = Query(..., gt=0),
    forecast_days: int = Query(5, ge=1, le=7),
    db: Session = Depends(get_db),
    _current_user: User = Depends(get_current_user),
):
    """Fetch combined live weather and air quality bundle for Dashboard & Monitoring views."""
    loc = _resolve_location(db, location_id)
    weather_data = None
    air_quality_data = None
    errors = {}

    weather_res, aq_res = await asyncio.gather(
        fetch_weather(loc.latitude, loc.longitude, forecast_days=forecast_days),
        fetch_air_quality(loc.latitude, loc.longitude, forecast_days=min(5, forecast_days)),
        return_exceptions=True,
    )

    if isinstance(weather_res, Exception):
        errors["weather"] = str(weather_res)
    else:
        weather_data = weather_res

    if isinstance(aq_res, Exception):
        errors["air_quality"] = str(aq_res)
    else:
        air_quality_data = aq_res

    if weather_data is None and air_quality_data is None:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"External environmental APIs unavailable: {errors}",
        )

    return {
        "location": LocationOut.model_validate(loc),
        "weather": weather_data,
        "air_quality": air_quality_data,
        "errors": errors,
    }
