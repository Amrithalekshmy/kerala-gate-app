

import os
import sys
import json
import sqlite3
from datetime import datetime
import pandas as pd
import numpy as np
from sklearn.ensemble import HistGradientBoostingRegressor
from sklearn.inspection import permutation_importance
from sklearn.model_selection import train_test_split
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.preprocessing import LabelEncoder
import joblib

DATA_DIR = os.path.join(os.path.dirname(__file__), '..', 'data')
DB_PATH = os.path.join(DATA_DIR, 'railway.db')
MODEL_PATH = os.path.join(os.path.dirname(__file__), 'delay_model.pkl')
ENCODER_PATH = os.path.join(os.path.dirname(__file__), 'delay_train_encoder.pkl')
REPORT_PATH = os.path.join(os.path.dirname(__file__), 'delay_model_report.txt')
META_PATH = os.path.join(os.path.dirname(__file__), 'delay_model_meta.json')
DATASET_PATH = os.path.join(DATA_DIR, 'delay_observations.csv')
DATASET_URL = ('https://raw.githubusercontent.com/Amrithalekshmy/kerala-gate-app/'
               'data/delay_observations.csv')

# Below this many real rows (or days) the model falls back to synthetic data
MIN_REAL_ROWS = 2000
MIN_REAL_DAYS = 7

FEATURE_COLS = [
    'train_number_encoded', 'day_of_week', 'month',
    'scheduled_hour', 'prev_station_delay',
    'distance_from_origin', 'is_express'
]


def download_dataset():
    if os.path.exists(DATASET_PATH):
        return
    try:
        import requests
        resp = requests.get(DATASET_URL, timeout=30)
        resp.raise_for_status()
        with open(DATASET_PATH, 'wb') as f:
            f.write(resp.content)
        print(f"Downloaded real delay dataset from {DATASET_URL}")
    except Exception as e:
        print(f"Could not download the real delay dataset ({e})")


def load_real_data():
    # Two sources: the public dataset CSV (collected by GitHub Actions)
    # and this machine's own database (collected while the app runs).
    frames = []

    download_dataset()
    if os.path.exists(DATASET_PATH):
        frames.append(pd.read_csv(DATASET_PATH, dtype={'train_number': str}))

    if os.path.exists(DB_PATH):
        conn = sqlite3.connect(DB_PATH)
        try:
            frames.append(pd.read_sql_query(
                'SELECT * FROM delay_observations', conn, dtype={'train_number': str}))
        except Exception:
            pass
        finally:
            conn.close()

    if not frames:
        return None
    df = pd.concat(frames, ignore_index=True)
    df = df.drop_duplicates(subset=['train_number', 'station_name', 'observed_date'], keep='last')
    return df[['train_number', 'station_name', 'observed_date', 'day_of_week', 'month',
               'scheduled_hour', 'prev_station_delay', 'distance_from_origin', 'delay_minutes']]


def load_training_data():
    real = load_real_data()
    if real is not None and len(real) > 0:
        n_days = real['observed_date'].nunique()
        print(f"Real observations collected: {len(real)} rows over {n_days} days")
        if len(real) >= MIN_REAL_ROWS and n_days >= MIN_REAL_DAYS:
            return real, 'real'
        print(f"  Not enough yet (need {MIN_REAL_ROWS} rows and {MIN_REAL_DAYS} days).")
    else:
        print("No real observations yet — run the app so it can collect live delays.")

    print("Falling back to SYNTHETIC data. Metrics will not reflect real accuracy.\n")
    filepath = os.path.join(DATA_DIR, 'historical_delays.csv')
    if not os.path.exists(filepath):
        return generate_synthetic_data(), 'synthetic'
    return pd.read_csv(filepath), 'synthetic'


