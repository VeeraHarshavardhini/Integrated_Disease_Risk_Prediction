"""Rule-grounded Early Warning & Alert generation from validated ML predictions and climate thresholds."""

import json
from datetime import timedelta
from typing import Any, Dict, List, Optional
from sqlalchemy.orm import Session

from backend.models import Alert, Location, Prediction, User, UserPreference, utcnow

SEVERITY_RANK = {"Low": 1, "Medium": 2, "High": 3}


def _recent_duplicate_exists(db: Session, user_id: int, location_id: int, title: str, hours: int = 6) -> bool:
    """Avoid creating duplicate identical alerts within a short window."""
    cutoff = utcnow() - timedelta(hours=hours)
    return (
        db.query(Alert)
        .filter(
            Alert.user_id == user_id,
            Alert.location_id == location_id,
            Alert.title == title,
            Alert.created_at >= cutoff,
        )
        .first()
        is not None
    )


def maybe_create_alert_for_prediction(
    db: Session,
    user: User,
    location: Location,
    prediction: Prediction,
    weather_summary: Dict[str, Optional[float]],
    aq_summary: Dict[str, Optional[float]],
    recommendations: List[str],
) -> Optional[Alert]:
    """
    Create an alert ONLY from a validated backend prediction and documented climate thresholds.
    Respects user's preferred alert_threshold unless severe environmental triggers occur.
    """
    pref = db.query(UserPreference).filter(UserPreference.user_id == user.id).first()
    if pref and not pref.email_notifications:
        return None
    min_threshold = pref.alert_threshold if pref else "Medium"

    risk_level = prediction.risk_level
    us_aqi = aq_summary.get("us_aqi")
    pm25 = aq_summary.get("pm2_5")
    temp_max = weather_summary.get("temperature_max")
    temp_mean = weather_summary.get("temperature_mean")
    humidity = weather_summary.get("relative_humidity")
    precip = weather_summary.get("precipitation")

    label_prefix = (
        "Surveillance rule assessment"
        if "Non-ML" in (prediction.model_used or "")
        else "ML prediction"
    )
    reason_parts = [
        f"{label_prefix} classified {prediction.disease_name} ({prediction.prediction_period}) as {risk_level} ({prediction.model_used})."
    ]
    severity = risk_level

    # Documented climate & environmental triggers per disease category
    # Poor AQI worsens airway conditions (Asthma/COPD, general Respiratory Infections, HMPV),
    # NOT viral outbreaks like COVID-19 or RSV directly.
    if prediction.disease_name in ("Asthma/COPD risk", "Respiratory Infections", "HMPV"):
        if us_aqi is not None and float(us_aqi) > 150:
            severity = "High"
            reason_parts.append(f"US AQI reached {us_aqi} (Unhealthy > 150).")
        elif us_aqi is not None and float(us_aqi) > 100 and SEVERITY_RANK.get(severity, 1) < 2:
            severity = "Medium"
            reason_parts.append(f"US AQI reached {us_aqi} (Sensitive Groups > 100).")
        if pm25 is not None and float(pm25) >= 55.0:
            severity = "High"
            reason_parts.append(f"PM2.5 measured {pm25} µg/m³ (>= 55 µg/m³ high threshold).")

    if prediction.disease_name == "Heat-related illness" and temp_max is not None:
        if float(temp_max) >= 40.0:
            severity = "High"
            reason_parts.append(f"Maximum temperature reached {temp_max}°C (>= 40°C heat threshold).")
        elif float(temp_max) >= 38.0 and SEVERITY_RANK.get(severity, 1) < 2:
            severity = "Medium"
            reason_parts.append(f"Maximum temperature reached {temp_max}°C (>= 38°C warm advisory).")

    if prediction.disease_name in ("Cholera", "Acute Diarrheal Diseases") and precip is not None:
        if float(precip) >= 50.0:
            severity = "High"
            reason_parts.append(f"Heavy rainfall {precip} mm (>= 50 mm flood/contamination threshold).")
        elif float(precip) >= 20.0 and SEVERITY_RANK.get(severity, 1) < 2:
            severity = "Medium"
            reason_parts.append(f"Significant rainfall {precip} mm (>= 20 mm waterlogging advisory).")

    if prediction.disease_name in ("Dengue", "Malaria", "Chikungunya"):
        if (
            temp_mean is not None
            and humidity is not None
            and 25.0 <= float(temp_mean) <= 36.0
            and float(humidity) >= 70.0
        ):
            reason_parts.append(
                f"Warm & humid conditions ({temp_mean}°C, {humidity}% RH) favor mosquito breeding."
            )

    if SEVERITY_RANK.get(severity, 1) < SEVERITY_RANK.get(min_threshold, 2):
        return None

    period_tag = {
        "current": "Today",
        "24h_forecast": "Next 24h",
        "7d_outlook": "Next 7 Days",
    }.get(prediction.prediction_period, prediction.prediction_period)

    title = f"{severity} {prediction.disease_name} Risk ({period_tag}) — {location.name}"
    if _recent_duplicate_exists(db, user.id, location.id, title):
        return None

    alert = Alert(
        user_id=user.id,
        location_id=location.id,
        prediction_id=prediction.id,
        title=title,
        disease_or_factor=prediction.disease_name,
        severity=severity,
        reason=" ".join(reason_parts),
        recommendations_json=json.dumps(recommendations),
        is_read=False,
    )
    db.add(alert)
    db.commit()
    db.refresh(alert)
    return alert


