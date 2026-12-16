"""Disease-specific preventive guidance and prediction orchestration service."""

import json
from datetime import timedelta
from typing import Any, Dict, List

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.ml.hmis_loader import lookup_epidemiological_context
from backend.ml.predict import load_model_metrics, run_disease_prediction
from backend.models import Location, Prediction, User, utcnow
from backend.schemas import SUPPORTED_DISEASES
from backend.services.air_quality_service import (
    AirQualityServiceError,
    fetch_air_quality,
    summarize_air_quality_for_period,
)
from backend.services.alert_service import (
    evaluate_climate_threshold_alerts,
    maybe_create_alert_for_prediction,
)
from backend.services.weather_service import (
    WeatherServiceError,
    fetch_weather,
    summarize_weather_for_period,
)

DISEASE_RECOMMENDATIONS: Dict[str, Dict[str, List[str]]] = {
    "Dengue": {
        "Low": [
            "Empty water from flower pots, buckets, and coolers once a week.",
            "Keep windows closed or screened in the evening.",
        ],
        "Medium": [
            "Clean and empty stagnant water around your home every 2–3 days.",
            "Use mosquito repellent cream or coils during morning and evening.",
            "Visit a clinic if you get sudden fever or headache.",
        ],
        "High": [
            "Cover all water tanks/drums and remove any standing rainwater nearby.",
            "Wear full-sleeve clothes and sleep under a mosquito net.",
            "Use mosquito repellent regularly during morning and evening.",
            "See a doctor immediately if you get high fever, body pain, or rash.",
        ],
    },
    "Malaria": {
        "Low": [
            "Keep drains around your house clear so rainwater does not collect.",
            "Use a bed net at night if mosquitoes are present.",
        ],
        "Medium": [
            "Sleep under a mosquito net every night.",
            "Fill or drain small puddles near your home after rain.",
            "Get a blood test early if you have fever with chills.",
        ],
        "High": [
            "Always sleep under a treated mosquito net and use mosquito repellent at night.",
            "Keep doors and windows screened and remove stagnant water nearby.",
            "Visit a doctor immediately for testing if you get fever and shivering.",
        ],
    },
    "Chikungunya": {
        "Low": [
            "Empty unused containers, tires, and plant trays where rainwater collects.",
            "Keep home water storage tightly covered.",
        ],
        "Medium": [
            "Wear full sleeves and use mosquito repellent during the daytime.",
            "Check coolers, buckets, and rooftops for standing water.",
            "See a doctor if fever and joint pain start.",
        ],
        "High": [
            "Remove all standing water inside and outside your house immediately.",
            "Use mosquito repellent during the day and sleep under nets.",
            "Seek medical care early if you develop fever with severe joint pain.",
        ],
    },
    "Cholera": {
        "Low": [
            "Drink clean, filtered, or boiled water.",
            "Wash hands with soap before eating and after using the toilet.",
        ],
        "Medium": [
            "Drink only boiled or purified water, especially after heavy rain.",
            "Avoid street ice, raw cut fruits, and uncovered outside food.",
            "Keep ORS packets at home and drink fluids if stomach upset starts.",
        ],
        "High": [
            "Boil or purify all drinking and cooking water before use.",
            "Avoid walking in floodwater and eat only freshly cooked hot food.",
            "Drink ORS right away and go to a hospital immediately for watery diarrhea.",
        ],
    },
    "Acute Diarrheal Diseases": {
        "Low": [
            "Wash hands with soap before meals and keep food covered.",
            "Drink clean filtered or boiled water.",
        ],
        "Medium": [
            "Boil drinking water during rainy or hot days.",
            "Avoid stale or unrefrigerated food and keep ORS ready.",
        ],
        "High": [
            "Use only boiled or purified water for drinking and cooking.",
            "Give ORS and clean fluids immediately if loose motions start, especially for children.",
            "Visit a doctor quickly if diarrhea or weakness continues.",
        ],
    },
    "Influenza": {
        "Low": [
            "Wash hands often and keep rooms airy with fresh air.",
            "Cover your mouth and nose when coughing or sneezing.",
        ],
        "Medium": [
            "Keep windows open for fresh air and avoid crowded closed rooms.",
            "Children and elderly people should stay warm and rest if feeling unwell.",
            "Consult a doctor if fever, cough, or sore throat lasts more than 2 days.",
        ],
        "High": [
            "Wear a mask in crowded places and wash hands frequently.",
            "Stay home and rest if you have fever, cold, or body aches.",
            "Elderly people and children should see a doctor early for flu symptoms.",
        ],
    },
    "Respiratory Infections": {
        "Low": [
            "Keep indoor rooms ventilated and avoid smoke or heavy dust.",
            "Wash hands regularly after returning from outside.",
        ],
        "Medium": [
            "Wear a mask in dusty roads, traffic, or crowded buses.",
            "Protect children and elders from sudden cold air and outdoor pollution.",
        ],
        "High": [
            "Wear a good mask in crowded or polluted places.",
            "Stay indoors when dust/pollution is high and avoid smoke.",
            "See a doctor early if cough, fever, or breathing trouble develops.",
        ],
    },
    "Asthma/COPD risk": {
        "Low": [
            "Air is clean enough for normal outdoor walks.",
            "Keep taking your regular prescribed inhaler if you use one.",
        ],
        "Medium": [
            "Avoid heavy exercise near busy roads or dusty areas.",
            "Keep your rescue inhaler with you when going outside.",
        ],
        "High": [
            "Stay indoors with windows closed when outdoor air/dust is poor.",
            "Wear an N95 mask if you must go outside and avoid smoke.",
            "Keep your inhaler nearby and seek medical help immediately if breathing gets hard.",
        ],
    },
    "Heat-related illness": {
        "Low": [
            "Drink enough water throughout the day.",
            "Wear light cotton clothes outdoors.",
        ],
        "Medium": [
            "Drink water regularly even before you feel thirsty.",
            "Take rest in the shade during hot afternoon hours.",
            "Check on elderly family members and outdoor workers.",
        ],
        "High": [
            "Avoid going outside in direct sun between 11 AM and 4 PM.",
            "Drink plenty of water, buttermilk, or ORS to stay hydrated.",
            "Get medical help immediately if someone feels dizzy, weak, or stops sweating.",
        ],
    },
}


