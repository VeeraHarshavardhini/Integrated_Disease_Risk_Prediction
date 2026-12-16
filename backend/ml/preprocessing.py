"""Dataset cleaning, missing-value handling, and canonical feature preprocessing."""

from pathlib import Path
from typing import Dict, List, Tuple
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
RAW_DATA_DIR = BASE_DIR / "datasets" / "raw"

RISK_LABELS = ["Low", "Medium", "High"]


def _col_or_nan(df: pd.DataFrame, col: str) -> pd.Series:
    """Return a numeric Series for col if present, else a NaN Series aligned with df."""
    if col in df.columns:
        return pd.to_numeric(df[col], errors="coerce")
    return pd.Series(np.nan, index=df.index, dtype=float)


def compute_dew_point_c(temp_c: float, relative_humidity: float) -> float:
    """Compute approximate dew point (Celsius) using the Magnus-Tetens formula."""
    rh = max(1.0, min(float(relative_humidity), 100.0))
    a, b = 17.625, 243.04
    alpha = np.log(rh / 100.0) + (a * float(temp_c)) / (b + float(temp_c))
    return round(float((b * alpha) / (a - alpha)), 2)


def _quantile_risk_labels(series: pd.Series) -> pd.Series:
    """Bin continuous epidemiological counts into Low / Medium / High risk classes."""
    clean = pd.to_numeric(series, errors="coerce")
    q33 = float(clean.quantile(0.33))
    q67 = float(clean.quantile(0.67))
    if q33 == q67:
        q67 = q33 + 1.0

    def classify(val: float) -> str:
        if val <= q33:
            return "Low"
        if val <= q67:
            return "Medium"
        return "High"

    return clean.apply(classify)


def prepare_dengue_dataset() -> Tuple[pd.DataFrame, pd.Series, Dict]:
    """Load and preprocess DengAI features and labels."""
    feat_path = RAW_DATA_DIR / "dengue_features_train.csv"
    label_path = RAW_DATA_DIR / "dengue_labels_train.csv"
    if not feat_path.exists() or not label_path.exists():
        raise FileNotFoundError("DengAI CSV files not found in datasets/raw/.")

    features_df = pd.read_csv(feat_path)
    labels_df = pd.read_csv(label_path)
    merged = pd.merge(features_df, labels_df, on=["city", "year", "weekofyear"], how="inner")
    merged = merged.dropna(subset=["total_cases"]).copy()

    # Convert Kelvin temperatures to Celsius to align with Open-Meteo live inputs
    temp_c = (_col_or_nan(merged, "reanalysis_air_temp_k") - 273.15).fillna(_col_or_nan(merged, "station_avg_temp_c"))
    temp_min_c = (_col_or_nan(merged, "reanalysis_min_air_temp_k") - 273.15).fillna(_col_or_nan(merged, "station_min_temp_c"))
    temp_max_c = (_col_or_nan(merged, "reanalysis_max_air_temp_k") - 273.15).fillna(_col_or_nan(merged, "station_max_temp_c"))
    dew_c = _col_or_nan(merged, "reanalysis_dew_point_temp_k") - 273.15
    precip = _col_or_nan(merged, "precipitation_amt_mm").fillna(_col_or_nan(merged, "reanalysis_precip_amt_kg_per_m2"))

    X = pd.DataFrame({
        "temperature_c": pd.to_numeric(temp_c, errors="coerce"),
        "temp_min_c": pd.to_numeric(temp_min_c, errors="coerce"),
        "temp_max_c": pd.to_numeric(temp_max_c, errors="coerce"),
        "relative_humidity": pd.to_numeric(merged["reanalysis_relative_humidity_percent"], errors="coerce"),
        "precipitation_mm": pd.to_numeric(precip, errors="coerce"),
        "dew_point_c": pd.to_numeric(dew_c, errors="coerce"),
        "week_of_year": pd.to_numeric(merged["weekofyear"], errors="coerce"),
    })
    y = _quantile_risk_labels(merged["total_cases"])

    metadata = {
        "dataset_source": "DengAI: Predicting Disease Spread (NOAA & CDC San Juan / Iquitos weekly records)",
        "target_definition": "Weekly total_cases binned at 33rd and 67th percentiles into Low, Medium, and High classes.",
        "feature_names": list(X.columns),
        "limitations": (
            "Trained on weekly historical records from San Juan (Puerto Rico) and Iquitos (Peru). "
            "Vector density, local sanitation, and real-time clinical case counts are not directly observed."
        ),
    }
    return X, y, metadata


