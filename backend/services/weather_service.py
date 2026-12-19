"""Open-Meteo Weather API client and meteorological helpers."""

from datetime import datetime, timezone
import time
from typing import Any, Dict, List, Optional, Tuple
import httpx

OPEN_METEO_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
_WEATHER_CACHE: Dict[Tuple[float, float, int], Tuple[float, Dict[str, Any]]] = {}
_WEATHER_CACHE_TTL = 180.0
_HTTP_CLIENT: Optional[httpx.AsyncClient] = None


def _get_client() -> httpx.AsyncClient:
    """Reuse a persistent AsyncClient for connection pooling and faster TLS."""
    global _HTTP_CLIENT
    if _HTTP_CLIENT is None or _HTTP_CLIENT.is_closed:
        _HTTP_CLIENT = httpx.AsyncClient(timeout=12.0)
    return _HTTP_CLIENT

WMO_WEATHER_CODES: Dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Light freezing drizzle",
    57: "Dense freezing drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Light freezing rain",
    67: "Heavy freezing rain",
    71: "Slight snowfall",
    73: "Moderate snowfall",
    75: "Heavy snowfall",
    77: "Snow grains",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Slight snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


class WeatherServiceError(Exception):
    """Raised when Open-Meteo Weather API fails or returns invalid data."""


def decode_weather_code(code: Optional[int]) -> str:
    """Convert WMO weather interpretation code into a human-readable condition."""
    if code is None:
        return "Unavailable"
    return WMO_WEATHER_CODES.get(int(code), f"Weather code {code}")


async def fetch_weather(
    latitude: float,
    longitude: float,
    forecast_days: int = 7,
) -> Dict[str, Any]:
    """Fetch live current, hourly, and daily weather data from Open-Meteo (with short TTL cache)."""
    days = max(1, min(int(forecast_days), 14))
    cache_key = (round(float(latitude), 3), round(float(longitude), 3), days)
    now = time.monotonic()
    cached = _WEATHER_CACHE.get(cache_key)
    if cached and cached[0] > now:
        return cached[1]

    params = {
        "latitude": latitude,
        "longitude": longitude,
        "current": ",".join([
            "temperature_2m",
            "relative_humidity_2m",
            "apparent_temperature",
            "precipitation",
            "rain",
            "weather_code",
            "surface_pressure",
            "wind_speed_10m",
            "wind_direction_10m",
        ]),
        "hourly": ",".join([
            "temperature_2m",
            "relative_humidity_2m",
            "precipitation",
            "wind_speed_10m",
            "weather_code",
            "uv_index",
        ]),
        "daily": ",".join([
            "temperature_2m_max",
            "temperature_2m_min",
            "precipitation_sum",
            "uv_index_max",
            "wind_speed_10m_max",
            "weather_code",
        ]),
        "forecast_days": days,
        "timezone": "auto",
    }

    try:
        client = _get_client()
        response = await client.get(OPEN_METEO_FORECAST_URL, params=params)
        response.raise_for_status()
        raw = response.json()
    except httpx.HTTPError as exc:
        raise WeatherServiceError(f"Open-Meteo Weather API request failed: {exc}") from exc
    except ValueError as exc:
        raise WeatherServiceError("Open-Meteo Weather API returned malformed JSON.") from exc

    current_raw = raw.get("current") or {}
    hourly_raw = raw.get("hourly") or {}
    daily_raw = raw.get("daily") or {}

    weather_code = current_raw.get("weather_code")
    hourly_times = hourly_raw.get("time") or []
    uv_hourly = hourly_raw.get("uv_index") or []
    cur_idx = _find_current_hour_index(hourly_times, current_raw.get("time"))
    current_uv = uv_hourly[cur_idx] if cur_idx < len(uv_hourly) else None

    current = {
        "time": current_raw.get("time"),
        "temperature_2m": current_raw.get("temperature_2m"),
        "apparent_temperature": current_raw.get("apparent_temperature"),
        "relative_humidity_2m": current_raw.get("relative_humidity_2m"),
        "precipitation": current_raw.get("precipitation"),
        "rain": current_raw.get("rain"),
        "wind_speed_10m": current_raw.get("wind_speed_10m"),
        "wind_direction_10m": current_raw.get("wind_direction_10m"),
        "surface_pressure": current_raw.get("surface_pressure"),
        "uv_index": current_uv,
        "weather_code": weather_code,
        "condition": decode_weather_code(weather_code),
    }

    result = {
        "source": "Open-Meteo Weather Forecast API",
        "latitude": raw.get("latitude", latitude),
        "longitude": raw.get("longitude", longitude),
        "timezone": raw.get("timezone", "UTC"),
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "units": raw.get("current_units", {}),
        "current": current,
        "hourly": {
            "time": hourly_raw.get("time", []),
            "temperature_2m": hourly_raw.get("temperature_2m", []),
            "relative_humidity_2m": hourly_raw.get("relative_humidity_2m", []),
            "precipitation": hourly_raw.get("precipitation", []),
            "wind_speed_10m": hourly_raw.get("wind_speed_10m", []),
            "uv_index": uv_hourly,
        },
        "daily": {
            "time": daily_raw.get("time", []),
            "temperature_2m_max": daily_raw.get("temperature_2m_max", []),
            "temperature_2m_min": daily_raw.get("temperature_2m_min", []),
            "precipitation_sum": daily_raw.get("precipitation_sum", []),
            "uv_index_max": daily_raw.get("uv_index_max", []),
            "wind_speed_10m_max": daily_raw.get("wind_speed_10m_max", []),
            "weather_code": daily_raw.get("weather_code", []),
        },
    }
    _WEATHER_CACHE[cache_key] = (time.monotonic() + _WEATHER_CACHE_TTL, result)
    return result


