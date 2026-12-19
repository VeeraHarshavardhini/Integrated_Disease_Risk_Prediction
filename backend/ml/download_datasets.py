"""Download real public climate and epidemiological datasets into datasets/raw/."""

import json
import sys
from pathlib import Path
from typing import Dict, List, Optional
import pandas as pd
import requests

BASE_DIR = Path(__file__).resolve().parent.parent.parent
RAW_DATA_DIR = BASE_DIR / "datasets" / "raw"
RAW_DATA_DIR.mkdir(parents=True, exist_ok=True)

HEADERS = {
    "User-Agent": "IntegratedDiseaseRiskPredictionEarlyWarning/1.0 (BTech-Academic-Project)"
}


def _download_file(url: str, dest: Path, timeout: int = 45) -> bool:
    """Download a remote file to disk with error handling."""
    print(f"Downloading {url} -> {dest.name} ...")
    try:
        resp = requests.get(url, headers=HEADERS, timeout=timeout)
        resp.raise_for_status()
        dest.write_bytes(resp.content)
        print(f"  Saved {dest.name} ({dest.stat().st_size:,} bytes)")
        return True
    except requests.RequestException as exc:
        print(f"  [WARN] Failed to download {url}: {exc}")
        return False


def download_dengue_dataset() -> bool:
    """Download DengAI (NOAA/CDC) weekly dengue cases and meteorological features."""
    base = "https://raw.githubusercontent.com/burnpiro/dengai-predicting-disease-spread/master"
    ok1 = _download_file(f"{base}/dengue_features_train.csv", RAW_DATA_DIR / "dengue_features_train.csv")
    ok2 = _download_file(f"{base}/dengue_labels_train.csv", RAW_DATA_DIR / "dengue_labels_train.csv")
    return ok1 and ok2


def download_epiclim_dataset() -> bool:
    """Download EpiClim (All-India Weekly District Multi-Epidemics Dataset) from Zenodo 14580510."""
    dest = RAW_DATA_DIR / "epiclim_india.csv"
    if dest.exists() and dest.stat().st_size > 1000:
        print(f"  Using existing {dest.name} ({dest.stat().st_size:,} bytes)")
        return True

    print("Downloading EpiClim dataset via Zenodo record 14580510...")
    try:
        meta = requests.get("https://zenodo.org/api/records/14580510", headers=HEADERS, timeout=30)
        meta.raise_for_status()
        files = meta.json().get("files", [])
        for file_info in files:
            key = str(file_info.get("key", ""))
            if key.lower().endswith(".csv"):
                download_url = file_info.get("links", {}).get("self")
                if download_url and _download_file(download_url, dest, timeout=120):
                    return True
    except requests.RequestException as exc:
        print(f"  [WARN] Zenodo EpiClim download failed: {exc}")
    return False


def download_malaria_dataset() -> bool:
    """Download EpiClim (India) and optional Malaria climate exposure dataset."""
    epiclim_ok = download_epiclim_dataset()
    urls = [
        "https://raw.githubusercontent.com/juandavidgutier/malaria_exposure_response/main/dataset.csv",
        "https://raw.githubusercontent.com/juandavidgutier/malaria_exposure_response/master/dataset.csv",
    ]
    dest = RAW_DATA_DIR / "malaria_climate.csv"
    colombia_ok = False
    for url in urls:
        if _download_file(url, dest):
            colombia_ok = True
            break
    return epiclim_ok or colombia_ok


