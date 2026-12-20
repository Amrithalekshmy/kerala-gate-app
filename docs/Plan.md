# Kerala Railway Gate Status App — Build Plan

## What This App Does
A web app that shows real-time railway level crossing (gate) status in Kerala.
When a train is approaching a gate, the app shows the gate as CLOSED with a
countdown timer. When no train is near, the gate shows as OPEN. Users can see
this on a map and get alerts before they reach a closed gate.

---

## Datasets Available (already collected, in /data folder)

### 1. kerala_gates.csv
Gates database — 1222 railway level crossings in Kerala.
Columns: gate_id, display_name, lat, lon, road_name, nearest_place, district

### 2. kerala_stations.csv
Stations database — 172 railway stations in Kerala with official codes.
Columns: station_code, station_name, station_name_ml, lat, lon

### 3. gates_raw.geojson
Raw GeoJSON from OpenStreetMap with all gate Points and road LineStrings.
Use this if you need raw geometry data.

### 4. stations_raw.geojson
Raw GeoJSON from OpenStreetMap with all station Points.

---

## What Still Needs To Be Built

### Phase 1 — Data (Complete this before touching the app)

#### Step 1.1 — Scrape Train Schedules from erail.in

Goal: Build a database of every train passing through Kerala with its
full station-by-station schedule.

How to do it:
- Get list of all trains running on the Kerala coastal line (TVC to MAQ/CBE)
- For each train, fetch its schedule from erail.in
- erail.in URL pattern: https://erail.in/train/{train_number}
- The schedule table has columns: station code, station name, arrival, departure, distance from origin (km)
- Save to: train_schedules.csv

train_schedules.csv columns:
  train_number, train_name, station_code, station_name,
  arrival_time, departure_time, distance_km, day_of_journey, runs_on_days

Key trains to start with (Kerala coastal line, already found from erail.in):
  16606, 20634, 12076, 16650, 20923, 19577, 16346, 16329, 12431,
  22633, 12082, 16334, 20632, 16336, 16629, 16604, 16347, 06041, 22653
  (Add more local trains — search TVC to ERS, ERS to CLT, ERS to SRR separately)

Important notes for scraping:
- Use requests + BeautifulSoup
- Add time.sleep(2) between requests — erail.in will block you if too fast
- Times are in HH:MM 24hr format
- Some trains don't run every day — capture the "runs on days" field (M/T/W/T/F/S/S)
- Distance in km from origin is critical — needed for gate matching in Step 1.2

#### Step 1.2 — Match Gates to Train Routes

Goal: For each gate, figure out which trains pass through it and at
what estimated time.

How it works conceptually:
- Every gate has lat/lon coordinates
- Every station has lat/lon coordinates
- A train travels in order: Station A → Station B → Station C...
- A gate that sits geographically between Station A and Station B
  is crossed by the train between its departure from A and arrival at B
- Estimated crossing time = departure_time_A + (fraction of distance * travel_time_A_to_B)

Algorithm:
1. For each gate G:
   a. Find the two nearest stations S1 and S2 on the same railway line
      (use haversine distance formula — see below)
   b. Check that the gate is actually BETWEEN S1 and S2, not beside the line
      (dot product check — gate should project onto the S1-S2 segment)
   c. For every train that stops at both S1 and S2 consecutively:
      - Calculate what fraction of the S1→S2 distance the gate is at
      - Estimated crossing time = S1_departure + fraction * (S2_arrival - S1_departure)
      - Add this to the gate-train mapping

2. Save to: gate_train_mapping.csv
   Columns: gate_id, train_number, train_name, estimated_crossing_time,
            prev_station_code, next_station_code, runs_on_days

Haversine distance formula (use this for all distance calculations):
```python
import math
def haversine(lat1, lon1, lat2, lon2):
    R = 6371  # Earth radius in km
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = math.sin(dlat/2)**2 + math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) * math.sin(dlon/2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))
    return R * c
```

Gate-to-line assignment rule:
- A gate belongs to a railway line segment if it is within 500 meters
  of the straight line between two consecutive stations
- If a gate is within 500m of two different lines (junction area),
  assign it to both

#### Step 1.3 — NTES Live Train Position (Optional for v1, required for v2)

Goal: Get real-time train positions to improve crossing time accuracy.

API: Indian Railways NTES (National Train Enquiry System)
URL pattern: https://enquiry.indianrail.gov.in/mntes/

There is an unofficial JSON endpoint used by many Indian developers:
  https://enquiry.indianrail.gov.in/mntes/q?opt=TR&trainNo={train_number}

This returns current position, last station crossed, delay in minutes.

Use this to adjust estimated crossing times:
  adjusted_time = estimated_time + delay_minutes