def prepare_malaria_dataset() -> Tuple[pd.DataFrame, pd.Series, Dict]:
    """Load and preprocess Malaria climate-epidemiological dataset."""
    colombia_path = RAW_DATA_DIR / "malaria_climate.csv"
    epiclim_path = RAW_DATA_DIR / "epiclim_india.csv"

    if colombia_path.exists():
        df = pd.read_csv(colombia_path)
        cols_lower = {c.lower(): c for c in df.columns}
        temp_col = next((cols_lower[k] for k in cols_lower if "temp" in k), None)
        rain_col = next((cols_lower[k] for k in cols_lower if "rain" in k or "precip" in k), None)
        case_col = next((cols_lower[k] for k in cols_lower if "case" in k or "malaria" in k or "incid" in k or k == "y"), None)
        month_col = next((cols_lower[k] for k in cols_lower if "month" in k or "date" in k), None)

        if not (temp_col and rain_col and case_col):
            raise ValueError(f"Unable to map Malaria columns automatically from {list(df.columns)}")

        temp_vals = pd.to_numeric(df[temp_col], errors="coerce")
        if temp_vals.median() > 150:
            temp_vals = temp_vals - 273.15

        if month_col and "date" in month_col.lower():
            month_vals = pd.to_datetime(df[month_col], errors="coerce").dt.month.fillna(6)
        elif month_col:
            month_vals = pd.to_numeric(df[month_col], errors="coerce").fillna(6)
        else:
            month_vals = pd.Series(6, index=df.index)

        X = pd.DataFrame({
            "temperature_c": temp_vals,
            "precipitation_mm": pd.to_numeric(df[rain_col], errors="coerce"),
            "month": month_vals,
            "is_monsoon_season": month_vals.isin([6, 7, 8, 9, 10]).astype(int),
        })
        valid_mask = pd.to_numeric(df[case_col], errors="coerce").notna()
        X = X[valid_mask].copy()
        y = _quantile_risk_labels(df.loc[valid_mask, case_col])
        source = "Climate-Malaria Exposure Dataset (juandavidgutier/malaria_exposure_response)"
    elif epiclim_path.exists():
        df = pd.read_csv(epiclim_path, low_memory=False)
        cols_lower = {c.lower(): c for c in df.columns}
        disease_col = next((cols_lower[k] for k in cols_lower if "disease" in k), None)
        if disease_col:
            df = df[df[disease_col].astype(str).str.lower().str.contains("malaria", na=False)]
        temp_col = next((cols_lower[k] for k in cols_lower if "temp" in k), None)
        rain_col = next((cols_lower[k] for k in cols_lower if "preci" in k or "rain" in k), None)
        case_col = next((cols_lower[k] for k in cols_lower if "case" in k), None)
        mon_col = next((cols_lower[k] for k in cols_lower if "mon" in k), None)

        temp_vals = pd.to_numeric(df[temp_col], errors="coerce")
        if temp_vals.median() > 150:
            temp_vals = temp_vals - 273.15
        month_vals = pd.to_numeric(df[mon_col], errors="coerce").fillna(6) if mon_col else pd.Series(6, index=df.index)

        X = pd.DataFrame({
            "temperature_c": temp_vals,
            "precipitation_mm": pd.to_numeric(df[rain_col], errors="coerce"),
            "month": month_vals,
            "is_monsoon_season": month_vals.isin([6, 7, 8, 9, 10]).astype(int),
        })
        valid_mask = pd.to_numeric(df[case_col], errors="coerce").notna()
        X = X[valid_mask].copy()
        y = _quantile_risk_labels(df.loc[valid_mask, case_col])
        source = "EpiClim Weekly District-Wise All-India Climate-Health Dataset (Zenodo 14580510)"
    else:
        raise FileNotFoundError("Malaria dataset not found in datasets/raw/.")

    metadata = {
        "dataset_source": source,
        "target_definition": "Historical malaria incidence/cases binned into Low, Medium, and High risk tiers.",
        "feature_names": list(X.columns),
        "limitations": (
            "Model captures climate suitability (temperature, rainfall, seasonality) only. "
            "Mosquito control interventions, parasite prevalence, and local immunity are not included."
        ),
    }
    return X, y, metadata