def download_influenza_dataset() -> bool:
    """Fetch CDC FluView ILINet weekly data from CMU Delphi and pair with Open-Meteo Archive weather."""
    print("Fetching CDC FluView ILINet data (CMU Delphi Epidata API)...")
    flu_url = "https://api.delphi.cmu.edu/epidata/fluview/"
    try:
        resp = requests.get(
            flu_url,
            params={"regions": "nat", "epiweeks": "201401-202452"},
            headers=HEADERS,
            timeout=45,
        )
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("result") != 1 or not payload.get("epidata"):
            print(f"  [WARN] Unexpected FluView response: {payload.get('message')}")
            return False
        flu_df = pd.DataFrame(payload["epidata"])
    except (requests.RequestException, ValueError) as exc:
        print(f"  [WARN] FluView fetch failed: {exc}")
        return False

    # Convert epiweek (YYYYWW) -> Monday date for weather alignment
    flu_df["epiweek_str"] = flu_df["epiweek"].astype(str)
    flu_df["year"] = flu_df["epiweek_str"].str[:4].astype(int)
    flu_df["week"] = flu_df["epiweek_str"].str[4:].astype(int)
    flu_df["week_start"] = pd.to_datetime(
        flu_df["year"].astype(str) + "-W" + flu_df["week"].astype(str).str.zfill(2) + "-1",
        format="%G-W%V-%u",
        errors="coerce",
    )
    flu_df = flu_df.dropna(subset=["week_start"]).sort_values("week_start")

    start_date = flu_df["week_start"].min().strftime("%Y-%m-%d")
    max_allowed = pd.Timestamp.now(tz="UTC").tz_convert(None) - pd.Timedelta(days=7)
    end_date = min(flu_df["week_start"].max(), max_allowed).strftime("%Y-%m-%d")

    print(f"Fetching Open-Meteo Historical Weather ({start_date} to {end_date}) for US centroid...")
    weather_url = "https://archive-api.open-meteo.com/v1/archive"
    try:
        w_resp = requests.get(
            weather_url,
            params={
                "latitude": 39.0997,
                "longitude": -94.5786,
                "start_date": start_date,
                "end_date": end_date,
                "daily": "temperature_2m_mean,temperature_2m_min,temperature_2m_max,precipitation_sum,wind_speed_10m_max,relative_humidity_2m_mean",
                "timezone": "UTC",
            },
            headers=HEADERS,
            timeout=60,
        )
        w_resp.raise_for_status()
        daily = w_resp.json().get("daily", {})
        weather_df = pd.DataFrame(daily)
        weather_df["time"] = pd.to_datetime(weather_df["time"])
    except (requests.RequestException, ValueError) as exc:
        print(f"  [WARN] Open-Meteo archive fetch failed: {exc}")
        return False

    # Aggregate daily weather into ISO weekly averages to align with FluView epiweeks
    iso = weather_df["time"].dt.isocalendar()
    weather_df["year"] = iso["year"].astype(int)
    weather_df["week"] = iso["week"].astype(int)
    weekly_weather = (
        weather_df.groupby(["year", "week"], as_index=False)
        .agg(
            temperature_mean_c=("temperature_2m_mean", "mean"),
            temperature_min_c=("temperature_2m_min", "min"),
            temperature_max_c=("temperature_2m_max", "max"),
            relative_humidity=("relative_humidity_2m_mean", "mean"),
            precipitation_mm=("precipitation_sum", "sum"),
            wind_speed_kmh=("wind_speed_10m_max", "mean"),
        )
    )

    merged = pd.merge(flu_df, weekly_weather, on=["year", "week"], how="inner")
    dest = RAW_DATA_DIR / "influenza_fluview_weather.csv"
    merged.to_csv(dest, index=False)
    print(f"  Saved {dest.name} ({len(merged)} weekly records)")
    return len(merged) > 0


def download_asthma_air_quality_dataset() -> bool:
    """Download NYC Open Data Air Quality & Health Impacts CSV (Socrata endpoint)."""
    url = "https://data.cityofnewyork.us/resource/c3uy-2p5r.csv?$limit=50000"
    dest = RAW_DATA_DIR / "nyc_air_quality_asthma.csv"
    return _download_file(url, dest, timeout=90)