For v1 of the app, skip live data and use schedule only.
Mark all times as "scheduled" in the UI.
Add live data in v2.

---

### Phase 2 — Backend (Python/Flask or Node.js/Express)

The backend is a simple API server that the frontend talks to.

#### Endpoints needed:

GET /gates
Returns list of all gates with current status.
Response: [{gate_id, display_name, lat, lon, status, next_train, minutes_until_closing}]

GET /gates/{gate_id}
Returns detailed info for one gate.
Response: {gate_id, display_name, lat, lon, road_name, district,
           upcoming_trains: [{train_number, train_name, estimated_time, minutes_away}]}

GET /gates/nearby?lat={lat}&lon={lon}&radius={km}
Returns gates within radius km of a location.
Useful for "gates near me" feature.

GET /trains/{train_number}/position
Returns current position and next gates this train will close.

#### Gate Status Logic:

A gate is CLOSED when a train is within X minutes of reaching it.
A gate is ABOUT TO CLOSE when a train is between X and Y minutes away.
A gate is OPEN when no train is within Y minutes.

Recommended values (adjust after testing):
- CLOSED: train is 0-5 minutes away
- WARNING: train is 5-15 minutes away
- OPEN: no train within 15 minutes

Status calculation (run this every 60 seconds):
```
for each gate:
    for each train mapped to this gate:
        if train runs today:
            time_until_crossing = estimated_crossing_time - current_time
            if 0 <= time_until_crossing <= 5 min: status = CLOSED
            elif 5 < time_until_crossing <= 15 min: status = WARNING
    if no train qualifies: status = OPEN
```

#### Tech stack recommendation:
- Python + Flask (simple, you already know Python from this project)
- Store data in SQLite (no server setup needed, file-based database)
- Run status recalculation every 60 seconds using APScheduler

#### Database schema (SQLite):

```sql
CREATE TABLE gates (
    gate_id TEXT PRIMARY KEY,
    display_name TEXT,
    lat REAL,
    lon REAL,
    road_name TEXT,
    nearest_place TEXT,
    district TEXT
);

CREATE TABLE stations (
    station_code TEXT PRIMARY KEY,
    station_name TEXT,
    station_name_ml TEXT,
    lat REAL,
    lon REAL
);

CREATE TABLE train_schedules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    train_number TEXT,
    train_name TEXT,
    station_code TEXT,
    arrival_time TEXT,
    departure_time TEXT,
    distance_km REAL,
    runs_on_days TEXT
);

CREATE TABLE gate_train_mapping (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    gate_id TEXT,
    train_number TEXT,
    train_name TEXT,
    estimated_crossing_time TEXT,
    prev_station_code TEXT,
    next_station_code TEXT,
    runs_on_days TEXT
);
```

---

### Phase 3 — Frontend (Web App)

Simple responsive web app. Works on mobile and desktop.

#### Pages:

1. Map Page (main page)
   - Full screen map using Leaflet.js (free, open source map library)
   - Gates shown as colored dots: GREEN = open, YELLOW = warning, RED = closed
   - Click any gate to see popup: gate name, status, next train, countdown timer
   - "Near Me" button — shows gates within 5km of user's location
   - Auto-refreshes gate status every 60 seconds

2. Gate Detail Page
   - Gate name, road, district
   - Current status (big colored indicator)
   - List of all trains passing today with times
   - Countdown timer if gate is about to close

3. Search Page
   - Search gates by district or road name
   - Filter by status (show only closed/warning gates)

#### Tech stack:
- Plain HTML + CSS + JavaScript (no frameworks needed for v1)
- Leaflet.js for the map (load from CDN)
- Fetch API to call your backend endpoints

#### Map color coding:
- 🟢 Green dot = OPEN (no train for 15+ minutes)
- 🟡 Yellow dot = WARNING (train in 5-15 minutes)
- 🔴 Red dot = CLOSED (train in 0-5 minutes)
- ⚪ Grey dot = UNKNOWN (no schedule data for this gate)

---

### Phase 4 — Deployment

For a student project / demo:
- Backend: Deploy free on Render.com or Railway.app
- Frontend: Deploy free on Vercel or Netlify
- Database: SQLite file works fine for demo scale

For production (if Indian Railways or Smart Cities picks it up):
- Backend: AWS/GCP with proper server
- Database: PostgreSQL instead of SQLite
- Add caching layer (Redis) for gate status

---

### Phase 5 — ML Models (Add After Core App Is Working)

Do NOT build these until Phase 1-4 are complete and tested.
These are improvements on top of a working app, not part of the foundation.

---

#### ML Model 1 — Train Delay Prediction