def prepare_influenza_dataset() -> Tuple[pd.DataFrame, pd.Series, Dict]:
    """Load and preprocess CDC FluView + Open-Meteo Archive weather data."""
    path = RAW_DATA_DIR / "influenza_fluview_weather.csv"
    if not path.exists():
        raise FileNotFoundError("influenza_fluview_weather.csv not found in datasets/raw/.")

    df = pd.read_csv(path)
    df = df.dropna(subset=["wili"]).copy()

    X = pd.DataFrame({
        "temperature_mean_c": pd.to_numeric(df["temperature_mean_c"], errors="coerce"),
        "temperature_min_c": pd.to_numeric(df["temperature_min_c"], errors="coerce"),
        "relative_humidity": pd.to_numeric(df["relative_humidity"], errors="coerce"),
        "precipitation_mm": pd.to_numeric(df["precipitation_mm"], errors="coerce"),
        "wind_speed_kmh": pd.to_numeric(df["wind_speed_kmh"], errors="coerce"),
        "temp_range_c": pd.to_numeric(df["temperature_max_c"], errors="coerce") - pd.to_numeric(df["temperature_min_c"], errors="coerce"),
        "week_of_year": pd.to_numeric(df["week"], errors="coerce"),
    })

    # CDC ILINet national thresholds for Influenza-Like Illness (%)
    def classify_wili(val: float) -> str:
        if val < 2.0:
            return "Low"
        if val < 4.0:
            return "Medium"
        return "High"

    y = pd.to_numeric(df["wili"], errors="coerce").apply(classify_wili)
    if y.nunique() < 2:
        y = _quantile_risk_labels(df["wili"])

    metadata = {
        "dataset_source": "CDC FluView ILINet (CMU Delphi Epidata API) paired with Open-Meteo Historical Weather Archive",
        "target_definition": "Weighted Influenza-Like Illness (wILI %): <2.0% Low, 2.0-4.0% Medium, >=4.0% High.",
        "feature_names": list(X.columns),
        "limitations": (
            "Paired against US national wILI surveillance and centroid meteorology. "
            "Viral strain circulation, vaccination coverage, and indoor crowding are not directly measured."
        ),
    }
    return X, y, metadata


