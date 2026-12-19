"""Nominatim / OpenStreetMap geocoding service with compliant User-Agent and caching."""

import asyncio
import time
from typing import Any, Dict, List, Optional, Tuple
import httpx

NOMINATIM_SEARCH_URL = "https://nominatim.openstreetmap.org/search"
NOMINATIM_REVERSE_URL = "https://nominatim.openstreetmap.org/reverse"
OPEN_METEO_GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"
OVERPASS_URL = "https://overpass-api.de/api/interpreter"
USER_AGENT = "IntegratedDiseaseRiskPredictionEarlyWarning/1.0 (BTech-Academic-Project)"

# Simple in-memory TTL cache (query_key -> (expires_at, results))
_SEARCH_CACHE: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}
_REVERSE_CACHE: Dict[str, Tuple[float, Dict[str, Any]]] = {}
_NEARBY_CACHE: Dict[str, Tuple[float, List[Dict[str, Any]]]] = {}
_CACHE_TTL_SECONDS = 300.0
_NEXT_SLOT_AT = 0.0
_RATE_LOCK = asyncio.Lock()
_NOMINATIM_GAP = 1.05          # Nominatim policy: max ~1 request / second
_NOMINATIM_MAX_QUEUE_WAIT = 1.6  # if the queue is longer than this, skip Nominatim for this search
_NOMINATIM_SEARCH_BUDGET = 2.0   # max seconds a search waits for Nominatim before answering without it
_HTTP_CLIENT: Optional[httpx.AsyncClient] = None


def _get_client() -> httpx.AsyncClient:
    """Reuse a persistent AsyncClient for connection pooling and faster TLS."""
    global _HTTP_CLIENT
    if _HTTP_CLIENT is None or _HTTP_CLIENT.is_closed:
        _HTTP_CLIENT = httpx.AsyncClient(timeout=8.0)
    return _HTTP_CLIENT


class LocationServiceError(Exception):
    """Raised when Nominatim location search fails."""


def _extract_area_name(address: Dict[str, Any], fallback: str) -> str:
    """Build a concise locality/city label preserving neighborhood when present."""
    area = (
        address.get("suburb")
        or address.get("neighbourhood")
        or address.get("city_district")
        or address.get("quarter")
    )
    city = (
        address.get("city")
        or address.get("town")
        or address.get("village")
        or address.get("municipality")
        or address.get("county")
        or address.get("state")
    )
    if area and city and area.lower() != city.lower():
        return f"{area}, {city}"
    return (area or city or fallback).strip()


async def _reserve_nominatim_slot(max_wait: Optional[float] = _NOMINATIM_MAX_QUEUE_WAIT) -> Optional[float]:
    """Reserve the next 1-per-second Nominatim slot WITHOUT holding a lock while waiting.

    Returns the seconds to sleep, or None when the queue is too long (caller should skip
    Nominatim so one slow/stale search never blocks the next one).
    """
    global _NEXT_SLOT_AT
    async with _RATE_LOCK:
        now = time.monotonic()
        slot = max(now, _NEXT_SLOT_AT)
        delay = slot - now
        if max_wait is not None and delay > max_wait:
            return None
        _NEXT_SLOT_AT = slot + _NOMINATIM_GAP
    return delay


async def _search_open_meteo_geocoding(query: str, limit: int = 8) -> List[Dict[str, Any]]:
    """Fast, keyless geocoding via Open-Meteo for cities, towns, and villages worldwide."""
    # Open-Meteo matches on a plain place name only ("Benz Circle, Andhra Pradesh" returns nothing),
    # so try the full text first and then just the part before the first comma.
    attempts = [query]
    head = query.split(",")[0].strip()
    if head and head.lower() != query.lower():
        attempts.append(head)

    results: List[Dict[str, Any]] = []
    for text in attempts:
        try:
            client = _get_client()
            resp = await client.get(
                OPEN_METEO_GEOCODING_URL,
                params={"name": text, "count": max(1, min(limit, 15)), "language": "en", "format": "json"},
                timeout=4.0,
            )
            resp.raise_for_status()
            results = resp.json().get("results") or []
        except (httpx.HTTPError, ValueError):
            results = []
        if results:
            break

    items: List[Dict[str, Any]] = []
    for r in results:
        name = str(r.get("name") or "").strip()
        state = r.get("admin1") or r.get("admin2")
        country = r.get("country")
        parts = [p for p in [name, r.get("admin2"), state, country] if p]
        # Remove consecutive duplicates in display_name
        dedup_parts = list(dict.fromkeys(parts))
        items.append({
            "name": name or "Unknown Place",
            "display_name": ", ".join(dedup_parts),
            "latitude": round(float(r["latitude"]), 6),
            "longitude": round(float(r["longitude"]), 6),
            "country": country,
            "state": state,
            "source": "open_meteo_geocoding",
        })
    return items


