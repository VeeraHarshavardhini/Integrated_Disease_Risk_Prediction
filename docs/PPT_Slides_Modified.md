# Modified PPT Content (Slides 1–12)
**Project Title:** Integrated Disease Risk Prediction and Early Warning System Using Climate, Environmental and Epidemiological Data

---

## Slide 1 – Title Slide
- **Title:** Integrated Disease Risk Prediction and Early Warning System Using Climate, Environmental and Epidemiological Data
- **Domain:** AI / Machine Learning & Full-Stack Public Health Decision-Support Web Application
- **Tech Stack:** Python, FastAPI, Scikit-learn, Pandas, NumPy, SQLite, HTML5, CSS3, JavaScript, Chart.js, Open-Meteo & OpenStreetMap APIs

---

## Slide 2 – Outline
1. Abstract
2. Introduction
3. Motivation
4. Literature Survey
5. Research Gaps
6. Problem Statement
7. System Architecture *(Completed)*
8. Methodology & Implementation Overview
9. Future Scope
10. Conclusion
11. Thank You

---

## Slide 3 – Abstract
- Climate and environmental variations significantly influence vector-borne, respiratory, and heat-related health risks.
- This project integrates **live meteorological data**, **air quality indicators**, and **historical epidemiological datasets** into a unified **Machine Learning & Early Warning web platform**.
- Disease-specific Scikit-learn classification models (**Logistic Regression, Decision Tree, Random Forest, Gradient Boosting**) are trained, evaluated, and deployed through a **FastAPI** backend with **SQLite** persistence.
- The system classifies risk as **Low, Medium, or High**, explains key environmental drivers, issues early-warning advisories, and provides preventive guidance.
- *Disclaimer:* Academic public-health decision-support tool, not a clinical diagnostic system.

**Keywords:** Disease Prediction, Machine Learning, Climate Data, Air Quality, Epidemiological Data, Early Warning System, FastAPI.

---

## Slide 4 – Introduction
- Climate factors (**temperature, humidity, rainfall, wind speed**) and environmental pollutants (**PM2.5, PM10, NO₂, O₃, US AQI**) directly shape disease transmission and respiratory/heat stress.
- Traditional surveillance systems rely on delayed reporting and cannot provide timely location-specific risk warnings.
- By combining **live Open-Meteo Weather & Air Quality APIs**, **Nominatim geocoding**, and **ML models trained on public health datasets** (DengAI, Malaria Climate/EpiClim, CDC FluView, NYC Air Quality & Heat Surveillance, and optional Data.gov.in HMIS CSVs), risks can be estimated proactively.
- Supports **5 target conditions**: Dengue, Malaria, Influenza, Asthma/COPD risk, and Heat-related illness.

---

## Slide 5 – Motivation
- Climate-sensitive illnesses fluctuate rapidly with seasonal and short-term weather anomalies.
- Early risk detection enables timely preventive actions (drainage, vector control, air-quality precautions, hydration advisories).
- Historical epidemiological counts alone miss real-time weather and pollution spikes.
- Each disease responds to distinct drivers (e.g., rainfall + humidity for Dengue/Malaria vs. PM2.5/O₃ for Asthma vs. apparent temperature for Heat Illness).
- Existing ML research rarely reaches end-users as an interactive, city-searchable early-warning web application.

---

## Slide 6 – Literature Survey
| S.No | Research Paper | Authors | Year | Methodology & Strength | Key Limitation |
|---|---|---|---|---|---|
| 1 | Weather Integrated ML Models for Dengue Prediction in India | Kakarla S. G. et al. | 2023 | VAR, GBM, SVR, LSTM with weather data; compares multiple ML models | Mainly dengue-focused |
| 2 | Climate-Driven Early Warning Systems for Climate-Sensitive Infectious Diseases | Haque S. et al. | 2024 | Reviewed statistical, spatio-temporal, and ML methods; climate + disease integration | Review paper only |
| 3 | Dengue Early Warning System Using Interpretable Tree-Based ML | Rahman M. S. et al. | 2025 | RF, XGBoost, LightGBM with climate + epidemiological data; interpretable | Focused on dengue only |
| 4 | Temporal Fusion Transformer for Malaria and Dengue Prediction | Pillay M. T. et al. | 2026 | TFT with climate and disease data; covers two vector-borne diseases | Limited to malaria and dengue |
| 5 | Comparative Estimation of Acute Diarrhoea and Dengue in India | Singh A. et al. | 2025 | Compared ML, DL, statistical, and mathematical models; multi-disease forecasting | Climate factors not main focus |

---

