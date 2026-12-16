"""Automated backend, database, external API, and ML integration tests."""

import json
import sys
from pathlib import Path
from unittest.mock import AsyncMock, patch

import joblib
import numpy as np
import pandas as pd
import pytest
from fastapi.testclient import TestClient
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.database import Base, engine, init_db
from backend.main import app
from backend.ml import predict as ml_predict


@pytest.fixture(autouse=True)
def reset_database():
    """Ensure a clean SQLite schema before each test."""
    Base.metadata.drop_all(bind=engine)
    init_db()
    yield


@pytest.fixture()
def client():
    with TestClient(app) as test_client:
        yield test_client


def _register_and_get_headers(client: TestClient, email: str = "student@btech.edu") -> dict:
    resp = client.post(
        "/api/auth/register",
        json={
            "full_name": "BTech Student",
            "email": email,
            "password": "StrongPassword123",
            "confirm_password": "StrongPassword123",
        },
    )
    assert resp.status_code == 201
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_frontend_pages_served(client: TestClient):
    for route in [
        "/",
        "/index.html",
        "/login.html",
        "/register.html",
        "/dashboard.html",
        "/prediction.html",
        "/monitoring.html",
        "/alerts.html",
        "/history.html",
        "/profile.html",
        "/about.html",
    ]:
        res = client.get(route)
        assert res.status_code == 200, f"Failed serving {route}"


def test_auth_registration_login_and_profile(client: TestClient):
    # Unauthenticated request rejected
    assert client.get("/api/profile").status_code == 401

    headers = _register_and_get_headers(client, "alice@example.com")

    # Duplicate email rejected
    dup = client.post(
        "/api/auth/register",
        json={
            "full_name": "Alice Duplicate",
            "email": "alice@example.com",
            "password": "StrongPassword123",
            "confirm_password": "StrongPassword123",
        },
    )
    assert dup.status_code == 409

    # Login succeeds
    login_res = client.post(
        "/api/auth/login",
        json={"email": "alice@example.com", "password": "StrongPassword123"},
    )
    assert login_res.status_code == 200
    assert "access_token" in login_res.json()

    # Profile read & update
    prof = client.get("/api/profile", headers=headers)
    assert prof.status_code == 200
    assert prof.json()["user"]["email"] == "alice@example.com"

    upd = client.put(
        "/api/profile",
        headers=headers,
        json={"full_name": "Alice Updated", "alert_threshold": "Low", "temperature_unit": "F"},
    )
    assert upd.status_code == 200
    assert upd.json()["user"]["full_name"] == "Alice Updated"
    assert upd.json()["preferences"]["temperature_unit"] == "F"

    # Password change
    pw_res = client.put(
        "/api/profile/password",
        headers=headers,
        json={
            "current_password": "StrongPassword123",
            "new_password": "NewStrongPassword456",
            "confirm_new_password": "NewStrongPassword456",
        },
    )
    assert pw_res.status_code == 200


def test_google_sign_in(client: TestClient, monkeypatch):
    monkeypatch.setenv("GOOGLE_CLIENT_ID", "test-client-id.apps.googleusercontent.com")
    cfg = client.get("/api/auth/google-config")
    assert cfg.status_code == 200
    assert cfg.json()["enabled"] is True

    verified_payload = {
        "sub": "google-uid-12345",
        "email": "googleuser@gmail.com",
        "email_verified": True,
        "name": "Google User",
    }
    with patch("backend.routes.auth_routes.google_id_token.verify_oauth2_token", return_value=verified_payload):
        res = client.post("/api/auth/google", json={"credential": "mock-google-id-token-string"})
        assert res.status_code == 200
        data = res.json()
        assert data["user"]["email"] == "googleuser@gmail.com"
        assert "access_token" in data

    # Unverified Google email must be rejected
    unverified_payload = {**verified_payload, "email_verified": False}
    with patch("backend.routes.auth_routes.google_id_token.verify_oauth2_token", return_value=unverified_payload):
        bad = client.post("/api/auth/google", json={"credential": "mock-google-id-token-string"})
        assert bad.status_code == 401