def evaluate_climate_threshold_alerts(
    db: Session,
    user: User,
    location: Location,
    current_weather: Dict[str, Optional[float]],
    future_weather: Dict[str, Optional[float]],
    current_aq: Dict[str, Optional[float]],
    future_aq: Dict[str, Optional[float]],
) -> List[Alert]:
    """
    Generate transparent environmental early-warning advisories from live/forecast
    climate thresholds (even when an ML model hasn't been trained yet).
    """
    candidates = []

    for period_label, w, aq in [
        ("Today", current_weather, current_aq),
        ("Next 7 Days", future_weather, future_aq),
    ]:
        t_max = w.get("temperature_max")
        t_mean = w.get("temperature_mean")
        rh = w.get("relative_humidity")
        rain = w.get("precipitation")
        aqi = aq.get("us_aqi")

        if t_max is not None and float(t_max) >= 38.0:
            sev = "High" if float(t_max) >= 40.0 else "Medium"
            candidates.append((
                f"{sev} Heatwave Climate Alert ({period_label}) — {location.name}",
                "Heat-related illness",
                sev,
                f"Live/forecast max temperature is {t_max}°C ({period_label}).",
                [
                    "Avoid direct midday sun between 11 AM and 4 PM.",
                    "Drink plenty of water or ORS regularly.",
                ],
            ))

        if aqi is not None and float(aqi) > 100:
            sev = "High" if float(aqi) > 150 else "Medium"
            candidates.append((
                f"{sev} Poor Air Quality Alert ({period_label}) — {location.name}",
                "Asthma/COPD risk",
                sev,
                f"Live/forecast US AQI is {aqi} ({period_label}, threshold > 100).",
                [
                    "Wear an N95 mask outdoors and avoid heavy traffic roads.",
                    "Keep windows closed during dusty hours and keep inhalers handy.",
                ],
            ))

        if rain is not None and float(rain) >= 20.0:
            sev = "High" if float(rain) >= 50.0 else "Medium"
            candidates.append((
                f"{sev} Heavy Rain & Water-Borne Alert ({period_label}) — {location.name}",
                "Cholera",
                sev,
                f"Live/forecast rainfall reached {rain} mm ({period_label}, >= 20 mm threshold).",
                [
                    "Drink only boiled or purified water.",
                    "Clear stagnant rainwater around homes to stop mosquito breeding.",
                ],
            ))

        if t_mean is not None and rh is not None and 25.0 <= float(t_mean) <= 36.0 and float(rh) >= 75.0:
            candidates.append((
                f"Medium Mosquito-Breeding Weather Alert ({period_label}) — {location.name}",
                "Dengue",
                "Medium",
                f"Warm ({t_mean}°C) and humid ({rh}% RH) conditions ({period_label}) favor mosquito breeding.",
                [
                    "Cover water containers and empty flower pots/coolers.",
                    "Use mosquito nets and repellent during morning and evening.",
                ],
            ))

    created: List[Alert] = []
    for title, factor, sev, reason, recs in candidates:
        if _recent_duplicate_exists(db, user.id, location.id, title):
            continue
        alert = Alert(
            user_id=user.id,
            location_id=location.id,
            prediction_id=None,
            title=title,
            disease_or_factor=factor,
            severity=sev,
            reason=reason,
            recommendations_json=json.dumps(recs),
            is_read=False,
        )
        db.add(alert)
        db.commit()
        db.refresh(alert)
        created.append(alert)

    return created


def serialize_alert(alert: Alert, location_name: str) -> Dict[str, Any]:
    """Convert SQLAlchemy Alert model into API response dict."""
    return {
        "id": alert.id,
        "location_id": alert.location_id,
        "location_name": location_name,
        "prediction_id": alert.prediction_id,
        "title": alert.title,
        "disease_or_factor": alert.disease_or_factor,
        "severity": alert.severity,
        "reason": alert.reason,
        "recommendations": json.loads(alert.recommendations_json),
        "is_read": alert.is_read,
        "created_at": alert.created_at,
    }