## Slide 7 – Research Gaps
1. **Single-Disease Focus:** Most models target only Dengue or Dengue + Malaria.
2. **Lack of Live Environmental Fusion:** Historical studies rarely incorporate live real-time weather and air quality APIs.
3. **Limited City-Level Accessibility:** City/district-level on-demand prediction for arbitrary user-searched locations is rare.
4. **Research-to-Product Gap:** Academic notebooks are seldom converted into secure, usable web dashboards with alert history.
5. **Missing Explainability & Transparency:** Users need to see *which* environmental factors drove a prediction and what data limitations exist.

---

## Slide 8 – Problem Statement
Climate- and environment-sensitive diseases such as **Dengue, Malaria, Influenza, Asthma/COPD exacerbations, and Heat-related illnesses** pose growing public health risks driven by temperature shifts, rainfall, humidity, and air pollution.

**Proposed Solution:**
Build a full-stack **AI/ML Early Warning Web Application** that:
- Accepts any user-selected or OpenStreetMap-searched location.
- Fetches **live weather and air quality measurements** via Open-Meteo APIs (plus optional local **HMIS** epidemiological CSV matching).
- Runs **trained, evaluated Scikit-learn classification models** per disease.
- Outputs **Low, Medium, or High** risk classifications with **feature contribution explanations**, **preventive recommendations**, **SQLite prediction history**, and **automated early-warning alerts**.

---

## Slide 9 – System Architecture *(Completed for Blank Slide)*

### Layered Architecture Flow
```text
[1. Data & External API Layer]
  ├── Open-Meteo Weather API (Temp, Humidity, Rainfall, Wind, Pressure)
  ├── Open-Meteo Air Quality API (US/EU AQI, PM2.5, PM10, NO2, O3)
  ├── Nominatim / OpenStreetMap API (City Search & Coordinates)
  └── Public Training Datasets + Optional Data.gov.in HMIS CSVs
          │
          ▼
[2. ML Preprocessing & Training Pipeline (Offline / Batch)]
  ├── Cleaning & Median Imputation (SimpleImputer) + StandardScaler
  ├── Disease-Specific Feature Engineering (Dew Point, Temp Range, Monsoon Flag)
  └── Model Comparison: Logistic Regression, Decision Tree, Random Forest, Gradient Boosting
      -> Evaluated with Accuracy, Precision, Recall, F1-Score, Confusion Matrix -> Saved (.joblib)
          │
          ▼
[3. FastAPI Backend & Business Services]
  ├── Auth & Security (bcrypt password hashing + PyJWT Bearer tokens)
  ├── Weather / Air Quality / Location Services (httpx async clients)
  ├── Prediction Service (loads .joblib models, aligns live features, extracts feature weights)
  ├── Alert Engine (generates Low / Medium / High warnings from predictions & thresholds)
  └── SQLite Database (Users, Locations, UserPreferences, Predictions, Alerts)
          │
          ▼
[4. Interactive Frontend (HTML5, CSS3, JavaScript, Chart.js)]
  ├── Landing, Login & Registration Pages
  ├── Persistent Left Sidebar + Common Header (Location Selector, Search, Notifications, Profile)
  └── Dashboard, Prediction, Monitoring, Alerts, History, Profile & About Pages
```

### Key Architectural Highlights (Speaker Notes for Viva)
- **Modular 3-Tier Design:** Presentation Layer (`frontend/`) → REST API & ML Inference Layer (`backend/routes/`, `services/`, `ml/`) → Persistence Layer (`SQLite`).
- **Safety & Integrity:** Never fabricates predictions—if a `.joblib` model isn't trained yet or live inputs are missing, the backend returns a clear limitation message.

---

## Slide 10 – Future Scope
- **Expand Disease Coverage:** Add water-borne diseases (e.g., Cholera / Acute Diarrhoea) once standardized paired datasets are integrated.
- **Automated Official Surveillance Feeds:** Direct API integration with Data.gov.in / IDSP district surveillance portals.
- **Spatial Risk Heatmaps:** Interactive district/ward-level choropleth maps using Leaflet / GeoJSON.
- **Time-Series Deep Learning:** Multi-week lagged forecasting using Temporal Fusion Transformers (TFT) or LSTM.
- **Real-Time Outbreak Push Notifications:** Email, SMS, or mobile push alerts for public health workers.
- **Enhanced Explainable AI (XAI):** Per-prediction SHAP waterfall explanations for clinicians and health planners.

---

## Slide 11 – Conclusion
- Successfully designed and implemented an end-to-end **Integrated Disease Risk Prediction and Early Warning System** combining live climate/air-quality APIs, public epidemiological datasets, Scikit-learn models, FastAPI, SQLite, and a responsive Chart.js dashboard.
- Bridges key literature gaps by uniting **5 climate/environment-sensitive conditions** into one multi-page, user-friendly platform with transparent model evaluation, explainable factors, early warnings, and prediction history.
- Demonstrates how AI/ML decision-support tools can improve public health preparedness and preventive awareness.

---

## Slide 12 – Thank You
- **Thank You!**
- Questions & Live System Demonstration