def generate_synthetic_data():
    np.random.seed(42)
    n_samples = 10000

    train_numbers = [
        '16606', '12076', '16650', '16346', '16329', '12431',
        '12082', '16334', '16336', '16629', '16604', '12625',
        '12626', '12601', '12602', '16525', '16526', '56361',
        '56362', '66301', '66302', '66303', '66304',
    ]

    data = []
    for _ in range(n_samples):
        train_num = np.random.choice(train_numbers)
        day_of_week = np.random.randint(0, 7)
        month = np.random.randint(1, 13)
        scheduled_hour = np.random.randint(4, 24)
        distance = np.random.uniform(10, 800)

        is_express = 1 if train_num.startswith('1') or train_num.startswith('2') else 0

        base_delay = np.random.exponential(8 if is_express else 15)

        if 6 <= month <= 9:
            base_delay *= 1.5

        if 7 <= scheduled_hour <= 10 or 17 <= scheduled_hour <= 20:
            base_delay *= 1.3

        if day_of_week >= 5:
            base_delay *= 0.85

        base_delay += distance * 0.005

        prev_delay = base_delay * np.random.uniform(0.6, 1.2) + np.random.normal(0, 3)
        prev_delay = max(0, prev_delay)

        actual_delay = max(0, base_delay + np.random.normal(0, 5))

        data.append({
            'train_number': train_num,
            'day_of_week': day_of_week,
            'month': month,
            'scheduled_hour': scheduled_hour,
            'prev_station_delay': round(prev_delay, 1),
            'distance_from_origin': round(distance, 1),
            'is_express': is_express,
            'delay_minutes': round(actual_delay, 1),
        })

    df = pd.DataFrame(data)

    synthetic_path = os.path.join(DATA_DIR, 'historical_delays.csv')
    df.to_csv(synthetic_path, index=False)
    print(f"  Saved {n_samples} synthetic records to {synthetic_path}")

    return df


def split_data(df, source):
    # Real data: train on earlier days, test on the most recent ~20% of days.
    # A random split would leak same-day, same-train rows into the test set.
    if source == 'real':
        dates = sorted(df['observed_date'].unique())
        cutoff = dates[int(len(dates) * 0.8)]
        train = df[df['observed_date'] < cutoff]
        test = df[df['observed_date'] >= cutoff]
        return train, test, 'time-based (test = days from %s)' % cutoff
    train, test = train_test_split(df, test_size=0.2, random_state=42)
    return train, test, 'random 80/20'


def train_model(df, source):
    print(f"Training on {len(df)} records ({source} data)...")

    df = df.copy()
    df['train_number'] = df['train_number'].astype(str)

    if 'is_express' not in df.columns:
        df['is_express'] = df['train_number'].apply(lambda x: 1 if x[:1] in ('1', '2') else 0)
    if 'prev_station_delay' not in df.columns:
        df['prev_station_delay'] = 0

    train_encoder = LabelEncoder()
    df['train_number_encoded'] = train_encoder.fit_transform(df['train_number'])

    train_df, test_df, split_desc = split_data(df, source)
    X_train, y_train = train_df[FEATURE_COLS].fillna(0), train_df['delay_minutes']
    X_test, y_test = test_df[FEATURE_COLS].fillna(0), test_df['delay_minutes']

    # Gradient boosting with absolute error: optimises the same thing we report
    # (MAE) and isn't pulled around by the rare very late trains.
    model = HistGradientBoostingRegressor(
        loss='absolute_error',
        max_iter=300,
        random_state=42,
    )
    model.fit(X_train, y_train)

    train_preds = model.predict(X_train)
    test_preds = model.predict(X_test)

    # Baseline: "delay here = delay at the previous station".
    # The model is only worth using if it beats this.
    baseline_preds = X_test['prev_station_delay']

    metrics = {
        'train_mae': float(mean_absolute_error(y_train, train_preds)),
        'test_mae': float(mean_absolute_error(y_test, test_preds)),
        'test_rmse': float(np.sqrt(mean_squared_error(y_test, test_preds))),
        'test_r2': float(r2_score(y_test, test_preds)),
        'baseline_mae': float(mean_absolute_error(y_test, baseline_preds)),
    }

    perm = permutation_importance(model, X_test, y_test, scoring='neg_mean_absolute_error',
                                  n_repeats=5, random_state=42)
    total = sum(max(v, 0) for v in perm.importances_mean) or 1
    importances = {f: max(v, 0) / total for f, v in zip(FEATURE_COLS, perm.importances_mean)}

    print(f"  Train MAE:    {metrics['train_mae']:.1f} minutes")
    print(f"  Test MAE:     {metrics['test_mae']:.1f} minutes")
    print(f"  Baseline MAE: {metrics['baseline_mae']:.1f} minutes (prev station delay)")
    print(f"  Test RMSE:    {metrics['test_rmse']:.1f} minutes")
    print(f"  Test R2:      {metrics['test_r2']:.3f}")

    joblib.dump(model, MODEL_PATH)
    joblib.dump(train_encoder, ENCODER_PATH)
    print(f"  Model saved to: {MODEL_PATH}")

    meta = {
        'trained_at': datetime.now().strftime('%Y-%m-%d %H:%M'),
        'data_source': source,
        'data_description': (
            'Real delays logged from rappid.in live running status'
            if source == 'real' else
            'Synthetic data generated by generate_synthetic_data() — not real delays'
        ),
        'data_first_date': df['observed_date'].min() if 'observed_date' in df.columns else None,
        'data_last_date': df['observed_date'].max() if 'observed_date' in df.columns else None,
        'n_samples': int(len(df)),
        'n_trains': int(df['train_number'].nunique()),
        'split': split_desc,
        'metrics': {k: round(v, 3) for k, v in metrics.items()},
        'beats_baseline': metrics['test_mae'] < metrics['baseline_mae'],
    }
    with open(META_PATH, 'w') as f:
        json.dump(meta, f, indent=2)
    print(f"  Metadata saved to: {META_PATH}")

    write_report(meta, importances)

    return model, train_encoder, metrics