def _build_explanation(
    disease_name: str,
    location_name: str,
    period: str,
    risk_level: str,
    factors: List[Dict[str, str]],
    epi_ctx: Dict[str, Any],
) -> str:
    """Create a short, plain-language summary anyone can easily understand."""
    short_place = location_name.split(",")[0].strip()
    period_text = {
        "current": "Today's weather",
        "24h_forecast": "Next 24 hours forecast",
        "7d_outlook": "This week's weather outlook",
    }.get(period, "Current conditions")

    risk_meaning = {
        "Low": "looks safe with low risk",
        "Medium": "shows moderate risk — take basic precautions",
        "High": "shows high risk — please follow safety precautions carefully",
    }.get(risk_level, f"shows {risk_level} risk")

    return (
        f"{period_text} in {short_place} {risk_meaning} for {disease_name}. "
        "This is a weather-based early warning, not a medical test."
    )


async def execute_prediction(
    db: Session,
    user: User,
    location: Location,
    disease_name: str,
    prediction_period: str,
) -> Dict[str, Any]:
    """Collect live API inputs, check HMIS data, run ML inference, persist prediction & alerts."""
    try:
        weather_data = await fetch_weather(location.latitude, location.longitude, forecast_days=7)
    except WeatherServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Unable to retrieve live weather data for prediction: {exc}",
        ) from exc

    try:
        aq_data = await fetch_air_quality(location.latitude, location.longitude, forecast_days=5)
    except AirQualityServiceError as exc:
        if disease_name == "Asthma/COPD risk":
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Unable to retrieve required air quality data for Asthma/COPD prediction: {exc}",
            ) from exc
        aq_data = {"current": {}, "hourly": {}}

    weather_summary = summarize_weather_for_period(weather_data, prediction_period)
    aq_summary = summarize_air_quality_for_period(aq_data, prediction_period)
    epi_ctx = lookup_epidemiological_context(location.name, location.state, disease_name)

    ml_result = run_disease_prediction(disease_name, weather_summary, aq_summary)
    if not ml_result.get("model_available"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=ml_result.get("reason", "Trained ML model unavailable."),
        )

    risk_level = ml_result["risk_level"]
    factors = ml_result["contributing_factors"]
    recommendations = DISEASE_RECOMMENDATIONS.get(disease_name, {}).get(
        risk_level,
        ["Monitor local public-health advisories and environmental conditions."],
    )
    explanation = _build_explanation(
        disease_name,
        location.display_name,
        prediction_period,
        risk_level,
        factors,
        epi_ctx,
    )
    limitations = f"{ml_result['limitations']} {epi_ctx['summary']}"

    input_summary = {
        **ml_result["input_summary"],
        "epidemiological_context": epi_ctx,
        "dataset_source": ml_result.get("dataset_source"),
    }

    prediction = Prediction(
        user_id=user.id,
        location_id=location.id,
        disease_name=disease_name,
        prediction_period=prediction_period,
        risk_level=risk_level,
        confidence_score=ml_result.get("confidence_score"),
        model_used=ml_result["model_used"],
        input_summary_json=json.dumps(input_summary),
        explanation=explanation,
        contributing_factors_json=json.dumps(factors),
        recommendations_json=json.dumps(recommendations),
        data_limitations=limitations,
        epidemiological_available=bool(epi_ctx.get("epidemiological_available")),
    )
    db.add(prediction)
    db.commit()
    db.refresh(prediction)

    alert = maybe_create_alert_for_prediction(
        db=db,
        user=user,
        location=location,
        prediction=prediction,
        weather_summary=weather_summary,
        aq_summary=aq_summary,
        recommendations=recommendations,
    )

    return serialize_prediction(prediction, location.display_name, generated_alert_id=alert.id if alert else None)


