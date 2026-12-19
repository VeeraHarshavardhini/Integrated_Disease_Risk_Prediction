"""Disease-specific preventive guidance and prediction orchestration service."""

import asyncio
import json
from datetime import timedelta
from typing import Any, Dict, List, Optional

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.ml.hmis_loader import lookup_epidemiological_context
from backend.ml.predict import load_model_metrics, run_disease_prediction
from backend.models import Location, Prediction, User, utcnow
from backend.schemas import ADVISORY_VIRUSES, SUPPORTED_DISEASES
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
    "COVID-19": {
        "Low": [
            "Keep indoor spaces well ventilated and wash hands frequently.",
            "Stay up to date with recommended COVID-19 booster vaccinations.",
        ],
        "Medium": [
            "Wear a well-fitted mask in crowded indoor spaces or public transport.",
            "Open windows for cross-ventilation and test early if fever or sore throat starts.",
        ],
        "High": [
            "Wear an N95/KN95 mask in crowded or poorly ventilated indoor areas.",
            "Isolate and get tested promptly if you develop fever, cough, loss of taste/smell, or fatigue.",
            "Elderly and high-risk individuals should consult a doctor early for antiviral evaluation.",
        ],
    },
    "RSV": {
        "Low": [
            "Wash hands with soap before touching infants or elderly family members.",
            "Keep shared toys, surfaces, and indoor air clean and ventilated.",
        ],
        "Medium": [
            "Keep infants and older adults away from anyone with cold, cough, or runny nose.",
            "Avoid crowded closed indoor gatherings during cool or damp weather.",
        ],
        "High": [
            "Protect babies, toddlers, and elders by limiting close contact with symptomatic individuals.",
            "Use a mask around vulnerable people if you have mild cold symptoms and sanitize hands often.",
            "Seek immediate medical care if an infant or elder develops fast breathing or wheezing.",
        ],
    },
    "HMPV": {
        "Low": [
            "Wash hands frequently with soap and water and cover coughs/sneezes.",
            "Keep indoor living spaces airy and avoid dusty or smoky air.",
        ],
        "Medium": [
            "Wear a mask in crowded indoor places, schools, or public transit during cool/humid weather.",
            "Protect young children, older adults, and asthma patients from cold drafts and poor air.",
        ],
        "High": [
            "Wear a well-fitted mask in crowded or polluted areas and keep indoor rooms ventilated.",
            "Isolate at home if fever, cough, nasal congestion, or wheezing develops.",
            "Seek prompt medical attention if breathing difficulty or persistent high fever occurs.",
        ],
    },
    "Nipah": {
        "Low": [
            "Wash all fruits thoroughly before eating and discard any fruit with bite marks.",
            "Maintain regular hand hygiene after outdoor or agricultural activities.",
        ],
        "Medium": [
            "Avoid consuming raw date-palm sap/toddy or unwashed fallen fruits in endemic areas.",
            "Follow local district health advisories and avoid close contact with sick animals.",
        ],
        "High": [
            "Strictly avoid raw palm sap, half-eaten fruits, and unprotected contact with sick individuals or bats/pigs.",
            "Seek immediate hospital evaluation for fever with headache, drowsiness, or confusion.",
            "Follow isolation and PPE guidelines issued by state public-health authorities.",
        ],
    },
    "Mpox": {
        "Low": [
            "Practice good hand hygiene with soap and water or alcohol-based sanitizer.",
            "Avoid sharing towels, bedding, or personal items with anyone who has an unexplained rash.",
        ],
        "Medium": [
            "Watch for fever, swollen lymph nodes, or skin blisters after close contact or travel.",
            "Keep skin clean and consult a clinic promptly if a new rash or lesions appear.",
        ],
        "High": [
            "Avoid close skin-to-skin contact with anyone showing rash or blister symptoms.",
            "Isolate and get tested immediately if fever and characteristic skin lesions develop.",
            "Disinfect shared linens and surfaces and follow public-health contact tracing advice.",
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


def _evaluate_surveillance_virus(
    disease_name: str,
    weather_summary: Dict[str, Optional[float]],
    aq_summary: Dict[str, Optional[float]],
    epi_ctx: Dict[str, Any],
) -> Dict[str, Any]:
    """
    Evaluate emerging/surveillance viruses (HMPV, Nipah, Mpox) using transparent
    environmental suitability, air quality, and local HMIS context (non-ML).
    """
    temp_mean = weather_summary.get("temperature_mean")
    humidity = weather_summary.get("relative_humidity")
    rain = weather_summary.get("precipitation")
    us_aqi = aq_summary.get("us_aqi")
    pm25 = aq_summary.get("pm2_5")
    has_hmis = bool(epi_ctx.get("epidemiological_available"))

    risk_level = "Low"
    factors: List[Dict[str, str]] = []

    if disease_name == "HMPV":
        cool_weather = temp_mean is not None and float(temp_mean) <= 22.0
        humid_weather = humidity is not None and float(humidity) >= 70.0
        poor_air = (us_aqi is not None and float(us_aqi) > 100) or (pm25 is not None and float(pm25) >= 35.0)
        very_poor_air = (us_aqi is not None and float(us_aqi) > 150) or (pm25 is not None and float(pm25) >= 55.0)

        if very_poor_air or (cool_weather and humid_weather and poor_air):
            risk_level = "High"
        elif cool_weather or poor_air or (humid_weather and has_hmis):
            risk_level = "Medium"

        factors = [
            {"feature": "Mean Temperature (°C)", "value": f"{temp_mean:.1f}" if temp_mean is not None else "N/A", "impact": "Cooler air favors respiratory spread"},
            {"feature": "Relative Humidity (%)", "value": f"{humidity:.0f}%" if humidity is not None else "N/A", "impact": "Seasonal viral survival context"},
            {"feature": "Air Quality (US AQI)", "value": f"{us_aqi:.0f}" if us_aqi is not None else "N/A", "impact": "Airway irritation modifier"},
        ]
        limitations = (
            "HMPV lacks an open historical climate-correlated ML training dataset; risk is estimated from "
            "seasonal respiratory conditions (temperature, humidity, AQI) and local HMIS data when provided."
        )
    elif disease_name == "Nipah":
        warm_humid = (
            temp_mean is not None and 24.0 <= float(temp_mean) <= 34.0
            and humidity is not None and float(humidity) >= 75.0
        )
        heavy_rain = rain is not None and float(rain) >= 20.0
        if has_hmis and (epi_ctx.get("baseline_cases") or 0) > 0:
            risk_level = "High" if (warm_humid or heavy_rain) else "Medium"
        elif warm_humid and heavy_rain:
            risk_level = "Medium"

        factors = [
            {"feature": "Local HMIS Surveillance", "value": "Matched" if has_hmis else "None", "impact": "Primary spillover indicator"},
            {"feature": "Relative Humidity (%)", "value": f"{humidity:.0f}%" if humidity is not None else "N/A", "impact": "Tropical foraging season context"},
            {"feature": "Precipitation (mm)", "value": f"{rain:.1f}" if rain is not None else "N/A", "impact": "Seasonal moisture context"},
        ]
        limitations = (
            "Nipah is a rare zoonotic spillover virus (fruit bats / close contact) not predictable from weather alone; "
            "this advisory relies on local HMIS surveillance and seasonal precaution rules."
        )
    else:  # Mpox
        if has_hmis and (epi_ctx.get("baseline_cases") or 0) > 0:
            risk_level = "Medium"
        factors = [
            {"feature": "Local HMIS Surveillance", "value": "Matched" if has_hmis else "None", "impact": "Primary outbreak indicator"},
            {"feature": "Mean Temperature (°C)", "value": f"{temp_mean:.1f}" if temp_mean is not None else "N/A", "impact": "Skin hygiene & comfort context"},
            {"feature": "Relative Humidity (%)", "value": f"{humidity:.0f}%" if humidity is not None else "N/A", "impact": "Environmental context"},
        ]
        limitations = (
            "Mpox spreads primarily through close physical contact rather than climate; risk defaults to Low advisory "
            "unless local epidemiological/HMIS case feeds indicate activity."
        )

    return {
        "model_available": True,
        "risk_level": risk_level,
        "confidence_score": None,
        "model_used": "Environmental & HMIS Surveillance Rules (Non-ML)",
        "input_summary": {
            "weather": weather_summary,
            "air_quality": aq_summary,
            "model_features": {},
            "missing_live_features": [],
        },
        "contributing_factors": factors,
        "limitations": limitations,
        "dataset_source": "Public-Health Surveillance & Climate Advisory Rules",
    }


async def execute_prediction(
    db: Session,
    user: User,
    location: Location,
    disease_name: str,
    prediction_period: str,
) -> Dict[str, Any]:
    """Collect live API inputs, check HMIS data, run ML inference, persist prediction & alerts."""
    weather_res, aq_res = await asyncio.gather(
        fetch_weather(location.latitude, location.longitude, forecast_days=7),
        fetch_air_quality(location.latitude, location.longitude, forecast_days=5),
        return_exceptions=True,
    )
    if isinstance(weather_res, Exception):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Unable to retrieve live weather data for prediction: {weather_res}",
        ) from weather_res
    weather_data = weather_res

    if isinstance(aq_res, Exception):
        if disease_name == "Asthma/COPD risk":
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"Unable to retrieve required air quality data for Asthma/COPD prediction: {aq_res}",
            ) from aq_res
        aq_data = {"current": {}, "hourly": {}}
    else:
        aq_data = aq_res

    weather_summary = summarize_weather_for_period(weather_data, prediction_period)
    aq_summary = summarize_air_quality_for_period(aq_data, prediction_period)
    epi_ctx = lookup_epidemiological_context(location.name, location.state, disease_name)

    if disease_name in ADVISORY_VIRUSES:
        ml_result = _evaluate_surveillance_virus(disease_name, weather_summary, aq_summary, epi_ctx)
    else:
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
    weather_res, aq_res = await asyncio.gather(
        fetch_weather(location.latitude, location.longitude, forecast_days=7),
        fetch_air_quality(location.latitude, location.longitude, forecast_days=5),
        return_exceptions=True,
    )
    if isinstance(weather_res, Exception):
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Unable to retrieve live weather data for location scan: {weather_res}",
        ) from weather_res
    weather_data = weather_res
    aq_data = {"current": {}, "hourly": {}} if isinstance(aq_res, Exception) else aq_res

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

    recent_cache: Dict[tuple, Prediction] = {}
    if not force:
        recent_rows = (
            db.query(Prediction)
            .filter(
                Prediction.user_id == user.id,
                Prediction.location_id == location.id,
                Prediction.created_at >= cutoff,
            )
            .order_by(Prediction.created_at.desc(), Prediction.id.desc())
            .all()
        )
        for row in recent_rows:
            key = (row.disease_name, row.prediction_period)
            if key not in recent_cache:
                recent_cache[key] = row

    epi_cache: Dict[str, Dict[str, Any]] = {}

    for period, w_summary, aq_summary, target_map in [
        ("current", current_weather, current_aq, present_map),
        ("7d_outlook", future_weather, future_aq, future_map),
    ]:
        for disease in SUPPORTED_DISEASES:
            if not force and (disease, period) in recent_cache:
                target_map[disease] = serialize_prediction(recent_cache[(disease, period)], location.display_name)
                continue

            if disease not in epi_cache:
                epi_cache[disease] = lookup_epidemiological_context(location.name, location.state, disease)
            epi_ctx = epi_cache[disease]

            if disease in ADVISORY_VIRUSES:
                ml_result = _evaluate_surveillance_virus(disease, w_summary, aq_summary, epi_ctx)
            else:
                if disease not in trained_models:
                    continue

                ml_result = run_disease_prediction(disease, w_summary, aq_summary)
                if not ml_result.get("model_available"):
                    continue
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
