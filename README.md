# AquaSight — Satellite-Based Water Quality Monitoring & Forecasting

An end-to-end AI system for water quality monitoring and forecasting across 9 river/coastal
stations in the Gulf of Thailand, using Sentinel-2 satellite-derived indicators (Chlorophyll-a,
Secchi Depth, Turbidity, Trophic State Index) combined with time-series machine learning.

🏆 **Gold Medal & Popular Vote Award — I-New Gen Award 2026**, recognized for combining
real satellite remote sensing with a full-stack forecasting pipeline for environmental
monitoring in underserved river systems.

## Use Case
- Environmental monitoring for early detection of water quality degradation
- Supports decision-making for agencies or communities
- On-demand water quality lookup, history, and AI Q&A via a LINE chatbot

## System Architecture
Raw Data → Preprocessing → Feature Engineering → ML Models → API → LINE Bot / Web Dashboard

---

## Repository Structure

| Folder | Contents |
|---|---|
| `model/` | ML experiments — ARIMA, SVM, LSTM training notebooks and evaluation results |
| `api/` | Data pipeline (raw → cleaned → prepared) + FastAPI backend serving forecasts |
| `chatbot/` | LINE bot (n8n workflow) + the Google Earth Engine computation service it calls (`main.py` — named for its folder, but it's the GEE satellite-data API, not bot logic) |
| `web/` | Next.js dashboard for visualization |

## Key Features
- Multi-station water-quality time series pipeline (raw → cleaned → prepared)
- Statistical analysis & visualization outputs (figures, stats json)
- Forecasting pipeline with REST API for prediction serving
- A menu-driven LINE bot (see below) for querying water quality on demand
- Interactive web dashboard for monitoring and insights

---

## 💬 LINE Bot

Built as an n8n workflow (`chatbot/workflow.json`), menu-driven via LINE Quick Reply buttons:

- **Water quality lookup** — pick a station and year, get a report checked against **8
  use-case standards** (drinking water, agriculture, fish/shrimp farming, industry,
  recreation, ecosystem conservation, wastewater reuse) with pass/fail (🟢/🔴) per parameter
- **Monthly / yearly history** across 2020–2026, and satellite map images per station/year
  (proxied from the Earth Engine service)
- **Forecast lookup** — pulls from the trained-model forecast API
- **Free-form AI chat** (`AI <question>`) — routed to Gemini 2.5 Flash for open-ended questions
- **Standards & about menus** — static reference info and project attribution

---

---

## Model Development — Real, Evaluated Results

The core of this project: three model families, trained and rigorously evaluated **per
station** (9 stations, not just one blended average) on historical satellite-derived time
series. ARIMA and SVM are the production picks; LSTM was built and benchmarked alongside them
as a research comparison — the kind of side-by-side evaluation most capstone/competition
projects skip. Full results: [`model/results_arima/`](model/results_arima/arima_evaluation_summary.csv),
[`model/results_svm/`](model/results_svm/svm_chlorophyll_evaluation.csv),
[`model/results_lstm/`](model/results_lstm/lstm_tsi_evaluation.csv).

| Target | Model | Avg. RMSE (9 stations) | Avg. MAE | Status |
|---|---|---|---|---|
| Secchi Depth | ARIMA (per-station order) | 0.124 | 0.107 | Production |
| Chlorophyll-a | SVM (RBF kernel) | 2.919 | 2.284 | Production |
| Trophic State Index (TSI) | ARIMA | 1.855 | 1.569 | Production |
| Trophic State Index (TSI) | LSTM (full feature set) | 0.136 | 0.112 | Research / comparison |

---

## Scope Note: Demo Dashboard vs. Trained Models

Within the competition timeline, the team made a deliberate call on where to spend limited
engineering time: **invest it in getting the forecasting science right** — training and
validating ARIMA, SVM, and LSTM per station with proper evaluation metrics — rather than
racing to wire that pipeline into the live API before demo day.

As a result, the web dashboard shown at I-New Gen Award ran on
[`api/Notebook/04_mock_prediction.ipynb`](api/Notebook/04_mock_prediction.ipynb), a
statistics-driven simulator (random walk seeded from each station's real historical mean/trend,
with physical-range clamping) that stood in for the live model endpoint, while the trained
models themselves were validated separately and are documented with full metrics above.

**Update**: the integration is done. [`api/Notebook/05_real_forecast.py`](api/Notebook/05_real_forecast.py)
now fits the per-station ARIMA (secchi, TSI) and SVM (chlorophyll-a) models and writes their
real forecasts to `api/outputs/forecasts/*.csv` — the same file the API and dashboard already
read, so no other code changed. Turbidity, salinity, DO, and pH still use the statistical
simulator, since no dedicated model was trained for those four.

---

## Tech Stack

**Data/ML**: Python, pandas, numpy, scikit-learn (SVM), statsmodels (ARIMA), TensorFlow/Keras (LSTM) ·
**Backend**: FastAPI · **Automation**: n8n, LINE Messaging API ·
**Web**: Next.js (TypeScript) · **Data source**: Google Earth Engine (Sentinel-2)

## API

```bash
cd api/backend
pip install -r requirements.txt
uvicorn app.main:app --reload
```

- `GET /forecast?station=CP01&resolution=monthly&horizon=12` — forecast series for a station
- `GET /forecast/timeseries?station=CP01&parameter=tsi&horizon=12` — forecast + historical series (used by the web dashboard)

9 monitoring stations across the Chumphon, Lang Suan, Pak Phanang, Thale Noi, and Tapee/Phum
Duang river systems.
