# Store Intelligence API

This repository solves the Purplle/Apex Retail engineering challenge: process anonymised CCTV clips into structured customer-behaviour events, ingest those events, and expose live store metrics for Brigade Road store `ST1008`.

## Run In 5 Commands

```bash
git clone <https://github.com/vanaja234/store-intelligence>
cd store-intelligence
docker compose up --build -d
docker compose exec api python -m pipeline.detect --input data/raw --output data/events.jsonl --store-id ST1008
docker compose exec api python -m pipeline.replay --events data/events.jsonl --api-url http://localhost:8000
```

Then open:

- `GET http://localhost:8000/` for the browser dashboard
- `GET http://localhost:8000/health`
- `GET http://localhost:8000/Metrics`
- `GET http://localhost:8000/stores/ST1008/metrics`
- `GET http://localhost:8000/stores/ST1008/funnel`
- `GET http://localhost:8000/stores/ST1008/heatmap`
- `GET http://localhost:8000/stores/ST1008/anomalies`

## Data

Place challenge MP4 clips under `data/raw/`. The provided CCTV archive contains five files named `CAM 1.mp4` through `CAM 5.mp4`. The Brigade Road layout workbook is preserved as `data/Brigade_Road_Store_Layout.xlsx`; its embedded floor-plan image is extracted to `data/store_layout.png`, and the usable zone definitions are encoded in `data/store_layout.json`.

On Windows, after downloading the CCTV ZIP, you can extract it into the project with:

```powershell
Expand-Archive -LiteralPath "C:\Users\Vanaja J\Downloads\CCTV Footage-20260529T160731Z-3-00144614ea (1).zip" -DestinationPath "data\raw" -Force
```

The POS export `data/pos_transactions.csv` is the original Purplle line-item export for `ST1008` on 10 April 2026. The API aggregates line items by `invoice_number` into transaction-level baskets before computing conversion.

The official `data/sample_events.jsonl` uses sample store `ST1076`, while the official POS sample uses `ST1008` on a different date. The API accepts both files, but conversion for `ST1076` will remain `0.0` unless matching POS transactions are provided for that same store and time window.

## Detection Pipeline

Run:

```bash
docker compose exec api python -m pipeline.detect --input data/raw --output data/events.jsonl --store-id ST1008
```

When OpenCV is installed, the detector samples frames, applies background subtraction, and emits movement-derived `ENTRY` and `ZONE_ENTER` events with confidence derived from motion intensity. It uses the real layout JSON to assign zone labels. When videos or OpenCV are unavailable, it emits deterministic synthetic events so the API, tests, and dashboard remain demonstrable. This fallback is intentionally documented rather than hidden.

## API

`POST /events/ingest` accepts up to 500 events per request. It validates every event, stores valid rows, deduplicates by `event_id`, and returns partial-success errors for malformed rows. Metrics exclude `is_staff=true`, conversion uses the required store/time-window POS correlation, and funnel counts sessions rather than raw events.

## Live Dashboard

The web dashboard is served by the API at:

```bash
http://localhost:8000/
```

It summarizes unique visitors, conversion rate, queue depth, abandonment, funnel stages, heatmap zones, anomalies, and the latest API snapshot.

After replaying events, run:

```bash
docker compose exec api python -m pipeline.live_dashboard --api-url http://localhost:8000 --store-id ST1008
```

This terminal dashboard refreshes unique visitors, conversion rate, queue depth, abandonment, and dwell by zone.

## Deploy

For a hosted demo link, deploy this repository as a Docker web service on Render or Railway. The Dockerfile listens on the platform `PORT` environment variable when present and defaults to port `8000` locally.

After deployment, use the service root URL as the demo link:

```bash
https://<your-service-name>.onrender.com/
```

## Tests

```bash
docker compose exec api pytest
```

The tests include required prompt blocks at the top of each file and cover idempotent ingest, zero traffic, staff exclusion, re-entry/session deduplication, queue anomalies, and pipeline schema output.

Without pytest installed, you can still sanity-check the official samples:

```bash
python -m compileall app pipeline tests
python -m pipeline.sample_smoke
```