async def _search_nominatim(query: str, limit: int = 8) -> Optional[List[Dict[str, Any]]]:
    """Search local neighborhoods/areas via Nominatim OSM. Returns None if it failed or was skipped."""
    params = {
        "q": query,
        "format": "jsonv2",
        "addressdetails": 1,
        "limit": max(1, min(limit, 10)),
    }
    headers = {"User-Agent": USER_AGENT}

    delay = await _reserve_nominatim_slot()
    if delay is None:
        return None
    if delay > 0:
        await asyncio.sleep(delay)
    try:
        client = _get_client()
        response = await client.get(NOMINATIM_SEARCH_URL, params=params, headers=headers, timeout=4.5)
        response.raise_for_status()
        raw_results = response.json()
    except (httpx.HTTPError, ValueError):
        return None

    nom_results: List[Dict[str, Any]] = []
    for item in raw_results:
        address = item.get("address") or {}
        fallback = item.get("name") or item.get("display_name", "").split(",")[0]
        city_name = _extract_area_name(address, fallback)
        nom_results.append({
            "name": city_name,
            "display_name": item.get("display_name", city_name),
            "latitude": round(float(item["lat"]), 6),
            "longitude": round(float(item["lon"]), 6),
            "country": address.get("country"),
            "state": address.get("state") or address.get("region"),
            "source": "nominatim",
        })
    return nom_results


async def search_locations_nominatim(
    query: str,
    limit: int = 8,
    local_results: Optional[List[Dict[str, Any]]] = None,
) -> List[Dict[str, Any]]:
    """Search saved places + Open-Meteo Geocoding + Nominatim OSM.

    Saved/preset places and Open-Meteo answer in well under a second. Nominatim is slower
    (1 request/second policy), so we wait for it only up to a small budget and never let a
    slow Nominatim call hold up the whole dropdown.
    """
    cleaned = query.strip()
    if len(cleaned) < 2:
        return []

    local_results = local_results or []
    cache_key = f"{cleaned.lower()}::{limit}"
    now = time.monotonic()
    cached = _SEARCH_CACHE.get(cache_key)
    if cached and cached[0] > now:
        remote = cached[1]
    else:
        om_task = asyncio.create_task(_search_open_meteo_geocoding(cleaned, limit=limit))
        nom_task = asyncio.create_task(_search_nominatim(cleaned, limit=limit))
        om_results = await om_task
        done, _pending = await asyncio.wait({nom_task}, timeout=_NOMINATIM_SEARCH_BUDGET)
        nom_results: Optional[List[Dict[str, Any]]] = None
        if nom_task in done:
            try:
                nom_results = nom_task.result()
            except Exception:  # never let a geocoder error break search
                nom_results = None
        else:
            nom_task.cancel()
        remote = (nom_results or []) + om_results
        # Only cache complete answers, so a temporary Nominatim failure is retried next keystroke.
        if nom_results is not None:
            _SEARCH_CACHE[cache_key] = (time.monotonic() + _CACHE_TTL_SECONDS, remote)

    # Merge and deduplicate close coordinates (~300m); saved/preset places come first.
    merged: List[Dict[str, Any]] = []
    for candidate in list(local_results) + list(remote):
        too_close = any(
            abs(candidate["latitude"] - m["latitude"]) < 0.003
            and abs(candidate["longitude"] - m["longitude"]) < 0.003
            for m in merged
        )
        if not too_close:
            merged.append(candidate)

    return merged[: max(limit, 8)]