def _find_current_hour_index(hourly_times: List[str], current_time: Optional[str]) -> int:
    """Locate the hourly index matching the location's current local hour."""
    if not hourly_times or not current_time:
        return 0
    hour_prefix = str(current_time)[:13]
    for idx, t in enumerate(hourly_times):
        if str(t).startswith(hour_prefix):
            return idx
    return 0


def _safe_mean(values: List[Optional[float]]) -> Optional[float]:
    clean = [float(v) for v in values if v is not None]
    if not clean:
        return None
    return round(sum(clean) / len(clean), 2)


def _safe_min(values: List[Optional[float]]) -> Optional[float]:
    clean = [float(v) for v in values if v is not None]
    if not clean:
        return None
    return round(min(clean), 2)


def _safe_max(values: List[Optional[float]]) -> Optional[float]:
    clean = [float(v) for v in values if v is not None]
    if not clean:
        return None
    return round(max(clean), 2)


def _safe_sum(values: List[Optional[float]]) -> Optional[float]:
    clean = [float(v) for v in values if v is not None]
    if not clean:
        return None
    return round(sum(clean), 2)


def _first_not_none(*values: Optional[float]) -> Optional[float]:
    for val in values:
        if val is not None:
            return val
    return None


def summarize_weather_for_period(weather_data: Dict[str, Any], period: str) -> Dict[str, Optional[float]]:
    """Aggregate Open-Meteo weather metrics for current, 24h_forecast, or 7d_outlook."""
    current = weather_data.get("current", {})
    hourly = weather_data.get("hourly", {})
    daily = weather_data.get("daily", {})

    d_max_all = (daily.get("temperature_2m_max") or [])[:7]
    d_min_all = (daily.get("temperature_2m_min") or [])[:7]
    d_precip_all = (daily.get("precipitation_sum") or [])[:7]

    if period == "current":
        temp = current.get("temperature_2m")
        return {
            "temperature_mean": temp,
            "temperature_max": _first_not_none(d_max_all[0] if d_max_all else None, temp),
            "temperature_min": _first_not_none(d_min_all[0] if d_min_all else None, temp),
            "apparent_temperature": _first_not_none(current.get("apparent_temperature"), temp),
            "relative_humidity": current.get("relative_humidity_2m"),
            "precipitation": current.get("precipitation"),
            "daily_precipitation_sum": _first_not_none(d_precip_all[0] if d_precip_all else None, current.get("precipitation")),
            "weekly_precipitation_sum": _first_not_none(_safe_sum(d_precip_all), current.get("precipitation")),
            "weekly_temp_min": _first_not_none(_safe_min(d_min_all), d_min_all[0] if d_min_all else None, temp),
            "weekly_temp_max": _first_not_none(_safe_max(d_max_all), d_max_all[0] if d_max_all else None, temp),
            "wind_speed": current.get("wind_speed_10m"),
            "surface_pressure": current.get("surface_pressure"),
        }

    if period == "24h_forecast":
        start_idx = _find_current_hour_index(hourly.get("time") or [], current.get("time"))
        end_idx = start_idx + 24
        temps = (hourly.get("temperature_2m") or [])[start_idx:end_idx]
        hums = (hourly.get("relative_humidity_2m") or [])[start_idx:end_idx]
        precips = (hourly.get("precipitation") or [])[start_idx:end_idx]
        winds = (hourly.get("wind_speed_10m") or [])[start_idx:end_idx]
        t_mean = _safe_mean(temps)
        t_max = _safe_max(temps)
        t_min = _safe_min(temps)
        return {
            "temperature_mean": t_mean,
            "temperature_max": t_max,
            "temperature_min": _first_not_none(t_min, t_mean),
            "apparent_temperature": _first_not_none(t_max, t_mean),
            "relative_humidity": _safe_mean(hums),
            "precipitation": _safe_sum(precips),
            "daily_precipitation_sum": _safe_sum(precips),
            "weekly_precipitation_sum": _first_not_none(_safe_sum(d_precip_all), _safe_sum(precips)),
            "weekly_temp_min": _first_not_none(_safe_min(d_min_all), t_min, t_mean),
            "weekly_temp_max": _first_not_none(_safe_max(d_max_all), t_max, t_mean),
            "wind_speed": _safe_mean(winds),
            "surface_pressure": current.get("surface_pressure"),
        }

    # 7d_outlook
    d_wind = (daily.get("wind_speed_10m_max") or [])[:7]
    h_hum = (hourly.get("relative_humidity_2m") or [])[:168]

    mean_max = _safe_mean(d_max_all)
    mean_min = _safe_mean(d_min_all)
    t_mean = round((mean_max + mean_min) / 2.0, 2) if (mean_max is not None and mean_min is not None) else current.get("temperature_2m")
    w_max = _first_not_none(_safe_max(d_max_all), t_mean)
    w_min = _first_not_none(_safe_min(d_min_all), mean_min, t_mean)

    return {
        "temperature_mean": t_mean,
        "temperature_max": w_max,
        "temperature_min": w_min,
        "apparent_temperature": w_max,
        "relative_humidity": _first_not_none(_safe_mean(h_hum), current.get("relative_humidity_2m")),
        "precipitation": _safe_sum(d_precip_all),
        "daily_precipitation_sum": _safe_mean(d_precip_all),
        "weekly_precipitation_sum": _safe_sum(d_precip_all),
        "weekly_temp_min": w_min,
        "weekly_temp_max": w_max,
        "wind_speed": _first_not_none(_safe_mean(d_wind), current.get("wind_speed_10m")),
        "surface_pressure": current.get("surface_pressure"),
    }