def write_report(meta, importances):
    m = meta['metrics']
    with open(REPORT_PATH, 'w', encoding='utf-8') as f:
        f.write("Kerala Railway Gate — Train Delay Prediction Model Report\n")
        f.write("=" * 60 + "\n\n")
        f.write(f"Trained at:       {meta['trained_at']}\n")
        f.write(f"Data source:      {meta['data_source'].upper()} — {meta['data_description']}\n")
        if meta['data_first_date']:
            f.write(f"Data date range:  {meta['data_first_date']} to {meta['data_last_date']}\n")
        f.write(f"Training samples: {meta['n_samples']} ({meta['n_trains']} trains)\n")
        f.write(f"Train/test split: {meta['split']}\n")
        f.write("Algorithm:        Histogram Gradient Boosting (absolute error, 300 iterations)\n\n")
        if meta['data_source'] == 'synthetic':
            f.write("WARNING: synthetic data. These metrics show the pipeline works,\n")
            f.write("not how accurate the model is on real trains.\n\n")
        f.write("Performance Metrics:\n")
        f.write(f"  Mean Absolute Error (test):  {m['test_mae']:.1f} minutes\n")
        f.write(f"  Baseline MAE (prev delay):   {m['baseline_mae']:.1f} minutes\n")
        f.write(f"  RMSE (test):                 {m['test_rmse']:.1f} minutes\n")
        f.write(f"  R-squared (test):            {m['test_r2']:.3f}\n")
        f.write(f"  Mean Absolute Error (train): {m['train_mae']:.1f} minutes\n\n")
        f.write("Feature Importance:\n")
        for feat, imp in sorted(importances.items(), key=lambda x: -x[1]):
            f.write(f"  {feat:30s} {imp:.4f}\n")
        f.write(f"\nBeats baseline: {'YES' if meta['beats_baseline'] else 'NO'}\n")
        f.write(f"Target MAE under 10 minutes: {'PASS' if m['test_mae'] < 10 else 'NEEDS IMPROVEMENT'}\n")

    print(f"  Report saved to: {REPORT_PATH}")


def main():
    print("=== Train Delay Prediction Model ===\n")
    df, source = load_training_data()
    train_model(df, source)
    print("\nDone!")


if __name__ == '__main__':
    main()
