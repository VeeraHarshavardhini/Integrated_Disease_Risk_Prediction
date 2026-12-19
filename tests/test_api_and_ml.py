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

        # Advisory/surveillance viruses (HMPV, Nipah, Mpox) work cleanly without fabricated ML metrics
        for adv_virus in ["HMPV", "Nipah", "Mpox"]:
            adv_res = client.post(
                "/api/predictions/run",
                headers=headers,
                json={"location_id": loc_id, "disease_name": adv_virus, "prediction_period": "current"},
            )
            assert adv_res.status_code == 201
            adv_body = adv_res.json()
            assert adv_body["risk_level"] in ("Low", "Medium", "High")
            assert adv_body["confidence_score"] is None
            assert "Non-ML" in adv_body["model_used"]


def test_supported_diseases_and_new_preprocessors(tmp_path: Path, monkeypatch):
    from backend.ml import preprocessing as prep

    assert len(prep.DISEASE_PREPARERS) == 11
    for expected in [
        "Dengue",
        "Malaria",
        "Chikungunya",
        "Cholera",
        "Acute Diarrheal Diseases",
        "Influenza",
        "Respiratory Infections",
        "COVID-19",
        "RSV",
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

    # Verify CDC NSSP preprocessing for COVID-19 and RSV
    nssp_rows = []
    weather_rows = []
    for i in range(35):
        dt = pd.Timestamp("2024-01-06") + pd.Timedelta(days=7 * i)
        iso = dt.isocalendar()
        weather_rows.append({
            "week_end": dt.strftime("%Y-%m-%d"),
            "percent_visits": 1.0 + (i % 5) * 0.5,
            "year": int(iso.year),
            "week": int(iso.week),
            "temperature_mean_c": 10.0 + (i % 15),
            "temperature_min_c": 5.0 + (i % 12),
            "temperature_max_c": 16.0 + (i % 15),
            "relative_humidity": 55.0 + (i % 25),
            "precipitation_mm": float(i % 20),
            "wind_speed_kmh": 12.0 + (i % 8),
        })
        for pathogen in ["COVID-19", "RSV"]:
            nssp_rows.append({
                "week_end": dt.isoformat(),
                "pathogen": pathogen,
                "geography": "United States",
                "percent_visits": 0.5 + (i % 6) * 0.4,
            })
    pd.DataFrame(nssp_rows).to_csv(tmp_path / "cdc_nssp_raw.csv", index=False)
    pd.DataFrame(weather_rows).to_csv(tmp_path / "respiratory_nssp_weather.csv", index=False)

    for dis_name in ["COVID-19", "RSV"]:
        X, y, meta = prep.DISEASE_PREPARERS[dis_name]()
        assert len(X) == 35
        assert set(y).issubset({"Low", "Medium", "High"})
        assert "feature_names" in meta


def test_dataset_bug_fixes(tmp_path: Path, monkeypatch):
    from backend.ml import preprocessing as prep
    from backend.services.air_quality_service import summarize_air_quality_for_period
    from backend.services.weather_service import summarize_weather_for_period

    monkeypatch.setattr(prep, "RAW_DATA_DIR", tmp_path)

    # 1. Zero-inflated binning must not label 2 visits as High when 80% of rows are 0
    zero_inflated = pd.Series([0] * 80 + [1, 2, 3, 4, 5, 6, 7, 8, 9, 10])
    binned = prep._quantile_risk_labels(zero_inflated)
    assert (binned.iloc[:80] == "Low").all()
    assert binned.iloc[80] == "Medium"
    assert binned.iloc[84] == "Medium"  # median of 1..10 is 5.5
    assert binned.iloc[85] == "High"
    assert binned.iloc[89] == "High"

    # 2. EpiClim ordinal week strings ("1st week", "42nd week") and duplicate removal
    epi_rows = []
    for i in range(32):
        epi_rows.append({
            "state_ut": "Andhra Pradesh",
            "district": f"District_{i}",
            "Disease": "Cholera",
            "week_of_outbreak": f"{(i % 52) + 1}th week",
            "year": 2022,
            "mon": (i % 12) + 1,
            "Temp": 300.0 if i != 0 else 999.0,  # unphysical outlier
            "preci": 0.25,
            "Cases": i + 1,
        })
    # Append exact duplicate report
    epi_rows.append(dict(epi_rows[1]))
    pd.DataFrame(epi_rows).to_csv(tmp_path / "epiclim_india.csv", index=False)
    X_epi, y_epi, _ = prep.prepare_cholera_dataset()
    assert len(X_epi) == 32  # duplicate dropped
    assert X_epi["week_of_year"].iloc[1] == 2  # parsed "2th week" -> 2, not month*4
    assert pd.isna(X_epi["temperature_c"].iloc[0])  # 999K outlier nulled for imputation
    assert set(y_epi).issubset({"Low", "Medium", "High"})

    # 3. NYC Asthma geo_type_name collision separation + ppb -> ug/m3 unit conversion
    aq_rows = [
        {"name": "Fine particles (PM 2.5)", "measure": "Annual mean", "measure_info": "mcg/m3", "geo_type_name": "UHF42", "geo_join_id": 308, "time_period": "2020", "data_value": 8.0},
        {"name": "Fine particles (PM 2.5)", "measure": "Summer mean", "measure_info": "mcg/m3", "geo_type_name": "UHF42", "geo_join_id": 308, "time_period": "2020", "data_value": 20.0},
        {"name": "Nitrogen dioxide (NO2)", "measure": "Annual mean", "measure_info": "ppb", "geo_type_name": "UHF42", "geo_join_id": 308, "time_period": "2020", "data_value": 10.0},
        {"name": "Ozone (O3)", "measure": "Annual mean", "measure_info": "ppb", "geo_type_name": "UHF42", "geo_join_id": 308, "time_period": "2020", "data_value": 30.0},
        {"name": "Asthma emergency department visits", "measure": "Rate", "measure_info": "per 10k", "geo_type_name": "UHF42", "geo_join_id": 308, "time_period": "2020", "data_value": 50.0},
        # Different geography type sharing numeric ID 308 must NOT merge with UHF42 308
        {"name": "Fine particles (PM 2.5)", "measure": "Annual mean", "measure_info": "mcg/m3", "geo_type_name": "CD", "geo_join_id": 308, "time_period": "2020", "data_value": 40.0},
        {"name": "Asthma emergency department visits", "measure": "Rate", "measure_info": "per 10k", "geo_type_name": "CD", "geo_join_id": 308, "time_period": "2020", "data_value": 120.0},
    ]
    pd.DataFrame(aq_rows).to_csv(tmp_path / "nyc_air_quality_asthma.csv", index=False)
    X_aq, _, _ = prep.prepare_asthma_dataset()
    assert len(X_aq) == 2  # UHF42 308 and CD 308 kept separate
    uhf_row = X_aq[X_aq["pm2_5"] == 8.0].iloc[0]  # Annual mean preferred over Summer mean (20.0)
    assert uhf_row["nitrogen_dioxide"] == pytest.approx(18.8)  # 10 ppb * 1.88
    assert uhf_row["ozone"] == pytest.approx(58.8)  # 30 ppb * 1.96

    # 4. Heat dataset mixed date formats (M/D/YYYY + YYYY-MM-DD) retained without dropping 2021
    heat_df = pd.DataFrame([
        {"END_DATE": "5/1/2017", "HEAT_ED_VISIT_COUNT": 0, "temperature_2m_max": 20.0},
        {"END_DATE": "2021-05-01", "HEAT_ED_VISIT_COUNT": 3, "temperature_2m_max": 32.0},
    ])
    heat_df.to_csv(tmp_path / "heat_illness_weather.csv", index=False)
    X_heat, _, _ = prep.prepare_heat_illness_dataset()
    assert len(X_heat) == 2

    # 5. Dengue per-city risk binning prevents city-population inversion
    d_feats = []
    d_labels = []
    for city, scale in [("sj", 10), ("iq", 1)]:
        for wk in range(1, 13):
            d_feats.append({
                "city": city, "year": 2005, "weekofyear": wk,
                "reanalysis_air_temp_k": 300.0, "reanalysis_min_air_temp_k": 296.0,
                "reanalysis_max_air_temp_k": 304.0, "reanalysis_relative_humidity_percent": 80.0,
                "precipitation_amt_mm": float(wk * 5), "reanalysis_dew_point_temp_k": 295.0,
            })
            d_labels.append({"city": city, "year": 2005, "weekofyear": wk, "total_cases": wk * scale})
    pd.DataFrame(d_feats).to_csv(tmp_path / "dengue_features_train.csv", index=False)
    pd.DataFrame(d_labels).to_csv(tmp_path / "dengue_labels_train.csv", index=False)
    _, y_dengue, _ = prep.prepare_dengue_dataset()
    assert set(y_dengue.iloc[:12]) == {"Low", "Medium", "High"}
    assert set(y_dengue.iloc[12:]) == {"Low", "Medium", "High"}

    # 6. Falsy-zero preservation and weekly/daily window alignment in live inference
    sample_w = {
        "current": {"temperature_2m": 0.0, "apparent_temperature": 0.0, "relative_humidity_2m": 50.0, "precipitation": 0.0, "wind_speed_10m": 0.0},
        "hourly": {"time": ["2026-01-01T00:00"], "temperature_2m": [0.0], "relative_humidity_2m": [50.0], "precipitation": [0.0], "wind_speed_10m": [0.0]},
        "daily": {"time": ["2026-01-01", "2026-01-02"], "temperature_2m_max": [0.0, 5.0], "temperature_2m_min": [-4.0, 0.0], "precipitation_sum": [6.0, 14.0], "wind_speed_10m_max": [0.0, 10.0]},
    }
    w_cur = summarize_weather_for_period(sample_w, "current")
    assert w_cur["temperature_max"] == 0.0  # falsy 0.0 must NOT be replaced
    assert w_cur["daily_precipitation_sum"] == 6.0
    assert w_cur["weekly_precipitation_sum"] == 20.0
    w_7d = summarize_weather_for_period(sample_w, "7d_outlook")
    assert w_7d["temperature_min"] == -4.0  # weekly absolute min, matching training aggregation

    sample_aq = {
        "current": {"us_aqi": 50.0, "pm2_5": 10.0, "pm10": 20.0, "nitrogen_dioxide": 15.0, "ozone": 30.0},
        "hourly": {"time": ["2026-01-01T00:00"], "us_aqi": [0.0], "pm2_5": [0.0], "pm10": [0.0], "nitrogen_dioxide": [0.0], "ozone": [0.0]},
    }
    aq_24h = summarize_air_quality_for_period(sample_aq, "24h_forecast")
    assert aq_24h["pm2_5"] == 0.0  # falsy 0.0 average must NOT fall back to current=10.0

    X_dengue_live, _ = ml_predict._build_feature_row(
        "Dengue",
        ["temperature_c", "temp_min_c", "temp_max_c", "precipitation_mm"],
        w_cur,
        aq_24h,
    )
    assert X_dengue_live["precipitation_mm"].iloc[0] == 20.0  # weekly sum, not current 0.0
    assert X_dengue_live["temp_min_c"].iloc[0] == -4.0
    assert X_dengue_live["temp_max_c"].iloc[0] == 5.0

    X_heat_live, _ = ml_predict._build_feature_row("Heat-related illness", ["precipitation_mm"], w_cur, aq_24h)
    assert X_heat_live["precipitation_mm"].iloc[0] == 6.0  # daily sum, not current 0.0


def test_history_period_filter_and_bulk_delete(client: TestClient):
    headers = _register_and_get_headers(client, "hist@example.com")
    loc_id = client.get("/api/locations", headers=headers).json()[0]["id"]

    sample_weather = {
        "source": "Open-Meteo Weather Forecast API",
        "current": {"temperature_2m": 28.0, "apparent_temperature": 30.0, "relative_humidity_2m": 75, "precipitation": 5.0, "wind_speed_10m": 10.0, "surface_pressure": 1010.0},
        "hourly": {"time": ["2026-01-01T00:00"], "temperature_2m": [28.0], "relative_humidity_2m": [75], "precipitation": [5.0], "wind_speed_10m": [10.0]},
        "daily": {"time": ["2026-01-01"], "temperature_2m_max": [31.0], "temperature_2m_min": [24.0], "precipitation_sum": [10.0], "wind_speed_10m_max": [12.0]},
    }
    sample_aq = {
        "source": "Open-Meteo Air Quality API",
        "current": {"us_aqi": 60, "pm2_5": 15.0, "pm10": 28.0, "nitrogen_dioxide": 12.0, "ozone": 45.0},
        "hourly": {"time": [], "us_aqi": [], "pm2_5": [], "pm10": [], "nitrogen_dioxide": [], "ozone": []},
    }

    with patch("backend.services.prediction_service.fetch_weather", new=AsyncMock(return_value=sample_weather)), \
         patch("backend.services.prediction_service.fetch_air_quality", new=AsyncMock(return_value=sample_aq)):
        r1 = client.post("/api/predictions/run", headers=headers, json={"location_id": loc_id, "disease_name": "HMPV", "prediction_period": "current"})
        r2 = client.post("/api/predictions/run", headers=headers, json={"location_id": loc_id, "disease_name": "Nipah", "prediction_period": "7d_outlook"})
        assert r1.status_code == 201 and r2.status_code == 201
        id1, id2 = r1.json()["id"], r2.json()["id"]

    cur_rows = client.get("/api/history?prediction_period=current", headers=headers).json()
    assert len(cur_rows) == 1 and cur_rows[0]["id"] == id1

    fut_rows = client.get("/api/history?prediction_period=7d_outlook", headers=headers).json()
    assert len(fut_rows) == 1 and fut_rows[0]["id"] == id2

    bulk = client.post("/api/history/bulk-delete", headers=headers, json={"ids": [id1, id2]})
    assert bulk.status_code == 200
    assert bulk.json()["deleted_count"] == 2
    assert client.get("/api/history", headers=headers).json() == []
