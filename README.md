# Kerala train delays: open dataset

Real, station-by-station delays of trains running through Kerala, collected
automatically every 3 hours since **20 Dec 2026**. It's the training data for the
delay model in [Kerala Gate Watch](https://github.com/Amrithalekshmy/kerala-gate-app).

**Download:** [`delay_observations.csv`](https://raw.githubusercontent.com/Amrithalekshmy/kerala-gate-app/data/delay_observations.csv)

## How it's collected
A [GitHub Action](https://github.com/Amrithalekshmy/kerala-gate-app/blob/main/.github/workflows/collect-delays.yml)
fetches the live running status of ~315 trains (from rappid.in) every 3 hours.
For each train, it saves the delay at every station the train has **already passed**.
Stations ahead of the train are skipped, because their times are only projections.

One row = one train at one station on one day. A later fetch updates the row.

## Columns
| Column | Meaning |
|---|---|
| `train_number` | Indian Railways train number |
| `station_name` | Station name as given by the source |
| `observed_date` | Date the delay was recorded (IST) |
| `day_of_week` | 0 = Monday … 6 = Sunday |
| `month` | 1–12 |
| `scheduled_time` / `actual_time` | Scheduled and actual time at the station (HH:MM) |
| `scheduled_hour` | Hour of `scheduled_time` |
| `prev_station_delay` | Delay at the previous station, in minutes |
| `distance_from_origin` | Distance from the train's starting station, in km |
| `delay_minutes` | Delay at this station, in minutes |
| `fetched_at` | When this row was last updated (IST) |
| `source` | Where the data came from |

## Limitations
- Stations come from the whole route, including outside Kerala.
- For trains whose journey crosses midnight, `observed_date` is the date of the fetch, not the start date of the journey.
- Gaps happen when the source API is down.

## License and source
Delay data is derived from the public running status served by rappid.in, and is
provided as-is, without warranty. Please credit "Kerala Gate Watch" if you use it.