**Why this matters:**
Indian trains are frequently late. Without delay prediction, the app will show
a gate as CLOSED when the train is actually 45 minutes behind schedule — making
the app untrustworthy. This model fixes that by predicting how late a train
will be at each gate.

**What it predicts:**
Given a train, a gate, and current conditions — predict delay in minutes.
This is a regression problem (predicting a number, not a category).

**Input features (things the model learns from):**
- train_number — some trains are chronically late
- day_of_week — weekends vs weekdays behave differently
- month — monsoon season (June-September) causes more delays
- scheduled_time — rush hour trains get delayed more
- prev_station_delay — if train was 20 min late at last station, likely still late
- distance_from_origin — delays compound over longer journeys
- is_express — express trains recover delays faster than passenger trains

**Output:**
- predicted_delay_minutes — how many minutes late the train will be at this gate

**Training data — where to get it:**
Indian Railways publishes historical train running data. Two sources:
1. data.gov.in — Indian government open data portal, search "train punctuality"
2. Kaggle — search "Indian Railways delay dataset", several public datasets exist
   with years of historical arrival/departure times vs scheduled times

Minimum data needed: 6 months of delay records for Kerala trains.
More data = better predictions.

**Algorithm to use:**
Start with Random Forest Regressor (sklearn). It handles mixed data types well,
doesn't need much preprocessing, and gives good results without tuning.
Upgrade to XGBoost later if you want better accuracy.

```python
# Basic structure
from sklearn.ensemble import RandomForestRegressor
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_absolute_error
import pandas as pd

# Load historical delay data
df = pd.read_csv('historical_delays.csv')

# Features
X = df[['train_number_encoded', 'day_of_week', 'month',
        'scheduled_hour', 'prev_station_delay', 'distance_from_origin',
        'is_express']]
y = df['actual_delay_minutes']

# Train
X_train, X_test, y_train, y_test = train_test_split(X, y, test_size=0.2)
model = RandomForestRegressor(n_estimators=100, random_state=42)
model.fit(X_train, y_train)

# Evaluate
preds = model.predict(X_test)
print(f"Mean error: {mean_absolute_error(y_test, preds):.1f} minutes")

# Save model
import joblib
joblib.dump(model, 'delay_model.pkl')
```

**How to use it in the app:**
In gate_status.py, before calculating time_until_crossing:
```python
predicted_delay = delay_model.predict(features)[0]
adjusted_crossing_time = estimated_crossing_time + timedelta(minutes=predicted_delay)
```

**What to show in the UI:**
- "Train is running ~18 minutes late — adjusted gate closure: 10:48am"
- Show confidence: "High confidence" if similar conditions seen many times in training data

**Accuracy target:**
Mean Absolute Error under 10 minutes is good for v1.
Under 5 minutes is excellent.

**Save model to:** ml/delay_model.pkl
**Save training script to:** ml/train_delay_model.py
**Save evaluation report to:** ml/delay_model_report.txt

---

#### ML Model 2 — Gate Closure Duration Prediction

**Why this matters:**
Right now we only predict WHEN a gate closes, not HOW LONG it stays closed.
A passenger train closes a gate for ~2 minutes. A slow goods train may close
it for 8-10 minutes. This lets drivers make better decisions — if the gate
will only be closed for 2 more minutes, wait. If it'll be closed for 8 more
minutes, take the detour.

**What it predicts:**
Given a train approaching a gate — predict how many minutes the gate will
stay closed. This is also a regression problem.

**Input features:**
- train_type — express, passenger, goods, EMU local
- number_of_coaches — longer trains = longer closure (get from Railways data)
- train_speed_at_gate — faster train = shorter closure
  (estimated from distance between prev and next station / travel time)
- gate_location_type — curve vs straight track affects speed
- time_of_day — trains slow down at certain times

**Output:**
- predicted_closure_minutes — how long gate stays closed

**Training data — where to get it:**
This data doesn't exist publicly — you have to collect it yourself.
Two ways to do this:

Option A (crowdsourced): Add two buttons to the app:
  "Gate just closed" and "Gate just opened"
  Log timestamps. After a few months you have real closure duration data.

Option B (calculated): Use train length data from Indian Railways +
  average speed at each gate segment to mathematically estimate closure
  duration. Not as accurate as real data but works for v1.

Start with Option B to have something working, switch to Option A data
once you have enough user reports (aim for 500+ gate closure events).

**Algorithm to use:**
Random Forest Regressor again — same approach as Model 1.
With limited data, also try Linear Regression as a baseline first.

