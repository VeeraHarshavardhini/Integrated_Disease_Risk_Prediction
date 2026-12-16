# Datasets Directory

Place any downloaded **Data.gov.in HMIS** CSV files inside `datasets/hmis/` to include district-level epidemiological indicators alongside climate data.

## Automated Public Datasets Used by the ML Pipeline

Running `python backend/ml/download_datasets.py` downloads the following public datasets into `datasets/raw/`:

1. **Dengue — DengAI (NOAA / CDC / DrivenData)**
   - Source: `https://raw.githubusercontent.com/burnpiro/dengai-predicting-disease-spread/master/dengue_features_train.csv` and `dengue_labels_train.csv`
   - Coverage: San Juan (Puerto Rico) & Iquitos (Peru) weekly dengue cases with NOAA/CDC meteorological & vegetation features.

2. **Malaria, Chikungunya, Cholera & Acute Diarrheal Diseases — EpiClim (All-India District-Wise Dataset)**
   - Source: Zenodo record `14580510` (`DOI: 10.5281/zenodo.14580510`) and optional `juandavidgutier/malaria_exposure_response`
   - Coverage: Weekly Indian district epidemic counts paired with temperature, precipitation, and seasonality.

3. **Influenza — CDC FluView (CMU Delphi Epidata API) + Open-Meteo Archive**
   - Source: `https://api.delphi.cmu.edu/epidata/fluview/` paired with `https://archive-api.open-meteo.com/v1/archive`
   - Coverage: Weekly Influenza-Like Illness (`wili`, `ili`) percentages paired with historical temperature, humidity, precipitation, and wind speed.

4. **Respiratory Infections — CDC NSSP ED Visits + Open-Meteo Archive**
   - Source: `https://data.cdc.gov/resource/vutn-jzwm.csv` paired with `https://archive-api.open-meteo.com/v1/archive`
   - Coverage: Weekly emergency department visits for combined respiratory infections (Flu/RSV/COVID-19) paired with historical weather.

5. **Asthma / COPD Risk — NYC DOHMH Air Quality & Health Impacts + Open-Meteo**
   - Source: `https://data.cityofnewyork.us/resource/c3uy-2p5r.csv`
   - Coverage: Neighborhood air pollutants (`PM2.5`, `NO2`, `O3`) and asthma emergency department / hospitalization indicators.

5. **Heat-Related Illness — NYC DOHMH Heat Syndrome ED Surveillance + Open-Meteo Archive**
   - Source: `https://raw.githubusercontent.com/nychealth/heat-syndrome-data/master/edheat2021_live.csv` & `edheat1720_supp.csv` paired with `https://archive-api.open-meteo.com/v1/archive`
   - Coverage: Daily emergency department heat-syndrome visits paired with daily max temperature, apparent temperature, humidity, wind, and precipitation.

6. **HMIS India Datasets (Data.gov.in)**
   - Links referenced in project specification (state/district/sub-district monthly HMIS reports).
   - Because Data.gov.in portals require browser confirmation / API registration for bulk downloads, place downloaded CSV files into `datasets/hmis/` and run `python backend/ml/hmis_loader.py` to normalize and inspect them.
