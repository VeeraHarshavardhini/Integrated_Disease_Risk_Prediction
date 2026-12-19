"""Model loading, feature alignment, and explainable ML inference."""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import joblib
import numpy as np
import pandas as pd

from backend.ml.preprocessing import compute_dew_point_c, disease_slug

SAVED_MODELS_DIR = Path(__file__).resolve().parent / "saved_models"
METRICS_PATH = SAVED_MODELS_DIR / "model_metrics.json"
_METRICS_CACHE: Dict[str, Any] = {"key": None, "data": None}
_MODEL_CACHE: Dict[str, Tuple[int, Any]] = {}

FEATURE_HUMAN_LABELS = {
    "temperature_c": "Ambient Temperature (°C)",
    "temperature_mean_c": "Mean Temperature (°C)",
    "temperature_max_c": "Maximum Temperature (°C)",
    "temp_min_c": "Minimum Temperature (°C)",
    "temp_max_c": "Maximum Temperature (°C)",
    "temperature_min_c": "Minimum Temperature (°C)",
    "apparent_temperature_max_c": "Apparent / Feels-Like Temperature (°C)",
    "relative_humidity": "Relative Humidity (%)",
    "precipitation_mm": "Precipitation / Rainfall (mm)",
    "dew_point_c": "Dew Point Temperature (°C)",
    "wind_speed_kmh": "Wind Speed (km/h)",
    "temp_range_c": "Diurnal Temperature Range (°C)",
    "week_of_year": "Epidemiological Week of Year",
    "month": "Calendar Month",
    "is_monsoon_season": "Monsoon / High-Rainfall Season Indicator",
    "pm2_5": "Fine Particulate Matter PM2.5 (µg/m³)",
    "nitrogen_dioxide": "Nitrogen Dioxide NO2 (µg/m³)",
    "ozone": "Ground-level Ozone O3 (µg/m³)",
}


def load_model_metrics() -> Dict[str, Any]:
    """Read saved model evaluation metadata if available (cached by file path and mtime)."""
    if not METRICS_PATH.exists():
        return {"trained_at": None, "models": {}}
    try:
        mtime = METRICS_PATH.stat().st_mtime_ns
        cache_key = (str(METRICS_PATH), mtime)
        if _METRICS_CACHE["key"] == cache_key and _METRICS_CACHE["data"] is not None:
            return _METRICS_CACHE["data"]
        data = json.loads(METRICS_PATH.read_text(encoding="utf-8"))
        _METRICS_CACHE["key"] = cache_key
        _METRICS_CACHE["data"] = data
        return data
    except (ValueError, OSError):
        return {"trained_at": None, "models": {}}


def _load_pipeline(model_path: Path) -> Any:
    """Load and cache a trained scikit-learn pipeline by path and mtime."""
    mtime = model_path.stat().st_mtime_ns
    key = str(model_path)
    cached = _MODEL_CACHE.get(key)
    if cached and cached[0] == mtime:
        return cached[1]
    pipeline = joblib.load(model_path)
    _MODEL_CACHE[key] = (mtime, pipeline)
    return pipeline


def _build_feature_row(
    disease_name: str,
    feature_names: List[str],
    weather_summary: Dict[str, Optional[float]],
    aq_summary: Dict[str, Optional[float]],
) -> Tuple[pd.DataFrame, Dict[str, Any]]:
    """Map live Open-Meteo weather and air quality metrics into trained model feature columns."""
    now = datetime.now(timezone.utc)
    week_of_year = int(now.isocalendar().week)
    month = int(now.month)

    WEEKLY_TRAINED_DISEASES = {
        "Dengue",
        "Influenza",
        "Respiratory Infections",
        "COVID-19",
        "RSV",
    }
    DAILY_TRAINED_DISEASES = {"Heat-related illness"}

    t_mean = weather_summary.get("temperature_mean")
    t_max = weather_summary.get("temperature_max") if weather_summary.get("temperature_max") is not None else t_mean
    t_min = weather_summary.get("temperature_min") if weather_summary.get("temperature_min") is not None else t_mean
    rh = weather_summary.get("relative_humidity")
    precip = weather_summary.get("precipitation")
    wind = weather_summary.get("wind_speed")
    apparent = weather_summary.get("apparent_temperature") if weather_summary.get("apparent_temperature") is not None else t_max

    # Align aggregation window (weekly / daily vs instantaneous current) with each model's training data
    if disease_name in WEEKLY_TRAINED_DISEASES:
        if weather_summary.get("weekly_precipitation_sum") is not None:
            precip = weather_summary.get("weekly_precipitation_sum")
        if weather_summary.get("weekly_temp_min") is not None:
            t_min = weather_summary.get("weekly_temp_min")
        if weather_summary.get("weekly_temp_max") is not None:
            t_max = weather_summary.get("weekly_temp_max")
    elif disease_name in DAILY_TRAINED_DISEASES:
        if weather_summary.get("daily_precipitation_sum") is not None:
            precip = weather_summary.get("daily_precipitation_sum")

    dew_point = (
        compute_dew_point_c(t_mean, rh)
        if (t_mean is not None and rh is not None)
        else np.nan
    )
    temp_range = (
        round(float(t_max) - float(t_min), 2)
        if (t_max is not None and t_min is not None)
        else np.nan
    )

    value_pool: Dict[str, Any] = {
        "temperature_c": t_mean,
        "temperature_mean_c": t_mean,
        "temperature_max_c": t_max,
        "temp_max_c": t_max,
        "temp_min_c": t_min,
        "temperature_min_c": t_min,
        "apparent_temperature_max_c": apparent,
        "relative_humidity": rh,
        "precipitation_mm": precip,
        "dew_point_c": dew_point,
        "wind_speed_kmh": wind,
        "temp_range_c": temp_range,
        "week_of_year": week_of_year,
        "month": month,
        "is_monsoon_season": 1 if month in (6, 7, 8, 9, 10) else 0,
        "pm2_5": aq_summary.get("pm2_5"),
        "nitrogen_dioxide": aq_summary.get("nitrogen_dioxide"),
        "ozone": aq_summary.get("ozone"),
    }

    row = {}
    missing_live_features = []
    for feat in feature_names:
        val = value_pool.get(feat)
        if val is None or (isinstance(val, float) and np.isnan(val)):
            row[feat] = np.nan
            missing_live_features.append(feat)
        else:
            row[feat] = float(val)

    input_summary = {
        "weather": weather_summary,
        "air_quality": aq_summary,
        "model_features": {k: (None if pd.isna(v) else round(float(v), 2)) for k, v in row.items()},
        "missing_live_features": missing_live_features,
    }
    return pd.DataFrame([row], columns=feature_names), input_summary


