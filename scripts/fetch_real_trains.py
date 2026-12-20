"""
Fetch real Kerala train timetables.

  - erail.in   : which trains run through Kerala, and on which days
  - rappid.in  : each train's official scheduled time at every halt

Station names from rappid.in are matched to codes in kerala_stations.csv.
Stations outside Kerala keep an empty code (the gate matcher skips them).

Usage:
    python -m scripts.fetch_real_trains              # writes data/train_schedules.csv
    python -m scripts.fetch_real_trains --out x.csv  # write somewhere else
"""

import argparse
import csv
import difflib
import os
import re
import sys
import time

import requests

DATA_DIR = os.path.join(os.path.dirname(__file__), '..', 'data')
STATIONS_FILE = os.path.join(DATA_DIR, 'kerala_stations.csv')
OUTPUT_FILE = os.path.join(DATA_DIR, 'train_schedules.csv')

ERAIL_BASE = 'https://erail.in/rail/getTrains.aspx'
RAPPID_BASE = 'https://rappid.in/apis/train.php'
HEADERS = {'User-Agent': 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36'}

FIELDNAMES = [
    'train_number', 'train_name', 'station_code', 'station_name',
    'arrival_time', 'departure_time', 'distance_km',
    'day_of_journey', 'runs_on_days',
]

# Major Kerala station pairs to search for trains
STATION_PAIRS = [
    ('MAQ', 'TVC'), ('TVC', 'MAQ'),
    ('ERS', 'TVC'), ('TVC', 'ERS'),
    ('CLT', 'TVC'), ('TVC', 'CLT'),
    ('SRR', 'TVC'), ('TVC', 'SRR'),
    ('CAN', 'ERS'), ('ERS', 'CAN'),
    ('CAN', 'TVC'), ('TVC', 'CAN'),
    ('CLT', 'ERS'), ('ERS', 'CLT'),
    ('SRR', 'ERS'), ('ERS', 'SRR'),
    ('TCR', 'ERS'), ('ERS', 'TCR'),
    ('MAQ', 'ERS'), ('ERS', 'MAQ'),
    ('QLN', 'TVC'), ('TVC', 'QLN'),
    ('KYJ', 'TVC'), ('TVC', 'KYJ'),
    ('CAN', 'CLT'), ('CLT', 'CAN'),
    ('SRR', 'CLT'), ('CLT', 'SRR'),
    ('SRR', 'PGT'), ('PGT', 'SRR'),
    ('TCR', 'GUV'), ('GUV', 'TCR'),
    ('SRR', 'NIL'), ('NIL', 'SRR'),
    ('KYJ', 'PUU'), ('PUU', 'KYJ'),
    ('ERS', 'KTYM'), ('KTYM', 'ERS'),
    ('QLN', 'NCJ'), ('NCJ', 'QLN'),
    ('ALLP', 'ERS'), ('ERS', 'ALLP'),
    ('TVC', 'NCJ'), ('NCJ', 'TVC'),
]

# rappid.in spellings that fuzzy matching gets wrong or can't find
NAME_ALIASES = {
    'Trivandrum Cntl': 'TVC',
    'Trivandrum Pett': 'TVP',
    'Trivandrumnorth': 'TVCN',
    'Trivandrum North': 'TVCN',
    'Alleppey': 'ALLP',
    'Angamali': 'AFK',
    'Ettumanur': 'ETM',
    'Vaikom': 'VARD',
    'Auvaneswsarem': 'AVS',
    'Cannanore South': 'CS',
    'Cheppad Halt': 'CHPD',
    # Look-alike names outside Kerala, or different stations: no code
    'Kundapura': '',
    'Pugalur': '',
    'Thiruvananthapuram South': '',
}


def _aliases():
    return {normalize(k): v for k, v in NAME_ALIASES.items()}


def normalize(name):
    name = name.lower()
    name = re.sub(r'\(.*?\)|railway station', '', name)
    name = re.sub(r'\bjunction\b', 'jn', name)
    name = re.sub(r'\bjn\.?', 'jn', name)
    return re.sub(r'[^a-z]', '', name)


def load_kerala_stations():
    """station name (normalized) -> station_code."""
    by_name = {}
    with open(STATIONS_FILE, 'r', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            code = row['station_code'].strip()
            if code:  # skip metro stops etc. that have no railway code
                by_name[normalize(row['station_name'])] = code
    return by_name


_ALIASES = None


def resolve_code(station_name, by_name):
    global _ALIASES
    if _ALIASES is None:
        _ALIASES = _aliases()
    key = normalize(station_name)
    if key in _ALIASES:
        return _ALIASES[key]
    if key in by_name:
        return by_name[key]
    # "Shoranur Jn" vs "Shoranur", "Thrisur" vs "Thrissur", ...
    stripped = re.sub(r'jn$', '', key)
    if stripped in by_name:
        return by_name[stripped]
    match = difflib.get_close_matches(key, by_name.keys(), n=1, cutoff=0.85)
    return by_name[match[0]] if match else ''


def discover_trains():
    """All regular trains running between major Kerala stations (erail.in)."""
    print("Discovering Kerala trains from erail.in...")
    all_trains = {}

    for i, (frm, to) in enumerate(STATION_PAIRS):
        print(f"  [{i+1}/{len(STATION_PAIRS)}] {frm} -> {to}...", end=' ', flush=True)
        url = f'{ERAIL_BASE}?Station_From={frm}&Station_To={to}&DataSource=0&Language=0&Cache=true'
        try:
            resp = requests.get(url, headers={**HEADERS, 'Referer': 'https://erail.in/'}, timeout=15)
            count = 0
            for rec in resp.text.split('^')[1:]:
                fields = rec.split('~')
                if len(fields) <= 13:
                    continue
                train_num = fields[0]
                # Skip special / one-off trains (numbers starting with 0)
                if not train_num.isdigit() or train_num.startswith('0'):
                    continue
                if train_num not in all_trains:
                    all_trains[train_num] = {'number': train_num, 'runs_on': fields[13]}
                    count += 1
            print(f"{count} new")
        except Exception as e:
            print(f"Error: {e}")
        time.sleep(0.5)

    print(f"\nDiscovered {len(all_trains)} unique trains")
    return all_trains


def fetch_schedule(train_number):
    """Official scheduled time at each halt, from rappid.in."""
    try:
        resp = requests.get(
            RAPPID_BASE,
            params={'type': 'livetrainstatus', 'train_no': str(train_number)},
            headers=HEADERS,
            timeout=15,
        )
        data = resp.json()
    except Exception:
        return None, None

    if not data.get('success') or not data.get('data'):
        return None, None

    name = re.sub(r'^\d+\s+', '', data.get('train_name', '')).replace(' Running Status', '').strip()

    schedule = []
    for stn in data['data']:
        # timing is "<actual><scheduled>", e.g. "14:5614:56"; we want the scheduled part
        timing = stn.get('timing', '')
        match = re.match(r'(\d{2}:\d{2})(\d{2}:\d{2})', timing) or re.match(r'(\d{2}:\d{2})()', timing)
        if not match:
            continue
        scheduled = match.group(2) or match.group(1)

        dist_match = re.search(r'([\d.]+)', stn.get('distance', '') or '')
        halt = stn.get('halt', '')
        schedule.append({
            'station_name': stn.get('station_name', '').strip(),
            'time': scheduled,
            'is_source': halt == 'Source',
            'is_destination': halt == 'Destination',
            'distance_km': float(dist_match.group(1)) if dist_match else 0.0,
        })

    return name, schedule


def format_runs_on(erail_days):
    """erail.in days string starts on Monday: '0101100' -> '-T-TF--'."""
    if not erail_days or len(erail_days) < 7:
        return 'MTWTFSS'
    template = 'MTWTFSS'
    return ''.join(template[i] if erail_days[i] == '1' else '-' for i in range(7))


def build_rows(number, name, schedule, runs_on, by_name, unmatched):
    rows = []
    day = 1
    prev_minutes = None
    for stop in schedule:
        h, m = map(int, stop['time'].split(':'))
        minutes = h * 60 + m
        if prev_minutes is not None and minutes < prev_minutes - 60:
            day += 1  # passed midnight
        prev_minutes = minutes

        code = resolve_code(stop['station_name'], by_name)
        if not code:
            unmatched[stop['station_name']] = unmatched.get(stop['station_name'], 0) + 1

        rows.append({
            'train_number': number,
            'train_name': name,
            'station_code': code,
            'station_name': stop['station_name'],
            'arrival_time': '--' if stop['is_source'] else stop['time'],
            'departure_time': '--' if stop['is_destination'] else stop['time'],
            'distance_km': stop['distance_km'],
            'day_of_journey': day,
            'runs_on_days': runs_on,
        })
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--out', default=OUTPUT_FILE)
    args = parser.parse_args()

    by_name = load_kerala_stations()
    print(f"Loaded {len(by_name)} Kerala stations")

    trains = discover_trains()
    if not trains:
        print("No trains discovered — erail.in may be down. Nothing written.")
        sys.exit(1)

    print(f"\nFetching schedules for {len(trains)} trains from rappid.in...")
    all_rows, unmatched = [], {}
    success = failed = 0

    for i, train in enumerate(sorted(trains.values(), key=lambda t: t['number'])):
        num = train['number']
        print(f"  [{i+1}/{len(trains)}] {num}...", end=' ', flush=True)
        name, schedule = fetch_schedule(num)
        if schedule and len(schedule) >= 2:
            rows = build_rows(num, name, schedule, format_runs_on(train['runs_on']), by_name, unmatched)
            in_kerala = sum(1 for r in rows if r['station_code'])
            if in_kerala >= 2:
                all_rows.extend(rows)
                success += 1
                print(f"{name}: {len(rows)} stops, {in_kerala} in Kerala")
            else:
                failed += 1
                print("fewer than 2 Kerala stops, skipped")
        else:
            failed += 1
            print("FAILED")
        time.sleep(1.0)

    if success < len(trains) * 0.5:
        print(f"\nOnly {success}/{len(trains)} trains fetched — not overwriting {args.out}.")
        sys.exit(1)

    with open(args.out, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(all_rows)

    print(f"\n{'=' * 50}")
    print(f"Done! Success: {success}, Failed/skipped: {failed}")
    print(f"Total schedule rows: {len(all_rows)}")
    print(f"Output: {args.out}  (fetched {time.strftime('%Y-%m-%d')})")
    if unmatched:
        print(f"\n{len(unmatched)} station names had no Kerala code (outside Kerala, or a spelling to alias):")
        for n, c in sorted(unmatched.items(), key=lambda x: -x[1])[:60]:
            print(f"  {c:4d}  {n}")


if __name__ == '__main__':
    main()
