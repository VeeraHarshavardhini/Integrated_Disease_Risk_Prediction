# Integrated Disease Risk Prediction and Early Warning System Using Climate, Environmental and Epidemiological Data

An academic public-health decision-support web application built with **HTML5, CSS3, JavaScript, Chart.js, Python, FastAPI, Scikit-learn, Pandas, NumPy, and SQLite**.

> **Medical Disclaimer:** AI predictions are based on environmental and epidemiological data and are not a substitute for professional medical advice.

---

## Project Folder Structure

```text
Integrated_Disease_Risk_Prediction/
├── backend/
│   ├── main.py                  # FastAPI entrypoint & static page server
│   ├── database.py              # SQLite engine, session, and preset locations
│   ├── models.py                # SQLAlchemy ORM tables (Users, Locations, Predictions, Alerts, UserPreference)
│   ├── schemas.py               # Pydantic request/response validation
│   ├── auth.py                  # bcrypt password hashing & JWT session tokens
│   ├── requirements.txt
│   ├── routes/
│   │   ├── auth_routes.py
│   │   ├── weather_routes.py
│   │   ├── prediction_routes.py
│   │   ├── alerts_routes.py
│   │   ├── history_routes.py
│   │   └── profile_routes.py
│   ├── services/
│   │   ├── weather_service.py   # Open-Meteo Weather API client
│   │   ├── air_quality_service.py # Open-Meteo Air Quality API client
│   │   ├── location_service.py  # Nominatim / OpenStreetMap geocoding
│   │   ├── prediction_service.py
│   │   └── alert_service.py
│   └── ml/
│       ├── download_datasets.py # Downloads real public climate & disease datasets
│       ├── hmis_loader.py       # Optional Data.gov.in HMIS CSV matching
│       ├── preprocessing.py     # Data cleaning & feature alignment
│       ├── train_model.py       # Compares Logistic Regression, Decision Tree, RF, Gradient Boosting
│       ├── predict.py           # Loads saved .joblib models for live inference
│       └── saved_models/
├── frontend/
│   ├── index.html               # Landing page
│   ├── login.html               # Login page
│   ├── register.html            # Registration page
│   ├── dashboard.html           # Main Dashboard (Sidebar + Header + Current Conditions + AQI + Risk + Trends + Alerts)
│   ├── prediction.html          # Disease Risk Prediction
│   ├── monitoring.html          # Climate & Environmental Monitoring
│   ├── alerts.html              # Early Warnings & Alerts
│   ├── history.html             # Prediction History
│   ├── profile.html             # Profile & Settings
│   ├── about.html               # About Project & Architecture
│   ├── css/styles.css
│   └── js/
├── datasets/
│   ├── README.md
│   └── hmis/                    # Optional folder for Data.gov.in HMIS CSVs
├── database/                    # SQLite health_warning.db created automatically
└── tests/
    └── test_api_and_ml.py
```

---

## Step-by-Step Setup & Execution in VS Code (Windows PowerShell)

### 1. Open the Project Folder in VS Code
1. Open **VS Code**.
2. Click **File → Open Folder...** and select:
   `C:\Users\venne\Downloads\Integrated_Disease_Risk_Prediction`
3. Open a PowerShell terminal in VS Code (**Terminal → New Terminal**).

### 2. Create and Activate a Python Virtual Environment
```powershell
python -m venv venv
.\venv\Scripts\Activate.ps1
```
*(If PowerShell blocks script activation, run once: `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`)*

### 3. Install Python Dependencies
```powershell
pip install --upgrade pip
pip install -r backend\requirements.txt
```

### 4. Download Public Datasets & Train Machine Learning Models
Run the dataset downloader (fetches real public datasets from DengAI, Malaria Exposure/EpiClim, CDC FluView + Open-Meteo Archive, NYC DOHMH Air Quality & Asthma, and NYC Heat Syndrome + Open-Meteo Archive):
```powershell
python -m backend.ml.download_datasets
```

*(Optional)* If you downloaded any **Data.gov.in HMIS** CSV files, place them into `datasets\hmis\`.

Now run the ML preprocessing, training, evaluation, and model comparison script:
```powershell
python -m backend.ml.train_model
```
This compares **Logistic Regression, Decision Tree, Random Forest, and Gradient Boosting** using Accuracy, Precision, Recall, F1-score, and Confusion Matrix, saves the best `.joblib` models in `backend\ml\saved_models\`, and writes verified evaluation metrics to `backend\ml\saved_models\model_metrics.json`.

### 5. Initialize SQLite Database & Run Automated Tests
Run the `pytest` suite (which initializes SQLite, tests auth, database CRUD, mocked external APIs, ML inference, and frontend routes):
```powershell
pytest -v
```

### 6. Start the Backend & Frontend Server
FastAPI serves both the REST APIs (`/api/...`) and all HTML/CSS/JS frontend pages:
```powershell
uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000
```

### 7. Access the Website & API Documentation
- **Website (Landing Page):** http://127.0.0.1:8000/
- **Dashboard (after Login/Register):** http://127.0.0.1:8000/dashboard.html
- **Interactive FastAPI Swagger Docs:** http://127.0.0.1:8000/docs

### 8. Quick API Test via PowerShell
```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/health" -Method Get
```

### 9. (Optional) Enable "Continue with Google" Login
1. Go to [Google Cloud Console](https://console.cloud.google.com/) → **APIs & Services → Credentials → Create Credentials → OAuth client ID**.
2. Choose **Web application**, and under **Authorized JavaScript origins** add:
   - `http://127.0.0.1:8000`
   - `http://localhost:8000`
3. Copy the generated **Client ID** (ends with `.apps.googleusercontent.com`) and paste it into `database/google_client_id.txt` (or set `$env:GOOGLE_CLIENT_ID="..."` before running `uvicorn`).
4. Make sure `pip install -r backend\requirements.txt` has been run (installs `google-auth`).