def prepare_asthma_dataset() -> Tuple[pd.DataFrame, pd.Series, Dict]:
    """Load and pivot NYC Open Data Air Quality & Asthma Health Impacts CSV."""
    path = RAW_DATA_DIR / "nyc_air_quality_asthma.csv"
    if not path.exists():
        raise FileNotFoundError("nyc_air_quality_asthma.csv not found in datasets/raw/.")

    df = pd.read_csv(path)
    df["data_value"] = pd.to_numeric(df["data_value"], errors="coerce")
    df = df.dropna(subset=["data_value", "name", "geo_join_id", "time_period"]).copy()

    # Map known pollutant and asthma outcome indicators
    name_lower = df["name"].astype(str).str.lower()
    df["indicator_key"] = None
    df.loc[name_lower.str.contains("fine particles") | name_lower.str.contains("pm 2.5"), "indicator_key"] = "pm2_5"
    df.loc[name_lower.str.contains("nitrogen dioxide") | name_lower.str.contains("no2"), "indicator_key"] = "nitrogen_dioxide"
    df.loc[name_lower.str.contains("ozone"), "indicator_key"] = "ozone"
    df.loc[name_lower.str.contains("asthma") & name_lower.str.contains("emergency"), "indicator_key"] = "asthma_ed_rate"
    df.loc[(df["indicator_key"].isna()) & name_lower.str.contains("asthma"), "indicator_key"] = "asthma_hospital_rate"

    filtered = df.dropna(subset=["indicator_key"]).copy()
    filtered["year_key"] = filtered["time_period"].astype(str).str.extract(r"(\d{4})")[0].fillna("all")

    pivoted = filtered.pivot_table(
        index=["geo_join_id", "year_key"],
        columns="indicator_key",
        values="data_value",
        aggfunc="mean",
    ).reset_index()

    target_col = "asthma_ed_rate" if "asthma_ed_rate" in pivoted.columns else "asthma_hospital_rate"
    if target_col not in pivoted.columns:
        raise ValueError("Asthma health outcome column could not be extracted from NYC Air Quality CSV.")

    pivoted = pivoted.dropna(subset=[target_col]).copy()
    feature_cols: List[str] = [c for c in ["pm2_5", "nitrogen_dioxide", "ozone"] if c in pivoted.columns]
    if not feature_cols:
        raise ValueError("Pollutant feature columns missing after pivoting NYC Air Quality CSV.")

    # Fill missing year-level pollutants from neighborhood-level averages when periods differ
    if pivoted[feature_cols].isna().all(axis=1).mean() > 0.5:
        geo_means = filtered.pivot_table(
            index="geo_join_id",
            columns="indicator_key",
            values="data_value",
            aggfunc="mean",
        )
        for col in feature_cols:
            if col in geo_means.columns:
                pivoted[col] = pivoted[col].fillna(pivoted["geo_join_id"].map(geo_means[col]))

    X = pivoted[feature_cols].copy()
    y = _quantile_risk_labels(pivoted[target_col])

    metadata = {
        "dataset_source": "NYC DOHMH Air Quality and Health Impacts (data.cityofnewyork.us/resource/c3uy-2p5r.csv)",
        "target_definition": f"{target_col} binned at 33rd and 67th percentiles into Low, Medium, and High risk.",
        "feature_names": feature_cols,
        "limitations": (
            "Neighborhood annual/seasonal surveillance averages from NYC DOHMH. "
            "Individual allergen exposure, smoking, and pre-existing clinical severity are not observed."
        ),
    }
    return X, y, metadata


def prepare_heat_illness_dataset() -> Tuple[pd.DataFrame, pd.Series, Dict]:
    """Load and preprocess NYC Heat Syndrome ED visits + Open-Meteo Archive weather."""
    path = RAW_DATA_DIR / "heat_illness_weather.csv"
    if not path.exists():
        raise FileNotFoundError("heat_illness_weather.csv not found in datasets/raw/.")

    df = pd.read_csv(path)
    df.columns = [c.strip() for c in df.columns]
    df["HEAT_ED_VISIT_COUNT"] = pd.to_numeric(df["HEAT_ED_VISIT_COUNT"], errors="coerce")
    df["END_DATE"] = pd.to_datetime(df["END_DATE"], errors="coerce")
    df = df.dropna(subset=["HEAT_ED_VISIT_COUNT", "END_DATE"]).copy()

    max_temp_f = _col_or_nan(df, "MAX_DAILY_TEMP")
    max_temp_c_from_f = (max_temp_f - 32.0) * (5.0 / 9.0)

    temp_max_c = _col_or_nan(df, "temperature_2m_max").fillna(max_temp_c_from_f)
    temp_mean_c = _col_or_nan(df, "temperature_2m_mean").fillna(temp_max_c - 3.5)
    apparent_max_c = _col_or_nan(df, "apparent_temperature_max").fillna(temp_max_c)
    humidity = _col_or_nan(df, "relative_humidity_2m_mean")
    wind_kmh = _col_or_nan(df, "wind_speed_10m_max")
    precip_mm = _col_or_nan(df, "precipitation_sum")

    X = pd.DataFrame({
        "temperature_max_c": temp_max_c,
        "temperature_mean_c": temp_mean_c,
        "apparent_temperature_max_c": apparent_max_c,
        "relative_humidity": humidity,
        "wind_speed_kmh": wind_kmh,
        "precipitation_mm": precip_mm,
        "month": df["END_DATE"].dt.month,
    })

    # Classify daily heat ED visit counts using empirical distribution percentiles
    y = _quantile_risk_labels(df["HEAT_ED_VISIT_COUNT"])

    metadata = {
        "dataset_source": "NYC DOHMH Heat Syndrome ED Data (nychealth/heat-syndrome-data) + Open-Meteo Archive",
        "target_definition": "Daily HEAT_ED_VISIT_COUNT binned at 33rd and 67th percentiles into Low, Medium, and High risk.",
        "feature_names": list(X.columns),
        "limitations": (
            "Trained on warm-season emergency department heat syndrome counts in New York City. "
            "Local urban heat island intensity, air-conditioning access, and occupational exposure vary by region."
        ),
    }
    return X, y, metadata


