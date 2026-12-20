"""
Real delay data collection.

Every time the app fetches a train's live running status (rappid.in),
we save the delay observed at each station the train has already reached.
Over a few weeks this builds a real training set for the delay model,
replacing the synthetic data used in v1.

One row = one train at one station on one day.
"""

from datetime import datetime

from backend.database import get_db


def _hour(time_str):
    """'14:35' -> 14, or None."""
    try:
        return int(time_str.split(':')[0])
    except (AttributeError, ValueError, IndexError):
        return None


def log_observations(train_number, stations, current_idx, now=None):
    """
    Save delay observations for stations the train has already reached.

    stations    - parsed station list from live_status.fetch_live_status
    current_idx - index of the station the API marks as current; stations
                  after it only have projected times, so they are skipped.
                  If the API gave no current station (train not running),
                  nothing is logged.
    """
    if current_idx is None or current_idx < 0 or not stations:
        return 0

    if now is None:
        now = datetime.now()
    observed_date = now.strftime('%Y-%m-%d')
    fetched_at = now.strftime('%Y-%m-%d %H:%M:%S')

    rows = []
    prev_delay = 0
    for stn in stations[:current_idx + 1]:
        if stn.get('is_source'):
            prev_delay = stn.get('delay_minutes', 0) or 0
            continue
        if not stn.get('actual_time') or not stn.get('scheduled_time'):
            continue

        delay = stn.get('delay_minutes', 0) or 0
        sched_hour = _hour(stn['scheduled_time'])
        if sched_hour is None:
            continue

        rows.append((
            str(train_number),
            stn.get('station_name', ''),
            observed_date,
            now.weekday(),
            now.month,
            stn['scheduled_time'],
            stn['actual_time'],
            sched_hour,
            prev_delay,
            stn.get('distance_km', 0) or 0,
            delay,
            fetched_at,
        ))
        prev_delay = delay

    if not rows:
        return 0

    conn = get_db()
    try:
        # Re-fetching the same train updates the row with the latest value
        # (the current station's time can still change until it departs).
        conn.executemany('''
            INSERT INTO delay_observations (
                train_number, station_name, observed_date, day_of_week, month,
                scheduled_time, actual_time, scheduled_hour,
                prev_station_delay, distance_from_origin, delay_minutes,
                fetched_at, source
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'rappid.in live status')
            ON CONFLICT(train_number, station_name, observed_date) DO UPDATE SET
                actual_time = excluded.actual_time,
                prev_station_delay = excluded.prev_station_delay,
                delay_minutes = excluded.delay_minutes,
                fetched_at = excluded.fetched_at
        ''', rows)
        conn.commit()
    finally:
        conn.close()

    return len(rows)


def observation_summary():
    """Count of real observations collected so far, plus date range."""
    conn = get_db()
    try:
        row = conn.execute('''
            SELECT COUNT(*) AS n,
                   COUNT(DISTINCT train_number) AS trains,
                   MIN(observed_date) AS first_date,
                   MAX(observed_date) AS last_date
            FROM delay_observations
        ''').fetchone()
    finally:
        conn.close()
    return {
        'observations': row['n'],
        'trains': row['trains'],
        'first_date': row['first_date'],
        'last_date': row['last_date'],
    }