def _extract_contributing_factors(
    pipeline: Any,
    feature_names: List[str],
    feature_row: pd.DataFrame,
) -> List[Dict[str, str]]:
    """Compute top contributing features from trained classifier weights/importances."""
    clf = pipeline.named_steps.get("clf") if hasattr(pipeline, "named_steps") else pipeline
    importances: Optional[np.ndarray] = None

    if hasattr(clf, "feature_importances_"):
        importances = np.asarray(clf.feature_importances_, dtype=float)
    elif hasattr(clf, "coef_"):
        coef = np.asarray(clf.coef_, dtype=float)
        importances = np.mean(np.abs(coef), axis=0)

    if importances is None or len(importances) != len(feature_names):
        importances = np.ones(len(feature_names), dtype=float) / max(1, len(feature_names))

    total = float(np.sum(importances)) or 1.0
    normalized = importances / total

    ranked = sorted(
        zip(feature_names, normalized),
        key=lambda item: item[1],
        reverse=True,
    )

    factors: List[Dict[str, str]] = []
    for feat, weight in ranked[:4]:
        raw_val = feature_row[feat].iloc[0]
        val_str = "Imputed (unavailable live)" if pd.isna(raw_val) else f"{float(raw_val):.2f}"
        factors.append({
            "feature": FEATURE_HUMAN_LABELS.get(feat, feat),
            "value": val_str,
            "impact": f"{weight * 100:.1f}% model weight",
        })
    return factors


def run_disease_prediction(
    disease_name: str,
    weather_summary: Dict[str, Optional[float]],
    aq_summary: Dict[str, Optional[float]],
) -> Dict[str, Any]:
    """Run trained ML model inference for a given disease and environmental snapshot."""
    slug = disease_slug(disease_name)
    model_path = SAVED_MODELS_DIR / f"{slug}.joblib"
    metrics_report = load_model_metrics()
    model_meta = (metrics_report.get("models") or {}).get(disease_name)

    if not model_path.exists() or not model_meta:
        return {
            "model_available": False,
            "reason": (
                f"Trained ML model for '{disease_name}' is not available yet. "
                "Please download the public datasets (`python -m backend.ml.download_datasets`) "
                "and run model training (`python -m backend.ml.train_model`) before running predictions."
            ),
        }

    feature_names: List[str] = model_meta.get("feature_names", [])
    if not feature_names:
        return {
            "model_available": False,
            "reason": f"Model metadata for '{disease_name}' is missing feature definitions.",
        }

    pipeline = _load_pipeline(model_path)
    X_row, input_summary = _build_feature_row(disease_name, feature_names, weather_summary, aq_summary)

    # Require at least half of the model's features to be genuinely observed from live APIs
    observed_count = len(feature_names) - len(input_summary["missing_live_features"])
    if observed_count == 0 or (len(feature_names) >= 2 and observed_count < len(feature_names) / 2):
        return {
            "model_available": False,
            "reason": (
                f"Insufficient live environmental measurements to run '{disease_name}' prediction safely "
                f"(missing: {', '.join(input_summary['missing_live_features'])})."
            ),
        }

    risk_level = str(pipeline.predict(X_row)[0])
    confidence_score: Optional[float] = None
    if hasattr(pipeline, "predict_proba"):
        probs = pipeline.predict_proba(X_row)[0]
        confidence_score = round(float(np.max(probs)), 4)

    factors = _extract_contributing_factors(pipeline, feature_names, X_row)
    selected_algo = model_meta.get("selected_algorithm", "Scikit-learn Classifier")
    f1_val = model_meta.get("metrics", {}).get("f1_weighted")
    algo_label = f"{selected_algo} (eval F1={f1_val})" if f1_val is not None else selected_algo

    return {
        "model_available": True,
        "risk_level": risk_level,
        "confidence_score": confidence_score,
        "model_used": algo_label,
        "input_summary": input_summary,
        "contributing_factors": factors,
        "limitations": model_meta.get(
            "limitations",
            "Environmental indicators reflect risk suitability and do not confirm active outbreaks.",
        ),
        "dataset_source": model_meta.get("dataset_source", ""),
    }