def _prepare_epiclim_disease(
    disease_label: str,
    keywords: List[str],
    limitations: str,
) -> Tuple[pd.DataFrame, pd.Series, Dict]:
    """Load and preprocess an Indian district epidemic series from EpiClim (Final_data.csv)."""
    path = RAW_DATA_DIR / "epiclim_india.csv"
    if not path.exists():
        raise FileNotFoundError("epiclim_india.csv not found in datasets/raw/.")

    df = pd.read_csv(path, low_memory=False)
    cols_lower = {c.lower(): c for c in df.columns}
    disease_col = next((cols_lower[k] for k in cols_lower if "disease" in k), None)
    temp_col = next((cols_lower[k] for k in cols_lower if "temp" in k), None)
    rain_col = next((cols_lower[k] for k in cols_lower if "preci" in k or "rain" in k), None)
    case_col = next((cols_lower[k] for k in cols_lower if "case" in k), None)
    mon_col = next((cols_lower[k] for k in cols_lower if k in ("mon", "month") or "month" in k), None)
    week_col = next((cols_lower[k] for k in cols_lower if "week" in k), None)

    if not (disease_col and temp_col and rain_col and case_col):
        raise ValueError(f"Unable to map EpiClim columns for {disease_label} from {list(df.columns)}")

    d_series = df[disease_col].astype(str).str.lower()
    mask = pd.Series(False, index=df.index)
    for kw in keywords:
        mask = mask | d_series.str.contains(kw, na=False, regex=False)
    subset = df[mask].copy()
    subset[case_col] = pd.to_numeric(subset[case_col], errors="coerce")
    subset = subset.dropna(subset=[case_col]).copy()

    if len(subset) < 30:
        raise ValueError(f"Insufficient EpiClim rows ({len(subset)}) for {disease_label}.")

    temp_vals = pd.to_numeric(subset[temp_col], errors="coerce")
    if temp_vals.median() > 150:
        temp_vals = temp_vals - 273.15

    month_vals = pd.to_numeric(subset[mon_col], errors="coerce").fillna(6) if mon_col else pd.Series(6, index=subset.index)
    week_vals = pd.to_numeric(subset[week_col], errors="coerce").fillna(month_vals * 4) if week_col else (month_vals * 4)

    X = pd.DataFrame({
        "temperature_c": temp_vals,
        "precipitation_mm": pd.to_numeric(subset[rain_col], errors="coerce"),
        "month": month_vals,
        "week_of_year": week_vals,
        "is_monsoon_season": month_vals.isin([6, 7, 8, 9, 10]).astype(int),
    })
    y = _quantile_risk_labels(subset[case_col])

    metadata = {
        "dataset_source": "EpiClim Weekly District-Wise All-India Multi-Epidemics Climate-Health Dataset (Zenodo 14580510)",
        "target_definition": f"Weekly Indian district {disease_label} cases binned at 33rd and 67th percentiles into Low, Medium, and High risk.",
        "feature_names": list(X.columns),
        "limitations": limitations,
    }
    return X, y, metadata