def download_heat_illness_dataset() -> bool:
    """Download NYC Health Heat Syndrome ED surveillance data and enrich with Open-Meteo Archive weather."""
    base = "https://raw.githubusercontent.com/nychealth/heat-syndrome-data/master"
    live_path = RAW_DATA_DIR / "edheat2021_live.csv"
    supp_path = RAW_DATA_DIR / "edheat1720_supp.csv"
    ok_live = _download_file(f"{base}/edheat2021_live.csv", live_path)
    ok_supp = _download_file(f"{base}/edheat1720_supp.csv", supp_path)
    if not (ok_live or ok_supp):
        return False

    frames: List[pd.DataFrame] = []
    for path in (supp_path, live_path):
        if path.exists():
            part = pd.read_csv(path)
            part.columns = [c.strip().upper() for c in part.columns]
            if "END_DATE" not in part.columns:
                print(f"  [WARN] Unexpected columns in {path.name}: {list(part.columns)}")
                continue
            # Parse dates per file because supp CSV uses M/D/YYYY while live CSV uses YYYY-MM-DD
            part["END_DATE"] = pd.to_datetime(part["END_DATE"], format="mixed", errors="coerce")
            frames.append(part)
    if not frames:
        print("  [WARN] No valid NYC heat dataset files could be loaded.")
        return False
    heat_df = pd.concat(frames, ignore_index=True)
    heat_df = heat_df.dropna(subset=["END_DATE"]).drop_duplicates(subset=["END_DATE"], keep="last").sort_values("END_DATE")

    start_date = heat_df["END_DATE"].min().strftime("%Y-%m-%d")
    end_date = heat_df["END_DATE"].max().strftime("%Y-%m-%d")
    print(f"Fetching Open-Meteo Historical Weather ({start_date} to {end_date}) for NYC...")

    try:
        w_resp = requests.get(
            "https://archive-api.open-meteo.com/v1/archive",
            params={
                "latitude": 40.7128,
                "longitude": -74.0060,
                "start_date": start_date,
                "end_date": end_date,
                "daily": "temperature_2m_max,temperature_2m_mean,apparent_temperature_max,relative_humidity_2m_mean,wind_speed_10m_max,precipitation_sum",
                "timezone": "America/New_York",
            },
            headers=HEADERS,
            timeout=60,
        )
        w_resp.raise_for_status()
        weather_df = pd.DataFrame(w_resp.json().get("daily", {}))
        weather_df["END_DATE"] = pd.to_datetime(weather_df["time"])
    except (requests.RequestException, ValueError) as exc:
        print(f"  [WARN] Open-Meteo archive weather enrichment failed: {exc}")
        heat_df.to_csv(RAW_DATA_DIR / "heat_illness_weather.csv", index=False)
        return True

    merged = pd.merge(heat_df, weather_df, on="END_DATE", how="left")
    dest = RAW_DATA_DIR / "heat_illness_weather.csv"
    merged.to_csv(dest, index=False)
    print(f"  Saved {dest.name} ({len(merged)} daily records)")
    return True


def _build_nssp_pathogen_weather(
    raw_nssp: pd.DataFrame,
    weekly_weather: pd.DataFrame,
    pathogen_keyword: str,
    dest_filename: str,
) -> bool:
    """Filter CDC NSSP rows for one pathogen, merge with weekly weather, and save CSV."""
    df = raw_nssp.copy()
    if "geography" in df.columns:
        us_rows = df[df["geography"].astype(str).str.lower().str.contains("united states", na=False)]
        if not us_rows.empty:
            df = us_rows.copy()

    if "pathogen" in df.columns:
        matched = df[df["pathogen"].astype(str).str.lower().str.contains(pathogen_keyword, na=False, regex=False)]
        if not matched.empty:
            df = matched.copy()
        elif pathogen_keyword != "combined":
            return False

    df["week_end"] = pd.to_datetime(df["week_end"], errors="coerce")
    df["percent_visits"] = pd.to_numeric(df["percent_visits"], errors="coerce")
    df = df.dropna(subset=["week_end", "percent_visits"]).copy()

    weekly_nssp = (
        df.groupby("week_end", as_index=False)["percent_visits"]
        .mean()
        .sort_values("week_end")
    )
    if weekly_nssp.empty:
        return False

    iso = weekly_nssp["week_end"].dt.isocalendar()
    weekly_nssp["year"] = iso["year"].astype(int)
    weekly_nssp["week"] = iso["week"].astype(int)

    merged = pd.merge(weekly_nssp, weekly_weather, on=["year", "week"], how="inner")
    dest = RAW_DATA_DIR / dest_filename
    merged.to_csv(dest, index=False)
    print(f"  Saved {dest.name} ({len(merged)} weekly records)")
    return len(merged) > 0


