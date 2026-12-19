"""Loader for local Indian Data.gov.in HMIS CSV datasets placed in datasets/hmis/."""

from pathlib import Path
from typing import Any, Dict, List, Optional
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent.parent
HMIS_DIR = BASE_DIR / "datasets" / "hmis"

DISEASE_KEYWORDS: Dict[str, List[str]] = {
    "Dengue": ["dengue"],
    "Malaria": ["malaria", "pf", "pv", "blood smear"],
    "Chikungunya": ["chikungunya"],
    "Cholera": ["cholera"],
    "Acute Diarrheal Diseases": ["diarrh", "diarrhoea", "diarrhea", "gastro"],
    "Influenza": ["influenza", "ili"],
    "Respiratory Infections": ["ari", "acute respiratory", "respiratory infection", "pneumonia"],
    "COVID-19": ["covid", "sars-cov-2", "coronavirus"],
    "RSV": ["rsv", "respiratory syncytial"],
    "HMPV": ["hmpv", "metapneumovirus", "respiratory"],
    "Nipah": ["nipah", "encephalitis", "aes"],
    "Mpox": ["mpox", "monkeypox", "pox"],
    "Asthma/COPD risk": ["asthma", "copd", "respiratory"],
    "Heat-related illness": ["heat", "sunstroke", "heatstroke"],
}


def inspect_hmis_files() -> Dict[str, Any]:
    """Scan datasets/hmis/ for Data.gov.in HMIS CSV files."""
    if not HMIS_DIR.exists():
        return {"available": False, "file_count": 0, "files": []}

    csv_files = sorted(HMIS_DIR.glob("*.csv"))
    return {
        "available": len(csv_files) > 0,
        "file_count": len(csv_files),
        "files": [f.name for f in csv_files],
    }


def lookup_epidemiological_context(
    location_name: str,
    state_name: Optional[str],
    disease_name: str,
) -> Dict[str, Any]:
    """
    Search local HMIS CSV files for matching district/state epidemiological context.
    Returns epidemiological_available=False if no matching HMIS CSV record exists.
    """
    if not HMIS_DIR.exists():
        return {
            "epidemiological_available": False,
            "source": None,
            "summary": "No local HMIS CSV files found in datasets/hmis/. Prediction uses climate and environmental inputs only.",
            "baseline_cases": None,
        }

    csv_files = sorted(HMIS_DIR.glob("*.csv"))
    if not csv_files:
        return {
            "epidemiological_available": False,
            "source": None,
            "summary": "datasets/hmis/ is empty. Download Data.gov.in HMIS CSV files into datasets/hmis/ to enable local epidemiological matching.",
            "baseline_cases": None,
        }

    keywords = DISEASE_KEYWORDS.get(disease_name, [disease_name.lower()])
    search_terms = [t.lower() for t in [location_name, state_name] if t]

    for csv_path in csv_files:
        try:
            df = pd.read_csv(csv_path, low_memory=False)
        except Exception:
            continue

        if df.empty:
            continue

        text_cols = df.select_dtypes(include=["object", "string"]).columns.tolist()
        if not text_cols:
            continue

        # Match rows mentioning location or state
        location_mask = pd.Series(False, index=df.index)
        for col in text_cols:
            col_lower = df[col].astype(str).str.lower()
            for term in search_terms:
                location_mask = location_mask | col_lower.str.contains(term, na=False, regex=False)

        subset = df[location_mask]
        if subset.empty:
            continue

        # Match rows mentioning the disease indicator
        indicator_mask = pd.Series(False, index=subset.index)
        for col in text_cols:
            col_lower = subset[col].astype(str).str.lower()
            for kw in keywords:
                indicator_mask = indicator_mask | col_lower.str.contains(kw, na=False, regex=False)

        matched = subset[indicator_mask] if indicator_mask.any() else pd.DataFrame()
        if matched.empty:
            continue

        numeric_cols = matched.select_dtypes(include="number").columns.tolist()
        numeric_cols = [c for c in numeric_cols if "year" not in c.lower() and "code" not in c.lower()]
        baseline_val = None
        if numeric_cols:
            val = matched[numeric_cols[-1]].dropna().mean()
            if pd.notna(val):
                baseline_val = round(float(val), 2)

        return {
            "epidemiological_available": True,
            "source": f"HMIS CSV ({csv_path.name})",
            "summary": f"Matched {len(matched)} HMIS record(s) for {state_name or location_name} in {csv_path.name}.",
            "baseline_cases": baseline_val,
        }

    return {
        "epidemiological_available": False,
        "source": None,
        "summary": f"No matching HMIS records found for {location_name} and {disease_name}. Prediction uses environmental features only.",
        "baseline_cases": None,
    }