def prepare_chikungunya_dataset() -> Tuple[pd.DataFrame, pd.Series, Dict]:
    return _prepare_epiclim_disease(
        "Chikungunya",
        ["chikungunya"],
        "Model uses Indian district temperature, rainfall, and seasonal timing; Aedes vector density and local control drives are not observed.",
    )


def prepare_cholera_dataset() -> Tuple[pd.DataFrame, pd.Series, Dict]:
    return _prepare_epiclim_disease(
        "Cholera",
        ["cholera"],
        "Model uses district climate and monsoon indicators; drinking water chlorination, sanitation quality, and flood contamination events are not directly measured.",
    )


def prepare_acute_diarrheal_dataset() -> Tuple[pd.DataFrame, pd.Series, Dict]:
    return _prepare_epiclim_disease(
        "Acute Diarrheal Diseases",
        ["diarrh", "diarrhoea", "diarrhea", "gastro"],
        "Model estimates climate-related diarrheal suitability from temperature and rainfall; water quality and sanitation infrastructure vary locally.",
    )


def prepare_respiratory_infections_dataset() -> Tuple[pd.DataFrame, pd.Series, Dict]:
    """Load and preprocess CDC NSSP Respiratory ED visits + Open-Meteo Archive weather."""
    path = RAW_DATA_DIR / "respiratory_nssp_weather.csv"
    if not path.exists():
        raise FileNotFoundError("respiratory_nssp_weather.csv not found in datasets/raw/.")

    df = pd.read_csv(path)
    df["percent_visits"] = pd.to_numeric(df["percent_visits"], errors="coerce")
    df = df.dropna(subset=["percent_visits"]).copy()

    X = pd.DataFrame({
        "temperature_mean_c": pd.to_numeric(df["temperature_mean_c"], errors="coerce"),
        "temperature_min_c": pd.to_numeric(df["temperature_min_c"], errors="coerce"),
        "relative_humidity": pd.to_numeric(df["relative_humidity"], errors="coerce"),
        "precipitation_mm": pd.to_numeric(df["precipitation_mm"], errors="coerce"),
        "wind_speed_kmh": pd.to_numeric(df["wind_speed_kmh"], errors="coerce"),
        "temp_range_c": pd.to_numeric(df["temperature_max_c"], errors="coerce") - pd.to_numeric(df["temperature_min_c"], errors="coerce"),
        "week_of_year": pd.to_numeric(df["week"], errors="coerce"),
    })
    y = _quantile_risk_labels(df["percent_visits"])

    metadata = {
        "dataset_source": "CDC NSSP Respiratory ED Visits (data.cdc.gov/resource/vutn-jzwm.csv) + Open-Meteo Archive",
        "target_definition": "Weekly combined respiratory ED visit percentage binned into Low, Medium, and High activity.",
        "feature_names": list(X.columns),
        "limitations": (
            "Paired against US national NSSP combined respiratory surveillance (Flu/RSV/COVID-19) and centroid weather. "
            "Viral circulation waves and local indoor crowding are not directly measured."
        ),
    }
    return X, y, metadata


DISEASE_PREPARERS = {
    "Dengue": prepare_dengue_dataset,
    "Malaria": prepare_malaria_dataset,
    "Chikungunya": prepare_chikungunya_dataset,
    "Cholera": prepare_cholera_dataset,
    "Acute Diarrheal Diseases": prepare_acute_diarrheal_dataset,
    "Influenza": prepare_influenza_dataset,
    "Respiratory Infections": prepare_respiratory_infections_dataset,
    "Asthma/COPD risk": prepare_asthma_dataset,
    "Heat-related illness": prepare_heat_illness_dataset,
}


def disease_slug(disease_name: str) -> str:
    """Convert disease display name to a filesystem-safe identifier."""
    return (
        disease_name.lower()
        .replace("/", "_")
        .replace(" ", "_")
        .replace("-", "_")
    )
