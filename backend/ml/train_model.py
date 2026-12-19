"""Train, evaluate, compare, and persist scikit-learn models for each supported disease."""

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict

import joblib
import numpy as np
from sklearn.ensemble import GradientBoostingClassifier, RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)
from sklearn.model_selection import train_test_split
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import StandardScaler
from sklearn.tree import DecisionTreeClassifier
from sklearn.utils.class_weight import compute_sample_weight

from backend.ml.preprocessing import DISEASE_PREPARERS, RISK_LABELS, disease_slug

SAVED_MODELS_DIR = Path(__file__).resolve().parent / "saved_models"
SAVED_MODELS_DIR.mkdir(parents=True, exist_ok=True)
METRICS_PATH = SAVED_MODELS_DIR / "model_metrics.json"


def _candidate_pipelines() -> Dict[str, Pipeline]:
    """Define candidate classification pipelines with median imputation and feature scaling."""
    return {
        "Logistic Regression": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("clf", LogisticRegression(max_iter=1500, class_weight="balanced", random_state=42)),
        ]),
        "Decision Tree": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("clf", DecisionTreeClassifier(max_depth=6, min_samples_leaf=5, class_weight="balanced", random_state=42)),
        ]),
        "Random Forest": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("clf", RandomForestClassifier(n_estimators=200, max_depth=10, class_weight="balanced", random_state=42)),
        ]),
        "Gradient Boosting": Pipeline([
            ("imputer", SimpleImputer(strategy="median")),
            ("scaler", StandardScaler()),
            ("clf", GradientBoostingClassifier(n_estimators=150, learning_rate=0.08, max_depth=3, random_state=42)),
        ]),
    }


def train_and_evaluate_all() -> Dict[str, Any]:
    """Train and compare classifiers across all available datasets and save best models."""
    report: Dict[str, Any] = {
        "trained_at": datetime.now(timezone.utc).isoformat(),
        "models": {},
    }

    for disease_name, preparer in DISEASE_PREPARERS.items():
        print(f"\n=== Training pipeline for: {disease_name} ===")
        try:
            X, y, metadata = preparer()
        except FileNotFoundError as exc:
            print(f"  [SKIP] {exc}")
            print("  Run `python -m backend.ml.download_datasets` first to fetch raw datasets.")
            continue
        except Exception as exc:
            print(f"  [ERROR] Failed preparing {disease_name}: {exc}")
            continue

        # Drop rows where every feature is NaN or the label is missing
        non_empty_mask = (~X.isna().all(axis=1)) & y.notna()
        X = X[non_empty_mask].copy()
        y = y[non_empty_mask].copy()

        if len(X) < 30 or y.nunique() < 2:
            print(f"  [SKIP] Insufficient clean samples ({len(X)}) or classes ({y.nunique()}) for {disease_name}.")
            continue

        stratify_target = y if y.value_counts().min() >= 2 else None
        X_train, X_test, y_train, y_test = train_test_split(
            X,
            y,
            test_size=0.2,
            random_state=42,
            stratify=stratify_target,
        )

        labels_present = [lbl for lbl in RISK_LABELS if lbl in set(y)]
        comparison: Dict[str, Dict[str, Any]] = {}
        best_name = ""
        best_score = -1.0
        best_pipeline = None
        balanced_weights = compute_sample_weight(class_weight="balanced", y=y_train)

        for model_name, pipe in _candidate_pipelines().items():
            # GradientBoostingClassifier lacks class_weight=, so pass balanced sample weights explicitly
            if model_name == "Gradient Boosting":
                pipe.fit(X_train, y_train, clf__sample_weight=balanced_weights)
            else:
                pipe.fit(X_train, y_train)
            y_pred = pipe.predict(X_test)

            acc = float(accuracy_score(y_test, y_pred))
            prec = float(precision_score(y_test, y_pred, average="weighted", zero_division=0))
            rec = float(recall_score(y_test, y_pred, average="weighted", zero_division=0))
            f1_w = float(f1_score(y_test, y_pred, average="weighted", zero_division=0))
            f1_m = float(f1_score(y_test, y_pred, average="macro", zero_division=0))
            cm = confusion_matrix(y_test, y_pred, labels=labels_present).tolist()

            comparison[model_name] = {
                "accuracy": round(acc, 4),
                "precision_weighted": round(prec, 4),
                "recall_weighted": round(rec, 4),
                "f1_weighted": round(f1_w, 4),
                "f1_macro": round(f1_m, 4),
                "confusion_matrix": cm,
                "labels": labels_present,
            }
            print(
                f"  {model_name:20s} | Acc: {acc:.4f} | Prec: {prec:.4f} | "
                f"Rec: {rec:.4f} | F1(w): {f1_w:.4f} | F1(macro): {f1_m:.4f}"
            )

            # Select by macro F1 so models cannot win by ignoring minority Medium/High outbreak tiers
            if f1_m > best_score:
                best_score = f1_m
                best_name = model_name
                best_pipeline = pipe

        if best_pipeline is not None:
            slug = disease_slug(disease_name)
            model_path = SAVED_MODELS_DIR / f"{slug}.joblib"
            joblib.dump(best_pipeline, model_path)
            print(f"  -> Selected '{best_name}' (macro F1={best_score:.4f}), saved to {model_path.name}")

            report["models"][disease_name] = {
                "slug": slug,
                "model_file": model_path.name,
                "selected_algorithm": best_name,
                "total_samples": int(len(X)),
                "train_samples": int(len(X_train)),
                "test_samples": int(len(X_test)),
                "class_distribution": {str(k): int(v) for k, v in y.value_counts().to_dict().items()},
                "feature_names": metadata["feature_names"],
                "dataset_source": metadata["dataset_source"],
                "target_definition": metadata["target_definition"],
                "limitations": metadata["limitations"],
                "metrics": comparison[best_name],
                "model_comparison": comparison,
            }

    METRICS_PATH.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(f"\nSaved evaluation report to {METRICS_PATH}")
    return report


if __name__ == "__main__":
    train_and_evaluate_all()
