# Kerala Gate Watch

Estimated status of railway level crossings across Kerala, based on real train timetables adjusted with live train delays. Know before you go: is the gate likely open, closing soon, or closed?

> **How accurate is it?** Nothing measures the gates directly. Status is worked out from when trains are due to pass:
> - **Timetables are real:** official scheduled times for 315 trains (rappid.in), with running days from erail.in, fetched 20 Dec 2026. 307 of them pass at least one matched gate. The other 8, mostly on the Shoranur–Nilambur and Alappuzha–Ernakulam lines, have no gates matched yet.
> - **Crossing times are estimated:** the timetable only lists stops, so the time a train passes a gate between two stops is interpolated.
> - **Live delays** are added on top every 60 seconds.
> - **Coverage:** 872 of the 1,222 gates are matched to trains. The other 350 show as UNKNOWN (grey).

![Python](https://img.shields.io/badge/Python-3.10+-3776AB?logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-2.x-000000?logo=flask)
![scikit-learn](https://img.shields.io/badge/scikit--learn-ML-F7931E?logo=scikit-learn&logoColor=white)
![Leaflet](https://img.shields.io/badge/Leaflet.js-Map-199900?logo=leaflet&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-Database-003B57?logo=sqlite&logoColor=white)

---

## The Problem

Kerala has one of India's densest railway networks. Level crossings (where roads cross railway tracks) cause unpredictable traffic delays. There's no easy way to know if a gate on your route is closed — or about to close.

## The Solution

Kerala Gate Watch combines **train schedules**, **geographic matching**, and **ML-based delay prediction** to estimate the status of railway gates in Kerala.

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
source venv/bin/activate
pip install -r backend/requirements.txt

# 2. Data (already included; to refresh the timetables)
python -m scripts.fetch_real_trains        # real timetables (~6 min)
python -m scripts.match_gates_to_trains

# 3. Train ML models (optional — app works without them)
python -m ml.train_delay_model
python -m ml.train_closure_model

# 4. Run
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
│       └── overpass_queries.txt  # Overpass queries used to export them
│
└── docs/
    ├── Learn.md                  # Full project walkthrough & explanation
    └── Plan.md                   # Original build plan
```

---

## ML Models

### Model 1 — Train Delay Prediction

Predicts how many minutes late a train will be, using a **Random Forest Regressor** (100 trees).

> **Status (last trained 20 Dec 2026): trained on synthetic data.**
> The numbers below show that the pipeline works. They do **not** show real-world accuracy.
> Real delay data has been collected since 20 Dec 2026 (see below), and the model will be retrained on it.

| Metric (synthetic test set) | Value |
|---|---|
| MAE | 5.0 min |
| Baseline MAE (delay = previous station's delay) | 5.0 min |
| R² | 0.799 |

On synthetic data the model does **not** beat the simple baseline. That's expected: the synthetic generator makes the delay mostly a copy of the previous station's delay. Whether the extra features (time of day, month, train, distance) help on real trains is what the real data will show.

#### Collecting real delay data

Every time the app fetches a train's live running status (rappid.in), `backend/delay_logger.py` saves the actual delay at each station the train has already passed into the `delay_observations` table. Stations ahead of the train are skipped, because those times are only projections. Check progress at `/api/model/info`.

To retrain:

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
| ML | scikit-learn (Random Forest), pandas, joblib |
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
