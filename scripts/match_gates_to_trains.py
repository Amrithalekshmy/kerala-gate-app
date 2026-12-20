"""
Match railway gates to train routes.
For each gate, find which trains pass through it and estimate crossing times.

Algorithm:
1. Build consecutive station pairs from every train's stops (stops with no
   known location are skipped, so the route joins across them)
2. Follow the real OpenStreetMap track from one station to the next
   (shortest path over data/raw/rail_tracks.json)
3. A gate is on that stretch if it lies within 150 m of the path; its position
   along the path gives the crossing time between the two stations' times
4. If the track path can't be found, fall back to the straight line between
   the stations (gate within 500 m)

Output: data/gate_train_mapping.csv
"""

import csv
import heapq
import json
import math
import os
from collections import defaultdict
from datetime import datetime, timedelta

DATA_DIR = os.path.join(os.path.dirname(__file__), '..', 'data')
GATES_FILE = os.path.join(DATA_DIR, 'kerala_gates.csv')
STATIONS_FILE = os.path.join(DATA_DIR, 'kerala_stations.csv')
SCHEDULES_FILE = os.path.join(DATA_DIR, 'train_schedules.csv')
OUTPUT_FILE = os.path.join(DATA_DIR, 'gate_train_mapping.csv')

TRACKS_FILE = os.path.join(DATA_DIR, 'raw', 'rail_tracks.json')

# Straight-line fallback: gate within this distance of the station-to-station line (km)
MAX_GATE_DISTANCE_KM = 0.5
# Track path matching
SNAP_KM = 1.0          # station must be this close to a track
NEAR_PATH_KM = 0.15    # gate must be this close to the track path
MAX_DETOUR = 1.8       # path may be at most this many times the timetable distance
STEP_KM = 0.05         # path is sampled every 50 m when looking for gates
GRID = 0.005           # grid cell size in degrees (about 550 m)


def haversine(lat1, lon1, lat2, lon2):
    """Distance between two points on Earth in km."""
    R = 6371
    dlat = math.radians(lat2 - lat1)
    dlon = math.radians(lon2 - lon1)
    a = (math.sin(dlat / 2) ** 2 +
         math.cos(math.radians(lat1)) * math.cos(math.radians(lat2)) *
         math.sin(dlon / 2) ** 2)
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    return R * c


def point_to_segment_distance(px, py, ax, ay, bx, by):
    """
    Distance from point P to line segment AB, and the projection fraction t.
    Uses flat-earth approximation (fine for short distances within Kerala).
    Returns (distance_km, t) where t in [0,1] means the projection is on the segment.
    """
    # Convert to approximate flat coordinates (km)
    mid_lat = math.radians((ay + by) / 2)
    cos_lat = math.cos(mid_lat)

    # Convert degrees to km
    km_per_deg_lat = 111.32
    km_per_deg_lon = 111.32 * cos_lat

    ax_km = ax * km_per_deg_lon
    ay_km = ay * km_per_deg_lat
    bx_km = bx * km_per_deg_lon
    by_km = by * km_per_deg_lat
    px_km = px * km_per_deg_lon
    py_km = py * km_per_deg_lat

    dx = bx_km - ax_km
    dy = by_km - ay_km
    seg_len_sq = dx * dx + dy * dy

    if seg_len_sq < 1e-10:
        # Stations are at same point
        dist = math.sqrt((px_km - ax_km) ** 2 + (py_km - ay_km) ** 2)
        return dist, 0.0

    # Projection fraction: t=0 at A, t=1 at B
    t = ((px_km - ax_km) * dx + (py_km - ay_km) * dy) / seg_len_sq
    t = max(0.0, min(1.0, t))

    # Closest point on segment
    cx = ax_km + t * dx
    cy = ay_km + t * dy

    dist = math.sqrt((px_km - cx) ** 2 + (py_km - cy) ** 2)
    return dist, t


def parse_time(time_str):
    """Parse HH:MM time string, returns minutes since midnight."""
    if not time_str or time_str == '--':
        return None
    try:
        parts = time_str.strip().split(':')
        return int(parts[0]) * 60 + int(parts[1])
    except (ValueError, IndexError):
        return None


def minutes_to_time_str(minutes):
    """Convert minutes since midnight to HH:MM string."""
    minutes = int(minutes) % 1440  # Wrap around midnight
    h = minutes // 60
    m = minutes % 60
    return f"{h:02d}:{m:02d}"