def serialize_prediction(
    prediction: Prediction,
    location_name: str,
    generated_alert_id: int = None,
) -> Dict[str, Any]:
    """Convert SQLAlchemy Prediction row into API response dict."""
    return {
        "id": prediction.id,
        "location_id": prediction.location_id,
        "location_name": location_name,
        "disease_name": prediction.disease_name,
        "prediction_period": prediction.prediction_period,
        "risk_level": prediction.risk_level,
        "confidence_score": prediction.confidence_score,
        "model_used": prediction.model_used,
        "input_summary": json.loads(prediction.input_summary_json),
        "explanation": prediction.explanation,
        "contributing_factors": json.loads(prediction.contributing_factors_json),
        "recommendations": json.loads(prediction.recommendations_json),
        "data_limitations": prediction.data_limitations,
        "epidemiological_available": prediction.epidemiological_available,
        "created_at": prediction.created_at,
        "generated_alert_id": generated_alert_id,
    }


async def scan_location_present_and_future(
    db: Session,
    user: User,
    location: Location,
    force: bool = False,
) -> Dict[str, Any]:
    """
    Automatically evaluate Present (current) and Future (7d_outlook) disease risks
    across all trained ML models for a location, plus live/forecast climate alerts.
    """
    try:
        weather_data = await fetch_weather(location.latitude, location.longitude, forecast_days=7)
    except WeatherServiceError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Unable to retrieve live weather data for location scan: {exc}",
        ) from exc

    try:
        aq_data = await fetch_air_quality(location.latitude, location.longitude, forecast_days=5)
    except AirQualityServiceError:
        aq_data = {"current": {}, "hourly": {}}

    current_weather = summarize_weather_for_period(weather_data, "current")
    future_weather = summarize_weather_for_period(weather_data, "7d_outlook")
    current_aq = summarize_air_quality_for_period(aq_data, "current")
    future_aq = summarize_air_quality_for_period(aq_data, "7d_outlook")

    # Always evaluate documented live & forecast climate alert rules
    climate_alerts = evaluate_climate_threshold_alerts(
        db=db,
        user=user,
        location=location,
        current_weather=current_weather,
        future_weather=future_weather,
        current_aq=current_aq,
        future_aq=future_aq,
    )

    metrics_report = load_model_metrics()
    trained_models = metrics_report.get("models") or {}

    cutoff = utcnow() - timedelta(minutes=30)
    present_map: Dict[str, Any] = {d: None for d in SUPPORTED_DISEASES}
    future_map: Dict[str, Any] = {d: None for d in SUPPORTED_DISEASES}
    alerts_created_count = len(climate_alerts)

    for period, w_summary, aq_summary, target_map in [
        ("current", current_weather, current_aq, present_map),
        ("7d_outlook", future_weather, future_aq, future_map),
    ]:
        for disease in SUPPORTED_DISEASES:
            if not force:
                recent = (
                    db.query(Prediction)
                    .filter(
                        Prediction.user_id == user.id,
                        Prediction.location_id == location.id,
                        Prediction.disease_name == disease,
                        Prediction.prediction_period == period,
                        Prediction.created_at >= cutoff,
                    )
                    .order_by(Prediction.created_at.desc(), Prediction.id.desc())
                    .first()
                )
                if recent:
                    target_map[disease] = serialize_prediction(recent, location.display_name)
                    continue

            if disease not in trained_models:
                continue

            ml_result = run_disease_prediction(disease, w_summary, aq_summary)
            if not ml_result.get("model_available"):
                continue

            epi_ctx = lookup_epidemiological_context(location.name, location.state, disease)
            risk_level = ml_result["risk_level"]
            factors = ml_result["contributing_factors"]
            recommendations = DISEASE_RECOMMENDATIONS.get(disease, {}).get(
                risk_level,
                ["Monitor local public-health advisories and environmental conditions."],
            )
            explanation = _build_explanation(
                disease,
                location.display_name,
                period,
                risk_level,
                factors,
                epi_ctx,
            )
            limitations = f"{ml_result['limitations']} {epi_ctx['summary']}"
            input_summary = {
                **ml_result["input_summary"],
                "epidemiological_context": epi_ctx,
                "dataset_source": ml_result.get("dataset_source"),
            }

            pred = Prediction(
                user_id=user.id,
                location_id=location.id,
                disease_name=disease,
                prediction_period=period,
                risk_level=risk_level,
                confidence_score=ml_result.get("confidence_score"),
                model_used=ml_result["model_used"],
                input_summary_json=json.dumps(input_summary),
                explanation=explanation,
                contributing_factors_json=json.dumps(factors),
                recommendations_json=json.dumps(recommendations),
                data_limitations=limitations,
                epidemiological_available=bool(epi_ctx.get("epidemiological_available")),
            )
            db.add(pred)
            db.commit()
            db.refresh(pred)

            alert = maybe_create_alert_for_prediction(
                db=db,
                user=user,
                location=location,
                prediction=pred,
                weather_summary=w_summary,
                aq_summary=aq_summary,
                recommendations=recommendations,
            )
            if alert:
                alerts_created_count += 1

            target_map[disease] = serialize_prediction(
                pred,
                location.display_name,
                generated_alert_id=alert.id if alert else None,
            )

    return {
        "location_id": location.id,
        "location_name": location.display_name,
        "models_trained_count": len(trained_models),
        "present": present_map,
        "future": future_map,
        "alerts_created_count": alerts_created_count,
    }