async def reverse_geocode_nominatim(latitude: float, longitude: float) -> Dict[str, Any]:
    """Reverse-geocode coordinates from map click or GPS into a named area."""
    lat_r = round(float(latitude), 5)
    lon_r = round(float(longitude), 5)
    cache_key = f"{lat_r:.4f},{lon_r:.4f}"
    now = time.monotonic()
    cached = _REVERSE_CACHE.get(cache_key)
    if cached and cached[0] > now:
        return cached[1]

    params = {
        "lat": lat_r,
        "lon": lon_r,
        "format": "jsonv2",
        "addressdetails": 1,
        "zoom": 16,
    }
    headers = {"User-Agent": USER_AGENT}

    raw: Dict[str, Any] = {}
    delay = await _reserve_nominatim_slot(max_wait=None)  # explicit click/GPS: always wait our turn
    if delay is not None:
        if delay > 0:
            await asyncio.sleep(delay)
        try:
            client = _get_client()
            response = await client.get(NOMINATIM_REVERSE_URL, params=params, headers=headers, timeout=6.0)
            response.raise_for_status()
            raw = response.json()
        except (httpx.HTTPError, ValueError):
            raw = {}

    address = raw.get("address") or {}
    fallback = f"Location ({lat_r:.3f}, {lon_r:.3f})"
    name = _extract_area_name(address, raw.get("name") or fallback)
    result = {
        "name": name,
        "display_name": raw.get("display_name") or name,
        "latitude": lat_r,
        "longitude": lon_r,
        "country": address.get("country"),
        "state": address.get("state") or address.get("region"),
        "source": "nominatim_map",
    }
    _REVERSE_CACHE[cache_key] = (time.monotonic() + _CACHE_TTL_SECONDS, result)
    return result


async def fetch_nearby_places(
    latitude: float,
    longitude: float,
    city_name: str = "",
    state_name: str = "",
    country_name: str = "India",
    radius_meters: int = 12000,
) -> List[Dict[str, Any]]:
    """Fetch nearby suburbs, neighborhoods, towns, and villages around a selected place via Overpass API."""
    lat_r = round(float(latitude), 4)
    lon_r = round(float(longitude), 4)
    cache_key = f"{lat_r:.3f},{lon_r:.3f}"
    now = time.monotonic()
    cached = _NEARBY_CACHE.get(cache_key)
    if cached and cached[0] > now:
        return cached[1]

    query = (
        f"[out:json][timeout:10];"
        f'node(around:{radius_meters},{lat_r},{lon_r})["place"~"suburb|neighbourhood|quarter|city_district|town|village"];'
        f"out body 24;"
    )

    elements: List[Dict[str, Any]] = []
    try:
        async with httpx.AsyncClient(timeout=12.0) as client:
            resp = await client.get(
                OVERPASS_URL,
                params={"data": query},
                headers={"User-Agent": USER_AGENT},
            )
            resp.raise_for_status()
            elements = resp.json().get("elements") or []
    except (httpx.HTTPError, ValueError):
        elements = []

    base_city = city_name.split(",")[0].strip()
    places: List[Dict[str, Any]] = []
    seen_names = set()

    for el in elements:
        if el.get("type") != "node":
            continue
        tags = el.get("tags") or {}
        raw_name = str(tags.get("name:en") or tags.get("name") or "").strip()
        if not raw_name or raw_name.lower() == base_city.lower() or raw_name.lower() in seen_names:
            continue
        seen_names.add(raw_name.lower())

        place_kind = str(tags.get("place") or "area").replace("_", " ")
        label = f"{raw_name}, {base_city}" if base_city and place_kind in ("suburb", "neighbourhood", "quarter", "city district") else raw_name
        display_parts = [p for p in [raw_name, base_city if base_city and base_city.lower() not in raw_name.lower() else None, state_name, country_name] if p]

        places.append({
            "name": label,
            "short_name": raw_name,
            "place_type": place_kind,
            "display_name": ", ".join(display_parts),
            "latitude": round(float(el["lat"]), 6),
            "longitude": round(float(el["lon"]), 6),
            "country": country_name or None,
            "state": state_name or None,
            "source": "overpass_area",
        })
        if len(places) >= 14:
            break

    _NEARBY_CACHE[cache_key] = (time.monotonic() + _CACHE_TTL_SECONDS, places)
    return places
