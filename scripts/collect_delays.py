"""
Collect real train delays into a CSV dataset.

Fetches live running status for every train in data/train_schedules.csv.
Each fetch saves the delays at stations the train has already passed
(see backend/delay_logger.py). The results are merged into
data/delay_observations.csv, which the delay model trains on.

Runs every hour on GitHub Actions (.github/workflows/collect-delays.yml)
and the CSV is published on the repo's `data` branch.

Usage:
    python -m scripts.collect_delays                # fetch all trains, then export
    python -m scripts.collect_delays --export-only  # just export the local database
"""

import argparse
import csv
import os
import random
import time

from backend.database import get_db, init_db
from backend.live_status import fetch_live_status

DATA_DIR = os.path.join(os.path.dirname(__file__), '..', 'data')
SCHEDULES_FILE = os.path.join(DATA_DIR, 'train_schedules.csv')
DEFAULT_OUT = os.path.join(DATA_DIR, 'delay_observations.csv')

COLUMNS = [
    'train_number', 'station_name', 'observed_date', 'day_of_week', 'month',
    'scheduled_time', 'actual_time', 'scheduled_hour',
    'prev_station_delay', 'distance_from_origin', 'delay_minutes',
    'fetched_at', 'source',
]


def key(row):
    return (str(row['train_number']), row['station_name'], row['observed_date'])


def train_numbers():
    with open(SCHEDULES_FILE, encoding='utf-8') as f:
        return sorted({r['train_number'] for r in csv.DictReader(f)})


def fetch_all(delay_s=1.0, budget_s=20 * 60):
    """Fetch every train, in random order, stopping after budget_s seconds
    so a slow API can't make the run time out before the data is saved."""
    trains = train_numbers()
    random.shuffle(trains)
    print(f"Fetching live status for {len(trains)} trains...", flush=True)
    start = time.time()
    ok = 0
    for i, num in enumerate(trains, 1):
        if time.time() - start > budget_s:
            print(f"  Time budget reached after {i - 1} trains", flush=True)
            break
        if fetch_live_status(num):
            ok += 1
        if i % 50 == 0:
            print(f"  {i}/{len(trains)}", flush=True)
        time.sleep(delay_s)
    print(f"  {ok}/{len(trains)} trains returned data", flush=True)


def export(out_path):
    """Merge the database's observations into the CSV (database wins on conflicts)."""
    merged = {}
    if os.path.exists(out_path):
        with open(out_path, encoding='utf-8') as f:
            for row in csv.DictReader(f):
                merged[key(row)] = row
    before = len(merged)

    conn = get_db()
    try:
        for row in conn.execute(f"SELECT {', '.join(COLUMNS)} FROM delay_observations"):
            merged[key(row)] = dict(row)
    finally:
        conn.close()

    rows = sorted(merged.values(), key=lambda r: (r['observed_date'], str(r['train_number']), r['fetched_at'] or ''))
    with open(out_path, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=COLUMNS)
        writer.writeheader()
        writer.writerows(rows)

    days = len({r['observed_date'] for r in rows})
    print(f"Exported {len(rows)} observations over {days} days to {out_path} "
          f"({len(rows) - before} new)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default=DEFAULT_OUT)
    parser.add_argument('--export-only', action='store_true')
    args = parser.parse_args()

    init_db()
    if not args.export_only:
        fetch_all()
    export(args.out)


if __name__ == '__main__':
    main()