def test_locations_and_mocked_monitoring_apis(client: TestClient):
    headers = _register_and_get_headers(client)

    locs = client.get("/api/locations", headers=headers)
    assert locs.status_code == 200
    assert len(locs.json()) >= 1
    first_loc_id = locs.json()[0]["id"]

    sample_weather = {
        "source": "Open-Meteo Weather Forecast API",
        "latitude": 28.6139,
        "longitude": 77.2090,
        "timezone": "Asia/Kolkata",
        "fetched_at": "2026-01-01T00:00:00Z",
        "current": {
            "temperature_2m": 31.5,
            "apparent_temperature": 34.0,
            "relative_humidity_2m": 72,
            "precipitation": 4.2,
            "wind_speed_10m": 11.0,
            "surface_pressure": 1009.0,
            "weather_code": 61,
            "condition": "Slight rain",
        },
        "hourly": {"time": ["2026-01-01T00:00"], "temperature_2m": [31.5], "relative_humidity_2m": [72], "precipitation": [4.2], "wind_speed_10m": [11.0]},
        "daily": {"time": ["2026-01-01"], "temperature_2m_max": [33.0], "temperature_2m_min": [25.0], "precipitation_sum": [8.4], "wind_speed_10m_max": [15.0]},
    }
    sample_aq = {
        "source": "Open-Meteo Air Quality API",
        "latitude": 28.6139,
        "longitude": 77.2090,
        "timezone": "Asia/Kolkata",
        "fetched_at": "2026-01-01T00:00:00Z",
        "current": {
            "us_aqi": 68,
            "european_aqi": 45,
            "category": "Moderate",
            "risk_tier": "Moderate Risk",
            "pm2_5": 20.1,
            "pm10": 42.3,
            "nitrogen_dioxide": 18.0,
            "ozone": 55.0,
        },
        "hourly": {"time": ["2026-01-01T00:00"], "us_aqi": [68], "pm2_5": [20.1], "pm10": [42.3], "ozone": [55.0]},
    }

    with patch("backend.routes.weather_routes.fetch_weather", new=AsyncMock(return_value=sample_weather)), \
         patch("backend.routes.weather_routes.fetch_air_quality", new=AsyncMock(return_value=sample_aq)):
        mon = client.get(f"/api/monitoring?location_id={first_loc_id}&forecast_days=5", headers=headers)
        assert mon.status_code == 200
        assert mon.json()["weather"]["current"]["temperature_2m"] == 31.5
        assert mon.json()["air_quality"]["current"]["us_aqi"] == 68

    # Test reverse geocoding for area-level map click & risk-summary endpoint
    mock_geo = {
        "name": "Patamata, Vijayawada",
        "display_name": "Patamata, Vijayawada, NTR District, Andhra Pradesh, India",
        "latitude": 16.4951,
        "longitude": 80.6652,
        "country": "India",
        "state": "Andhra Pradesh",
        "source": "nominatim_map",
    }
    with patch("backend.routes.weather_routes.reverse_geocode_nominatim", new=AsyncMock(return_value=mock_geo)):
        rev = client.get("/api/locations/reverse?lat=16.4951&lon=80.6652", headers=headers)
        assert rev.status_code == 200
        assert rev.json()["name"] == "Patamata, Vijayawada"

    summary = client.get("/api/locations/risk-summary", headers=headers)
    assert summary.status_code == 200
    assert any(item["name"] == "Patamata, Vijayawada" for item in summary.json())

    mock_nearby = [
        {
            "name": "Gunadala, Vijayawada",
            "short_name": "Gunadala",
            "place_type": "suburb",
            "display_name": "Gunadala, Vijayawada, Andhra Pradesh, India",
            "latitude": 16.5210,
            "longitude": 80.6697,
            "country": "India",
            "state": "Andhra Pradesh",
            "source": "overpass_area",
        }
    ]
    with patch("backend.routes.weather_routes.fetch_nearby_places", new=AsyncMock(return_value=mock_nearby)):
        nb = client.get(f"/api/locations/nearby?location_id={first_loc_id}", headers=headers)
        assert nb.status_code == 200
        assert nb.json()["nearby_places"][0]["short_name"] == "Gunadala"


