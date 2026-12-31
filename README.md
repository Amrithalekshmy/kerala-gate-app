# GateCheck

*Formerly Kerala Gate Watch. Now covering Kerala; built to grow across India.*

Estimated status of railway level crossings across Kerala, based on real train timetables adjusted with live train delays. Know before you go: is the gate likely open, closing soon, or closed?

> **How accurate is it?** Nothing measures the gates directly. Status is worked out from when trains are due to pass:
> - **Timetables are real:** official scheduled times for 315 trains (rappid.in), with running days from erail.in, fetched 20 Dec 2026. All 315 pass at least one matched gate.
> - **Crossing times are estimated:** the timetable only lists stops, so the time a train passes a gate between two stops is interpolated.
> - **Live delays** are added on top every 60 seconds.
> - **Coverage:** 1,130 of the 1,222 gates are matched to trains by following the real track shape from OpenStreetMap. The other 92 show as UNKNOWN (grey): they are on goods lines, sidings or a second track alignment (around Walayar and Kochi) that no timetabled train is routed along, or are tagged off the track in OpenStreetMap.

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-2.x-000000?logo=flask)
![scikit-learn](https://img.shields.io/badge/scikit--learn-ML-F7931E?logo=scikit-learn&logoColor=white)
![Leaflet](https://img.shields.io/badge/Leaflet.js-Map-199900?logo=leaflet&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-Database-003B57?logo=sqlite&logoColor=white)

---

## The Problem

Kerala has one of India's densest railway networks. Level crossings (where roads cross railway tracks) cause unpredictable traffic delays. There's no easy way to know if a gate on your route is closed — or about to close.

## The Solution

GateCheck combines **train schedules**, **geographic matching**, and **ML-based delay prediction** to estimate the status of railway gates in Kerala.

### Features

- **Map** — All 1,222 gates on an interactive map, color-coded by status (green/orange/red, grey for unknown)
- **"Near Me"** — Find gates closest to your current location
- **Gate Detail** — See exactly which trains are approaching and when they'll cross
- **Search & Filter** — Find gates by name, district, or status
- **ML Predictions** — Predicted train delays and gate closure durations
- **Auto-refresh** — Status updates every 60 seconds

### Status Logic

| Status | Meaning | Threshold |
|--------|---------|-----------|
| **OPEN** | No approaching train | > 15 min to next train |
| **WARNING** | Train approaching | 5–15 min to next train |
| **CLOSED** | Train at gate | 0–5 min to next train |
| **UNKNOWN** | No trains matched to this gate | — |

---

## Quick Start

```bash
# 1. Clone and setup
git clone https://github.com/Amrithalekshmy/kerala-gate-app.git
cd kerala-gate-app
python -m venv venv
source venv/bin/activate        # Windows: venv\Scripts\activate
pip install -r backend/requirements.txt

# 2. Data (already included; to refresh the timetables)
python -m scripts.fetch_real_trains        # real timetables (~6 min)
python -m scripts.match_gates_to_trains

# 3. Run (on first run, the ML models are trained automatically,
#    using the real delay dataset downloaded from the `data` branch)
python -m backend.app
# Open http://127.0.0.1:5000
```

---

## Architecture

```
                    ┌─────────────┐
                    │   Browser   │
                    │  Leaflet.js │
                    └──────┬──────┘
                           │ HTTP
                    ┌──────┴──────┐
                    │  Flask API  │
                    │   app.py    │
                    └──┬───┬───┬──┘
                       │   │   │
            ┌──────────┘   │   └──────────┐
            ▼              ▼              ▼
    ┌───────────┐  ┌─────────────┐  ┌───────────┐
    │   SQLite  │  │ Gate Status │  │ ML Models │
    │ database  │  │  Algorithm  │  │ (sklearn) │
    │ .py       │  │  .py        │  │ .py       │
    └───────────┘  └─────────────┘  └───────────┘
         ▲              ▲
         │              │
    CSV Data      Background
    on startup    Scheduler (60s)
```

### Data Pipeline

```
kerala_gates.csv ─────────────────────────────────────┐
kerala_stations.csv ──┐                               │
                      ▼                               ▼
            fetch_real_trains.py               SQLite Database
                      │                               ▲
                      ▼                               │
            train_schedules.csv                       │
                      │                               │
                      ▼                               │
           match_gates_to_trains.py                   │
                      │                               │
                      ▼                               │
           gate_train_mapping.csv ────────────────────┘
```

---

## Open Dataset: Kerala Train Delays

A by-product of this project is a growing, public dataset of **real station-by-station train delays** in Kerala, collected every hour since 20 Dec 2026.

- **Download:** [delay_observations.csv](https://raw.githubusercontent.com/Amrithalekshmy/kerala-gate-app/data/delay_observations.csv)
- **Columns and limitations:** see the [`data` branch README](https://github.com/Amrithalekshmy/kerala-gate-app/tree/data)

---

## Project Structure

```
kerala-gate-app/
├── backend/
│   ├── app.py              # Flask server, API endpoints, startup
│   ├── database.py         # SQLite schema, CSV loading
│   ├── gate_status.py      # OPEN/WARNING/CLOSED calculation
│   ├── live_status.py      # Live running status (rappid.in)
│   ├── delay_logger.py     # Saves real observed delays for training
│   └── ml_predict.py       # Load models, predict delay & closure
│
├── frontend/
│   ├── index.html          # Map page (Leaflet.js)
│   ├── gate.html           # Gate detail page
│   ├── search.html         # Search & filter page
│   ├── app.js              # All frontend logic
│   └── style.css           # Styling
│
├── ml/
│   ├── train_delay_model.py      # Model 1: predict train delays
│   ├── delay_model_meta.json     # Training date, data source, metrics
│   ├── train_closure_model.py    # Model 2: predict closure duration
│   └── collect_closure_data.py   # Crowdsource real data from users
│
├── scripts/
│   ├── fetch_real_trains.py      # Real timetables (rappid.in + erail.in)
│   ├── collect_delays.py         # Collect real delays into the open dataset
│   ├── generate_schedules.py     # (Old) Estimated timetables from average speed
│   ├── match_gates_to_trains.py  # Geographic gate-to-train matching
│   └── scrape_schedules.py       # (Alt) Scrape from erail.in
│
├── data/
│   ├── kerala_gates.csv          # 1,222 gate locations (OSM)
│   ├── kerala_stations.csv       # 172 stations with coordinates
│   ├── train_schedules.csv       # Real train timetables (fetched 20 Dec 2026)
│   ├── gate_train_mapping.csv    # Gate ↔ train associations
│   ├── historical_delays.csv     # Synthetic training data (v1 delay model)
│   └── raw/                      # Original OpenStreetMap exports
│       ├── gates_raw.geojson
│       ├── stations_raw.geojson
│       ├── rail_tracks.json      # Track shapes, used to follow the line between stations
│       └── overpass_queries.txt  # Overpass queries used to export them
│
├── .github/workflows/
│   └── collect-delays.yml        # Runs collect_delays.py every hour
│
└── docs/
    ├── Learn.md                  # Full project walkthrough & explanation
    └── Plan.md                   # Original build plan
```

---

## Deploying online (Render)

The app runs as one Render **Web Service** connected to this repo:

| Setting | Value |
|---|---|
| Runtime | Python 3 (version from `.python-version`) |
| Build command | `pip install -r backend/requirements.txt && python -m ml.train_delay_model && python -m ml.train_closure_model` |
| Start command | `gunicorn --workers 1 --threads 4 --timeout 120 --bind 0.0.0.0:$PORT "backend.app:create_app()"` |

Use **one worker**: the 60-second status refresh runs inside the app, and more workers would each run their own copy. The build step trains both models, so the delay model always uses the latest public dataset. Every push to `main` redeploys.

---

## ML Models

### Model 1 — Train Delay Prediction

Predicts how many minutes late a train will be at a station, using **gradient boosting** (scikit-learn `HistGradientBoostingRegressor`, absolute-error loss).

> **Status (last trained 30 Dec 2026): trained on real data.**
> 16,929 real station delays from 280 trains, collected 20–30 Dec 2026. Tested on the last 3 days, which the model never saw during training.

| Metric (real test set, 28–30 Dec 2026) | Value |
|---|---|
| MAE | **6.4 min** |
| Baseline MAE (delay = previous station's delay) | 6.8 min |
| R² | 0.338 |

The model beats the simple baseline by about 0.4 minutes (about 7%). Most of what it knows comes from the previous station's delay; distance from origin and the train itself add a little. With only 11 days of data, the month and day of week can't help yet. The dataset grows every day, so the model should improve as it's retrained.

#### Collecting real delay data

Real delays are collected in two ways. Both save the delay at each station the train has **already passed** (stations ahead of the train only have projected times):

1. **Automatically, every hour, on GitHub Actions** ([workflow](.github/workflows/collect-delays.yml)). `scripts/collect_delays.py` fetches all ~315 trains and publishes the result as an open dataset on the [`data` branch](https://github.com/Amrithalekshmy/kerala-gate-app/tree/data). This doesn't need anyone's computer to be on.
2. **While the app runs.** Every live-status fetch is also saved to the local `delay_observations` table (`backend/delay_logger.py`). Check progress at `/api/model/info`.

To retrain (it downloads the dataset if `data/delay_observations.csv` is missing):

```bash
python -m ml.train_delay_model
```

The script uses real data once there are at least **2,000 observations over 7 days**, and falls back to synthetic data otherwise. With real data it:
- tests on the most recent days (a time-based split), not a random sample
- reports the baseline MAE next to the model's MAE
- writes `ml/delay_model_meta.json` (training date, data source, date range, metrics). The gate and search pages show this as a note.

Training details for the current model are in `ml/delay_model_report.txt`.

### Model 2 — Gate Closure Duration

Predicts how long a gate stays closed based on train type, coaches, speed, and time of day. Falls back to physics-based estimation (`distance / speed`) when the model isn't available.

> **Status: trained on synthetic data.**
> The 5,000 training rows come from `generate_training_data()`: a physics estimate (train length plus a 200 m approach distance, divided by speed) with random noise added. No real closure durations have been recorded yet.
> Users can report closures through `/api/report/closed` and `/api/report/opened`, which save to the `gate_closure_events` table. The training script reads `data/gate_closure_events.csv` and needs 100+ records before it stops using synthetic data, so those reports still need to be exported to that file.

---

## API Reference

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/gates` | All gates with current status |
| GET | `/api/gates/<id>` | Gate detail with upcoming trains |
| GET | `/api/gates/nearby?lat=X&lon=Y&radius=5` | Gates within radius (km) |
| GET | `/api/trains/<number>/position` | Train position and upcoming gates |
| GET | `/api/stats` | Dashboard statistics |
| GET | `/api/predict/delay?train=16301` | ML delay prediction |
| GET | `/api/model/info` | Model training date, data source, real delays collected |
| POST | `/api/report/closed` | Report gate closure (crowdsource) |
| POST | `/api/report/opened` | Report gate opening (crowdsource) |

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | Python, Flask, APScheduler |
| Database | SQLite |
| ML | scikit-learn (gradient boosting, Random Forest), pandas, joblib |
| Frontend | Vanilla HTML/CSS/JS, Leaflet.js |
| Map Tiles | OpenStreetMap |
| Gate Data | OpenStreetMap (1,222 level crossings) |

---

## License
Code: MIT, see LICENSE.

Gate and station data © OpenStreetMap contributors, available under the
Open Database License (ODbL). Train schedules and live running status
come from third-party sources (confirmtkt.com, rappid.in) and are not
covered by this license.