```python
# Estimated closure duration formula (use until real data available)
def estimate_closure_duration(train_length_m, speed_kmh):
    # Time = distance / speed
    # Train needs to fully clear the gate
    # Gate opens when last coach clears the crossing point
    speed_ms = speed_kmh * (1000 / 3600)  # convert to metres per second
    duration_seconds = train_length_m / speed_ms
    return duration_seconds / 60  # return in minutes

# Typical train lengths:
# Express (24 coaches): ~460 metres
# Passenger (18 coaches): ~360 metres
# Goods (40 wagons): ~600 metres
# EMU local (12 coaches): ~240 metres
```

**How to use it in the app:**
Show on gate detail page:
  "Gate closing in 4 minutes — expected to reopen after ~3 minutes"

This is much more useful than just showing a countdown.

**Save model to:** ml/closure_model.pkl
**Save training script to:** ml/train_closure_model.py
**Save data collection script to:** ml/collect_closure_data.py

---

#### ML Database additions (add these tables to SQLite):

```sql
-- Stores historical delay records for training Model 1
CREATE TABLE historical_delays (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    train_number TEXT,
    station_code TEXT,
    scheduled_arrival TEXT,
    actual_arrival TEXT,
    delay_minutes REAL,
    recorded_date TEXT,
    day_of_week INTEGER,
    month INTEGER
);

-- Stores crowdsourced gate closure events for training Model 2
CREATE TABLE gate_closure_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    gate_id TEXT,
    train_number TEXT,
    closed_at TEXT,
    opened_at TEXT,
    duration_minutes REAL,
    recorded_date TEXT,
    source TEXT  -- 'user_report' or 'calculated'
);
```

---

## Folder Structure to Create

```
kerala-gate-app/
├── data/
│   ├── kerala_gates.csv           ← already done
│   ├── kerala_stations.csv        ← already done
│   ├── train_schedules.csv        ← Step 1.1
│   ├── gate_train_mapping.csv     ← Step 1.2
│   └── historical_delays.csv      ← Phase 5 ML training data
├── scripts/
│   ├── scrape_schedules.py        ← Step 1.1
│   └── match_gates_to_trains.py   ← Step 1.2
├── ml/
│   ├── train_delay_model.py       ← ML Model 1 training script
│   ├── train_closure_model.py     ← ML Model 2 training script
│   ├── collect_closure_data.py    ← crowdsource closure duration data
│   ├── delay_model.pkl            ← saved trained Model 1
│   ├── closure_model.pkl          ← saved trained Model 2
│   └── delay_model_report.txt     ← accuracy evaluation results
├── backend/
│   ├── app.py                     ← Flask server
│   ├── database.py                ← DB setup and queries
│   ├── gate_status.py             ← Status calculation logic
│   ├── ml_predict.py              ← loads models, exposes predict functions
│   └── requirements.txt
├── frontend/
│   ├── index.html                 ← Map page
│   ├── gate.html                  ← Gate detail page
│   ├── search.html                ← Search page
│   ├── style.css
│   └── app.js
└── PLAN.md                        ← This file
```

---

## Build Order (Do Exactly In This Order)

1. scripts/scrape_schedules.py — get train data
2. scripts/match_gates_to_trains.py — link gates to trains
3. backend/database.py — set up SQLite and load all CSVs
4. backend/gate_status.py — status calculation logic
5. backend/app.py — Flask API server
6. frontend/index.html + app.js — map with gate dots
7. frontend/gate.html — gate detail page
8. Test end to end with 10 gates on one line first
9. Expand to all 1222 gates
10. Deploy basic app
11. ml/train_delay_model.py — train Model 1 on historical data
12. backend/ml_predict.py — plug delay predictions into gate_status.py
13. ml/collect_closure_data.py — start collecting closure duration data
14. ml/train_closure_model.py — train Model 2 once enough data collected
15. Update frontend to show closure duration predictions

---

## Important Notes For The Model Building This

- The student who started this project is a beginner. Code should be
  well commented and simple. Avoid complex abstractions.
- Start small — get 10 gates working perfectly before doing all 1222
- The gate-to-train matching (Step 1.2) is the hardest part.
  Test it visually by plotting gates and stations on a map and checking
  the assignments make sense geographically.
- Times in train schedules cross midnight (e.g. a train departing 23:30
  and arriving 00:30 next day). Handle this carefully in time calculations.
- Some trains only run on specific days. Always check runs_on_days before
  calculating status.
- Kerala has both broad gauge and metre gauge lines. All main lines are
  now broad gauge. The Nilgiri Mountain Railway (Mettupalayam-Ooty) is
  narrow gauge but is outside Kerala so ignore it.
- Ernakulam has two stations — Ernakulam Junction (ERS) and Ernakulam
  Town (ERN). They are different stations 2km apart. Do not confuse them.
- Thiruvananthapuram has two stations — Thiruvananthapuram Central (TVC)
  and Thiruvananthapuram Pettah (TVPM). TVC is the main one.