def load_gates():
    """Load gates from CSV."""
    gates = []
    with open(GATES_FILE, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                gates.append({
                    'gate_id': row['gate_id'],
                    'display_name': row['display_name'],
                    'lat': float(row['lat']),
                    'lon': float(row['lon']),
                    'district': row.get('district', ''),
                })
            except (ValueError, KeyError):
                continue
    return gates


def load_stations():
    """Load stations from CSV."""
    stations = []
    with open(STATIONS_FILE, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                stations.append({
                    'station_code': row['station_code'].strip(),
                    'station_name': row['station_name'],
                    'lat': float(row['lat']),
                    'lon': float(row['lon']),
                })
            except (ValueError, KeyError):
                continue
    return stations


def load_schedules():
    """
    Load train schedules and group by train number.
    Returns dict: train_number -> list of stops in order.
    """
    trains = {}
    with open(SCHEDULES_FILE, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            tn = row['train_number']
            if tn not in trains:
                trains[tn] = {
                    'train_name': row['train_name'],
                    'runs_on_days': row.get('runs_on_days', 'MTWTFSS'),
                    'stops': [],
                }
            trains[tn]['stops'].append({
                'station_code': row['station_code'].strip(),
                'station_name': row['station_name'],
                'arrival_time': row['arrival_time'],
                'departure_time': row['departure_time'],
                'distance_km': float(row['distance_km']) if row['distance_km'] else 0,
            })
    return trains


def load_track_graph():
    """Load OSM railway tracks as a graph: node -> [(neighbour, km)]."""
    if not os.path.exists(TRACKS_FILE):
        return None, None
    with open(TRACKS_FILE, 'r', encoding='utf-8') as f:
        data = json.load(f)
    coords = {int(k): tuple(v) for k, v in data['nodes'].items()}
    graph = defaultdict(list)
    for way in data['ways']:
        for a, b in zip(way, way[1:]):
            if a in coords and b in coords:
                d = haversine(*coords[a], *coords[b])
                graph[a].append((b, d))
                graph[b].append((a, d))
    return graph, coords


def build_grid(items):
    """items: iterable of (key, lat, lon) -> dict cell -> [key]."""
    grid = defaultdict(list)
    for key, lat, lon in items:
        grid[(int(lat // GRID), int(lon // GRID))].append(key)
    return grid


def nearby(grid, lat, lon, rings=1):
    cy, cx = int(lat // GRID), int(lon // GRID)
    for dy in range(-rings, rings + 1):
        for dx in range(-rings, rings + 1):
            yield from grid.get((cy + dy, cx + dx), ())


def snap_to_track(lat, lon, node_grid, coords):
    best, best_d = None, SNAP_KM
    for n in nearby(node_grid, lat, lon, rings=2):
        d = haversine(lat, lon, *coords[n])
        if d < best_d:
            best, best_d = n, d
    return best


def shortest_path(graph, start, goal, max_km):
    """Dijkstra from start to goal, giving up beyond max_km. Returns node list."""
    dist = {start: 0.0}
    prev = {}
    heap = [(0.0, start)]
    while heap:
        d, n = heapq.heappop(heap)
        if n == goal:
            path = [n]
            while n in prev:
                n = prev[n]
                path.append(n)
            return path[::-1]
        if d > dist.get(n, 1e18) or d > max_km:
            continue
        for m, w in graph[n]:
            nd = d + w
            if nd < dist.get(m, 1e18):
                dist[m] = nd
                prev[m] = n
                heapq.heappush(heap, (nd, m))
    return None


def gates_on_path(path, coords, gate_grid, gate_by_id):
    """Return {gate_id: t} for gates within NEAR_PATH_KM of the path,
    t = fraction of the path length where the gate lies."""
    pts = [coords[n] for n in path]
    seg_len = [haversine(*a, *b) for a, b in zip(pts, pts[1:])]
    total = sum(seg_len)
    if total <= 0:
        return {}, 0.0

    found = {}
    walked = 0.0
    for (a, b), length in zip(zip(pts, pts[1:]), seg_len):
        steps = max(1, int(length / STEP_KM))
        for k in range(steps + 1):
            f = k / steps
            lat = a[0] + (b[0] - a[0]) * f
            lon = a[1] + (b[1] - a[1]) * f
            along = walked + length * f
            for gid in nearby(gate_grid, lat, lon):
                g = gate_by_id[gid]
                d = haversine(lat, lon, g['lat'], g['lon'])
                if d <= NEAR_PATH_KM and (gid not in found or d < found[gid][0]):
                    found[gid] = (d, along / total)
        walked += length
    return {gid: t for gid, (d, t) in found.items()}, total


def build_station_lookup(stations):
    """Build a dict: station_code -> station info with lat/lon."""
    return {s['station_code']: s for s in stations if s['station_code']}


def find_consecutive_station_pairs(trains, station_lookup):
    """
    Build a list of all consecutive station pairs from train routes
    where both stations are in Kerala (have coordinates).
    Returns list of (station1_code, station2_code, train_number, train_name,
                     dep_time_s1, arr_time_s2, runs_on_days)
    """
    pairs = []
    for train_num, train_data in trains.items():
        stops = [st for st in train_data['stops'] if st['station_code'] in station_lookup]
        for i in range(len(stops) - 1):
            s1 = stops[i]
            s2 = stops[i + 1]
            s1_code = s1['station_code']
            s2_code = s2['station_code']
            if s1_code == s2_code:
                continue

            dep_time = parse_time(s1['departure_time'])
            arr_time = parse_time(s2['arrival_time'])

            if dep_time is None or arr_time is None:
                continue

            pairs.append({
                'station1_code': s1_code,
                'station2_code': s2_code,
                'train_number': train_num,
                'train_name': train_data['train_name'],
                'departure_time': dep_time,
                'arrival_time': arr_time,
                'runs_on_days': train_data['runs_on_days'],
                'schedule_km': abs(s2['distance_km'] - s1['distance_km']),
            })
    return pairs


def segment_crossings(train_pair, t):
    dep = train_pair['departure_time']
    arr = train_pair['arrival_time']
    travel_time = arr - dep
    if travel_time < 0:
        travel_time += 1440  # midnight crossing
    return minutes_to_time_str(dep + t * travel_time)


def match_gates_to_segments(gates, stations, station_lookup, pairs):
    """
    For each station-pair segment, find the gates on it (following the real
    track where possible), then estimate crossing times for every train on it.
    """
    segment_trains = defaultdict(list)
    for pair in pairs:
        segment_trains[(pair['station1_code'], pair['station2_code'])].append(pair)
    print(f"  {len(segment_trains)} unique station-pair segments with trains")

    graph, coords = load_track_graph()
    if graph:
        node_grid = build_grid((n, *coords[n]) for n in graph)
        print(f"  Track graph: {len(graph)} nodes")
    else:
        print(f"  {TRACKS_FILE} not found, using straight lines only")

    gate_by_id = {g['gate_id']: g for g in gates}
    gate_grid = build_grid((g['gate_id'], g['lat'], g['lon']) for g in gates)

    mappings = []
    matched = set()
    seen = set()   # a gate right at a station touches both neighbouring stretches
    via_track = via_line = 0

    for (s1, s2), trains_here in segment_trains.items():
        a, b = station_lookup[s1], station_lookup[s2]
        on_segment = None

        if graph:
            n1 = snap_to_track(a['lat'], a['lon'], node_grid, coords)
            n2 = snap_to_track(b['lat'], b['lon'], node_grid, coords)
            if n1 and n2 and n1 != n2:
                straight = haversine(a['lat'], a['lon'], b['lat'], b['lon'])
                sched = max(t['schedule_km'] for t in trains_here)
                limit = max(sched, straight) * MAX_DETOUR + 2
                path = shortest_path(graph, n1, n2, limit)
                if path:
                    on_segment, _ = gates_on_path(path, coords, gate_grid, gate_by_id)
                    via_track += 1

        if on_segment is None:
            via_line += 1
            on_segment = {}
            for gate in gates:
                dist, t = point_to_segment_distance(
                    gate['lon'], gate['lat'], a['lon'], a['lat'], b['lon'], b['lat'])
                if dist <= MAX_GATE_DISTANCE_KM and 0.01 < t < 0.99:
                    on_segment[gate['gate_id']] = t

        for gate_id, t in on_segment.items():
            if t <= 0.0 or t >= 1.0:
                continue
            matched.add(gate_id)
            for train_pair in trains_here:
                if (gate_id, train_pair['train_number']) in seen:
                    continue
                seen.add((gate_id, train_pair['train_number']))
                mappings.append({
                    'gate_id': gate_id,
                    'train_number': train_pair['train_number'],
                    'train_name': train_pair['train_name'],
                    'estimated_crossing_time': segment_crossings(train_pair, t),
                    'prev_station_code': s1,
                    'next_station_code': s2,
                    'runs_on_days': train_pair['runs_on_days'],
                })

    print(f"  Segments matched along track: {via_track}, straight-line fallback: {via_line}")
    return mappings, len(matched)


def main():
    print("Loading gates...")
    gates = load_gates()
    print(f"  {len(gates)} gates loaded")

    print("Loading stations...")
    stations = load_stations()
    station_lookup = build_station_lookup(stations)
    print(f"  {len(stations)} stations loaded")

    print("Loading train schedules...")
    if not os.path.exists(SCHEDULES_FILE):
        print(f"  ERROR: {SCHEDULES_FILE} not found!")
        print("  Run scrape_schedules.py first to generate train schedule data.")
        print("  Or create a sample file to test with.")
        return

    trains = load_schedules()
    print(f"  {len(trains)} trains loaded")

    print("Building station pairs...")
    pairs = find_consecutive_station_pairs(trains, station_lookup)
    print(f"  {len(pairs)} consecutive station pairs with timings")

    print("Matching gates to train routes...")
    mappings, matched_count = match_gates_to_segments(
        gates, stations, station_lookup, pairs
    )

    print(f"\nResults:")
    print(f"  Gates matched to at least one segment: {matched_count}")
    print(f"  Total gate-train mappings: {len(mappings)}")

    # Write output
    with open(OUTPUT_FILE, 'w', newline='', encoding='utf-8') as f:
        writer = csv.DictWriter(f, fieldnames=[
            'gate_id', 'train_number', 'train_name',
            'estimated_crossing_time', 'prev_station_code',
            'next_station_code', 'runs_on_days'
        ])
        writer.writeheader()
        writer.writerows(mappings)

    print(f"  Output saved to: {OUTPUT_FILE}")


if __name__ == '__main__':
    main()
