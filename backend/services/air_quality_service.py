"""Open-Meteo Air Quality API client and EPA AQI categorization."""

from datetime import datetime, timezone
import time
from typing import Any, Dict, List, Optional, Tuple
import httpx

OPEN_METEO_AIR_QUALITY_URL = "https://air-quality-api.open-meteo.com/v1/air-quality"
_AQ_CACHE: Dict[Tuple[float, float, int], Tuple[float, Dict[str, Any]]] = {}
_AQ_CACHE_TTL = 180.0
_HTTP_CLIENT: Optional[httpx.AsyncClient] = None


def _get_client() -> httpx.AsyncClient:
    """Reuse a persistent AsyncClient for connection pooling and faster TLS."""
    global _HTTP_CLIENT
    if _HTTP_CLIENT is None or _HTTP_CLIENT.is_closed:
        _HTTP_CLIENT = httpx.AsyncClient(timeout=12.0)
    return _HTTP_CLIENT


class AirQualityServiceError(Exception):
    """Raised when Open-Meteo Air Quality API fails or returns invalid data."""


def classify_us_aqi(aqi: Optional[float]) -> Dict[str, str]:
    """Return official US EPA Air Quality category and risk tier."""
    if aqi is None:
        return {"category": "Unavailable", "risk_tier": "Unknown"}
    val = float(aqi)
    if val <= 50:
        return {"category": "Good", "risk_tier": "Low Risk"}
    if val <= 100:
        return {"category": "Moderate", "risk_tier": "Moderate Risk"}
    if val <= 150:
        return {"category": "Unhealthy for Sensitive Groups", "risk_tier": "Moderate Risk"}
    if val <= 200:
        return {"category": "Unhealthy", "risk_tier": "High Risk"}
    if val <= 300:
        return {"category": "Very Unhealthy", "risk_tier": "High Risk"}
    return {"category": "Hazardous", "risk_tier": "High Risk"}


async def fetch_air_quality(
    latitude: float,
    longitude: float,
    forecast_days: int = 5,
) -> Dict[str, Any]:
    """Fetch live air quality metrics and hourly trends from Open-Meteo (with short TTL cache)."""
    days = max(1, min(int(forecast_days), 5))
    cache_key = (round(float(latitude), 3), round(float(longitude), 3), days)
    now = time.monotonic()
    cached = _AQ_CACHE.get(cache_key)
    if cached and cached[0] > now:
        return cached[1]

    params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": ",".join([
            "us_aqi",
            "european_aqi",
            "pm10",
            "pm2_5",
            "nitrogen_dioxide",
            "ozone",
            "carbon_monoxide",
            "sulphur_dioxide",
        ]),
        "hourly": ",".join([
            "us_aqi",
            "european_aqi",
            "pm2_5",
            "pm10",
            "nitrogen_dioxide",
            "ozone",
        ]),
        "forecast_days": days,
        "timezone": "auto",
    }

    try:
        client = _get_client()
        response = await client.get(OPEN_METEO_AIR_QUALITY_URL, params=params)
        response.raise_for_status()
        raw = response.json()
    except httpx.HTTPError as exc:
        raise AirQualityServiceError(f"Open-Meteo Air Quality API request failed: {exc}") from exc
    except ValueError as exc:
        raise AirQualityServiceError("Open-Meteo Air Quality API returned malformed JSON.") from exc

    current_raw = raw.get("current") or {}
    hourly_raw = raw.get("hourly") or {}
    us_aqi = current_raw.get("us_aqi")
    aqi_info = classify_us_aqi(us_aqi)

    pollutants = {
        "pm2_5": current_raw.get("pm2_5"),
        "pm10": current_raw.get("pm10"),
        "nitrogen_dioxide": current_raw.get("nitrogen_dioxide"),
        "ozone": current_raw.get("ozone"),
        "carbon_monoxide": current_raw.get("carbon_monoxide"),
        "sulphur_dioxide": current_raw.get("sulphur_dioxide"),
    }

    result = {
        "source": "Open-Meteo Air Quality API",
        "latitude": raw.get("latitude", latitude),
        "longitude": raw.get("longitude", longitude),
        "timezone": raw.get("timezone", "UTC"),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "units": raw.get("current_units", {}),
        "current": {
            "time": current_raw.get("time"),
            "us_aqi": us_aqi,
            "european_aqi": current_raw.get("european_aqi"),
            "category": aqi_info["category"],
            "risk_tier": aqi_info["risk_tier"],
            **pollutants,
        },
        "hourly": {
            "time": hourly_raw.get("time", []),
            "us_aqi": hourly_raw.get("us_aqi", []),
            "european_aqi": hourly_raw.get("european_aqi", []),
            "pm2_5": hourly_raw.get("pm2_5", []),
            "pm10": hourly_raw.get("pm10", []),
            "nitrogen_dioxide": hourly_raw.get("nitrogen_dioxide", []),
            "ozone": hourly_raw.get("ozone", []),
        },
    }
    _AQ_CACHE[cache_key] = (time.monotonic() + _AQ_CACHE_TTL, result)
    return result


def _safe_mean(values: List[Optional[float]]) -> Optional[float]:
    clean = [float(v) for v in values if v is not None]
    return round(sum(clean) / len(clean), 2) if clean else None


def _find_current_hour_index(hourly_times: List[str], current_time: Optional[str]) -> int:
    if not hourly_times or not current_time:
        return 0
    hour_prefix = str(current_time)[:13]
    for idx, t in enumerate(hourly_times):
        if str(t).startswith(hour_prefix):
            return idx
    return 0


def _first_not_none(*values: Optional[float]) -> Optional[float]:
    for val in values:
        if val is not None:
            return val
    return None


def summarize_air_quality_for_period(aq_data: Dict[str, Any], period: str) -> Dict[str, Optional[float]]:
    """Aggregate air quality parameters for current, 24h_forecast, or 7d_outlook."""
    current = aq_data.get("current", {})
    hourly = aq_data.get("hourly", {})

    if period == "current":
        return {
            "us_aqi": current.get("us_aqi"),
            "pm2_5": current.get("pm2_5"),
            "pm10": current.get("pm10"),
            "nitrogen_dioxide": current.get("nitrogen_dioxide"),
            "ozone": current.get("ozone"),
        }

    start_idx = _find_current_hour_index(hourly.get("time") or [], current.get("time"))
    limit = 24 if period == "24h_forecast" else 120
    end_idx = start_idx + limit
    return {
        "us_aqi": _first_not_none(_safe_mean((hourly.get("us_aqi") or [])[start_idx:end_idx]), current.get("us_aqi")),
        "pm2_5": _first_not_none(_safe_mean((hourly.get("pm2_5") or [])[start_idx:end_idx]), current.get("pm2_5")),
        "pm10": _first_not_none(_safe_mean((hourly.get("pm10") or [])[start_idx:end_idx]), current.get("pm10")),
        "nitrogen_dioxide": _first_not_none(_safe_mean((hourly.get("nitrogen_dioxide") or [])[start_idx:end_idx]), current.get("nitrogen_dioxide")),
        "ozone": _first_not_none(_safe_mean((hourly.get("ozone") or [])[start_idx:end_idx]), current.get("ozone")),
    }