def download_respiratory_infections_dataset() -> Dict[str, bool]:
    """Fetch CDC NSSP Respiratory ED visits (vutn-jzwm.csv) and pair Combined, COVID-19, and RSV with Open-Meteo Archive weather."""
    print("Fetching CDC NSSP Respiratory ED Visits dataset...")
    url = "https://data.cdc.gov/resource/vutn-jzwm.csv?$limit=50000"
    try:
        resp = requests.get(url, headers=HEADERS, timeout=60)
        resp.raise_for_status()
        raw_path = RAW_DATA_DIR / "cdc_nssp_raw.csv"
        raw_path.write_bytes(resp.content)
        nssp_df = pd.read_csv(raw_path)
    except (requests.RequestException, ValueError) as exc:
        print(f"  [WARN] CDC NSSP fetch failed: {exc}")
        return {"Respiratory Infections": False, "COVID-19": False, "RSV": False}

    if nssp_df.empty or "week_end" not in nssp_df.columns or "percent_visits" not in nssp_df.columns:
        print("  [WARN] Unexpected columns in CDC NSSP CSV.")
        return {"Respiratory Infections": False, "COVID-19": False, "RSV": False}

    week_dates = pd.to_datetime(nssp_df["week_end"], errors="coerce").dropna()
    if week_dates.empty:
        return {"Respiratory Infections": False, "COVID-19": False, "RSV": False}

    start_date = (week_dates.min() - pd.Timedelta(days=6)).strftime("%Y-%m-%d")
    max_allowed = pd.Timestamp.now(tz="UTC").tz_convert(None) - pd.Timedelta(days=7)
    end_date = min(week_dates.max(), max_allowed).strftime("%Y-%m-%d")

    print(f"Fetching Open-Meteo Historical Weather ({start_date} to {end_date}) for NSSP alignment...")
    try:
        w_resp = requests.get(
            "https://archive-api.open-meteo.com/v1/archive",
            params={
                "latitude": 39.0997,
                "longitude": -94.5786,
                "start_date": start_date,
                "end_date": end_date,
                "daily": "temperature_2m_mean,temperature_2m_min,temperature_2m_max,precipitation_sum,wind_speed_10m_max,relative_humidity_2m_mean",
                "timezone": "UTC",
            },
            headers=HEADERS,
            timeout=60,
        )
        w_resp.raise_for_status()
        weather_df = pd.DataFrame(w_resp.json().get("daily", {}))
        weather_df["time"] = pd.to_datetime(weather_df["time"])
    except (requests.RequestException, ValueError) as exc:
        print(f"  [WARN] Open-Meteo archive fetch for NSSP failed: {exc}")
        return {"Respiratory Infections": False, "COVID-19": False, "RSV": False}

    w_iso = weather_df["time"].dt.isocalendar()
    weather_df["year"] = w_iso["year"].astype(int)
    weather_df["week"] = w_iso["week"].astype(int)
    weekly_weather = (
        weather_df.groupby(["year", "week"], as_index=False)
        .agg(
            temperature_mean_c=("temperature_2m_mean", "mean"),
            temperature_min_c=("temperature_2m_min", "min"),
            temperature_max_c=("temperature_2m_max", "max"),
            relative_humidity=("relative_humidity_2m_mean", "mean"),
            precipitation_mm=("precipitation_sum", "sum"),
            wind_speed_kmh=("wind_speed_10m_max", "mean"),
        )
    )

    return {
        "Respiratory Infections": _build_nssp_pathogen_weather(
            nssp_df, weekly_weather, "combined", "respiratory_nssp_weather.csv"
        ),
        "COVID-19": _build_nssp_pathogen_weather(
            nssp_df, weekly_weather, "covid-19", "covid19_nssp_weather.csv"
        ),
        "RSV": _build_nssp_pathogen_weather(
            nssp_df, weekly_weather, "rsv", "rsv_nssp_weather.csv"
        ),
    }


def download_all() -> Dict[str, bool]:
    """Run all dataset downloaders and write a manifest summary."""
    epiclim_ok = download_epiclim_dataset()
    nssp_results = download_respiratory_infections_dataset()
    # Also rebuild heat_illness_weather.csv cleanly if local raw files exist
    # (handled inside download_heat_illness_dataset)
    results = {
        "Dengue": download_dengue_dataset(),
        "Malaria": download_malaria_dataset(),
        "Chikungunya": epiclim_ok,
        "Cholera": epiclim_ok,
        "Acute Diarrheal Diseases": epiclim_ok,
        "Influenza": download_influenza_dataset(),
        "Respiratory Infections": nssp_results["Respiratory Infections"],
        "COVID-19": nssp_results["COVID-19"],
        "RSV": nssp_results["RSV"],
        "Asthma/COPD risk": download_asthma_air_quality_dataset(),
        "Heat-related illness": download_heat_illness_dataset(),
    }
    manifest_path = RAW_DATA_DIR / "download_manifest.json"
    manifest_path.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print("\nDataset download summary:")
    for disease, ok in results.items():
        status = "OK" if ok else "FAILED"
        print(f"  - {disease}: {status}")
    return results


if __name__ == "__main__":
    summary = download_all()
    if not any(summary.values()):
        sys.exit(1)
