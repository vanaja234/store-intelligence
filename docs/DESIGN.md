# DESIGN

## Architecture Overview

The system is split into two deliberately separate halves: a detection/event-emission pipeline and a Store Intelligence API. The pipeline owns raw video interpretation and emits JSONL events in the challenge schema. The API owns validation, deduplication, persistence, metric computation, anomaly detection, and health reporting. This split keeps the business analytics testable even when computer-vision dependencies are heavy or the videos are unavailable on a reviewer machine.

The API is implemented with FastAPI and SQLite. SQLite is enough for the take-home scale, supports `docker compose up` with no external database setup, and makes idempotency simple through a primary key on `event_id`. The persistence layer is intentionally small: events are stored as typed columns plus JSON metadata. This lets the scoring harness query realistic HTTP endpoints while keeping analytics functions pure and easy to unit test.

The supplied resources are now first-class inputs. The POS export for Brigade Road store `ST1008` is a Purplle line-item file rather than the simplified schema from the prompt, so the loader aggregates rows by `invoice_number` and converts each invoice into a transaction with timestamp and basket value. The Excel layout is preserved, its embedded floor-plan image is extracted, and the visible product/billing zones are encoded in `data/store_layout.json`.

The metrics module treats a visitor session as the analytics unit. Staff events are excluded before all customer metrics are computed. Conversion is correlated by store and a five-minute billing-window before a POS transaction, matching the problem statement’s rule. Re-entry events remain in the same `visitor_id` session, so funnel counts do not inflate when someone steps out and returns. Heatmap output reports visit frequency, average dwell, a 0-100 score, and a low-confidence flag when fewer than 20 sessions exist.

The detection pipeline is pragmatic. If OpenCV is available, it samples frames and uses background subtraction as a lightweight motion detector, emitting low-to-medium confidence events instead of pretending to have perfect person detection. Zone assignment comes from the Brigade Road layout JSON rather than hardcoded generic names. If OpenCV or clips are missing, it emits deterministic synthetic events. That fallback keeps the API and dashboard demonstrable, and it makes the acceptance gate robust. In a production version, I would replace this first-pass detector with YOLOv8/YOLOv9 plus ByteTrack and add a staff-uniform classifier.

## AI-Assisted Decisions

First, I used AI to decompose the challenge into acceptance-gate requirements versus scoring-improvement requirements. The advice was to avoid spending all effort on the detector if the API could fail basic tests. I agreed with that, so the repo prioritises schema validation, idempotency, metrics, funnel correctness, tests, docs, and Docker before optional model sophistication.

Second, AI suggested a PostgreSQL-backed service with background workers. I overrode that for this submission because the prompt explicitly says SQLite is fine, and `docker compose up` with no manual steps is an acceptance gate. SQLite also makes the reviewer’s local run much simpler. The code still isolates storage behind `EventStore`, so PostgreSQL can replace it later without rewriting analytics.

Third, AI suggested suppressing low-confidence detections in the pipeline. I rejected that because the statement says confidence calibration matters and low-confidence events should not be silently dropped. The pipeline therefore emits confidence values and metadata even for imperfect motion-derived detections.

## Operational Behavior

Every request is logged with a trace ID, endpoint, store identifier when available, latency, and status code. The health endpoint reports the last event timestamp per store and marks stale feeds after ten minutes. The exception handler returns structured 503 responses instead of raw stack traces. Tests are focused on edge cases from the prompt: empty stores, all-staff exclusion, zero purchases, re-entry in funnel logic, idempotent ingest, and anomaly detection.