def test_prediction_returns_503_when_model_missing_and_runs_when_trained(client: TestClient, tmp_path: Path, monkeypatch):
    headers = _register_and_get_headers(client)
    locs = client.get("/api/locations", headers=headers).json()
    loc_id = locs[0]["id"]

    # Point saved_models directory to empty temp dir -> must NOT fabricate predictions!
    monkeypatch.setattr(ml_predict, "SAVED_MODELS_DIR", tmp_path)
    monkeypatch.setattr(ml_predict, "METRICS_PATH", tmp_path / "model_metrics.json")

    sample_weather = {
        "source": "Open-Meteo Weather Forecast API",
        "current": {"temperature_2m": 32.0, "apparent_temperature": 35.0, "relative_humidity_2m": 78, "precipitation": 12.0, "wind_speed_10m": 8.0, "surface_pressure": 1008.0},
        "hourly": {"time": ["2026-01-01T00:00"], "temperature_2m": [32.0], "relative_humidity_2m": [78], "precipitation": [12.0], "wind_speed_10m": [8.0]},
        "daily": {"time": ["2026-01-01"], "temperature_2m_max": [34.0], "temperature_2m_min": [26.0], "precipitation_sum": [15.0], "wind_speed_10m_max": [10.0]},
    }
    sample_aq = {
        "source": "Open-Meteo Air Quality API",
        "current": {"us_aqi": 70, "pm2_5": 18.0, "pm10": 35.0, "nitrogen_dioxide": 15.0, "ozone": 48.0},
        "hourly": {"time": [], "us_aqi": [], "pm2_5": [], "pm10": [], "nitrogen_dioxide": [], "ozone": []},
    }

    with patch("backend.services.prediction_service.fetch_weather", new=AsyncMock(return_value=sample_weather)), \
         patch("backend.services.prediction_service.fetch_air_quality", new=AsyncMock(return_value=sample_aq)):
        missing_res = client.post(
            "/api/predictions/run",
            headers=headers,
            json={"location_id": loc_id, "disease_name": "Dengue", "prediction_period": "current"},
        )
        assert missing_res.status_code == 503

        # Now fit a real scikit-learn Pipeline in tmp_path and verify end-to-end persistence
        features = ["temperature_c", "temp_min_c", "temp_max_c", "relative_humidity", "precipitation_mm", "dew_point_c", "week_of_year"]
        rng = np.random.default_rng(42)
        X_sample = pd.DataFrame({
            "temperature_c": rng.uniform(18, 36, 40),
            "temp_min_c": rng.uniform(15, 28, 40),
            "temp_max_c": rng.uniform(22, 40, 40),
            "relative_humidity": rng.uniform(40, 95, 40),
            "precipitation_mm": rng.uniform(0, 50, 40),
            "dew_point_c": rng.uniform(12, 26, 40),
            "week_of_year": rng.integers(1, 52, 40),
        })
        y_sample = pd.Series(["High" if r > 70 else "Medium" for r in X_sample["relative_humidity"]])

        pipe = Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("clf", RandomForestClassifier(n_estimators=20, random_state=42)),
        ])
        pipe.fit(X_sample, y_sample)
        joblib.dump(pipe, tmp_path / "dengue.joblib")
        (tmp_path / "model_metrics.json").write_text(json.dumps({
            "trained_at": "2026-01-01T00:00:00Z",
            "models": {
                "Dengue": {
                    "selected_algorithm": "Random Forest",
                    "feature_names": features,
                    "dataset_source": "Test Fixture",
                    "limitations": "Test limitation note.",
                    "metrics": {"accuracy": 0.9, "precision_weighted": 0.9, "recall_weighted": 0.9, "f1_weighted": 0.9},
                }
            },
        }), encoding="utf-8")

        ok_res = client.post(
            "/api/predictions/run",
            headers=headers,
            json={"location_id": loc_id, "disease_name": "Dengue", "prediction_period": "current"},
        )
        assert ok_res.status_code == 201
        body = ok_res.json()
        assert body["risk_level"] in ("Low", "Medium", "High")
        assert len(body["contributing_factors"]) > 0

        # Verify SQLite History & Alerts retrieval
        hist = client.get("/api/history", headers=headers)
        assert hist.status_code == 200
        assert len(hist.json()) == 1

        alerts = client.get("/api/alerts", headers=headers)
        assert alerts.status_code == 200
        assert len(alerts.json()) == 1

        # Verify automatic Present + Future location scan & climate alert deduplication
        scan_res = client.post(f"/api/predictions/scan-location?location_id={loc_id}", headers=headers)
        assert scan_res.status_code == 200
        scan_body = scan_res.json()
        assert scan_body["models_trained_count"] == 1
        assert scan_body["present"]["Dengue"]["prediction_period"] == "current"
        assert scan_body["future"]["Dengue"]["prediction_period"] == "7d_outlook"

        # Immediate repeat scan should not duplicate identical alerts
        scan_res_2 = client.post(f"/api/predictions/scan-location?location_id={loc_id}", headers=headers)
        assert scan_res_2.status_code == 200
        assert scan_res_2.json()["alerts_created_count"] == 0


def test_supported_diseases_and_new_preprocessors(tmp_path: Path, monkeypatch):
    from backend.ml import preprocessing as prep

    assert len(prep.DISEASE_PREPARERS) == 9
    for expected in [
        "Dengue",
        "Malaria",
        "Chikungunya",
        "Cholera",
        "Acute Diarrheal Diseases",
        "Influenza",
        "Respiratory Infections",
        "Asthma/COPD risk",
        "Heat-related illness",
    ]:
        assert expected in prep.DISEASE_PREPARERS

    # Verify EpiClim preprocessing for Chikungunya, Cholera, and Acute Diarrheal Diseases
    rows = []
    for i in range(35):
        for dis in ["Chikungunya", "Cholera", "Acute Diarrhoeal Disease"]:
            rows.append({
                "Disease": dis,
                "Temp": 300.0 + (i % 8),
                "preci": float(i % 20),
                "mon": (i % 12) + 1,
                "week_of_outbreak": (i % 52) + 1,
                "Cases": 5 + (i * 3) % 40,
            })
    pd.DataFrame(rows).to_csv(tmp_path / "epiclim_india.csv", index=False)
    monkeypatch.setattr(prep, "RAW_DATA_DIR", tmp_path)

    for dis_name in ["Chikungunya", "Cholera", "Acute Diarrheal Diseases"]:
        X, y, meta = prep.DISEASE_PREPARERS[dis_name]()
        assert len(X) == 35
        assert X["temperature_c"].median() < 50.0  # Kelvin converted to Celsius
        assert set(y).issubset({"Low", "Medium", "High"})
        assert "feature_names" in meta
