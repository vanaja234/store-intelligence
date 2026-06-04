# CHOICES

## 1. Detection Model And Tracking Choice

Options considered were YOLOv8 with ByteTrack, RT-DETR with a tracker, MediaPipe-style person detection, a VLM-based frame classifier, and a lightweight OpenCV motion baseline. AI suggested YOLOv8 plus ByteTrack as the strongest general starting point because it handles groups better than motion-only logic and has a mature ecosystem. I agree that this is the right production direction.

For this repository, I chose a two-layer approach: implement an OpenCV motion baseline now and document YOLOv8 plus ByteTrack as the intended upgrade. The reason is practical: the CCTV archive contains five MP4s but no labelled ground truth or sample assertions. A heavyweight model download would also make `docker compose up` slower and less reliable for a take-home scorer. The baseline emits honest confidence scores, uses the Brigade Road layout JSON for zone names, and does not hide uncertainty. It is not a perfect detector, but it keeps the pipeline connected to the API and leaves a clear path to improve count accuracy, staff classification, and re-identification.

## 2. Event Schema Rationale

The schema follows the problem statement exactly: UUID event ID, store and camera IDs, visitor session token, event type, timestamp, optional zone, dwell duration, staff flag, confidence, and metadata. AI suggested adding separate event-specific schemas for queue, dwell, and entry events. I decided against that for the ingest surface because the scorer will likely send a mixed held-out event set and expect one catalogue-compatible endpoint. Instead, I validate the common envelope strictly and keep event-specific data inside `metadata`.

This choice supports partial success: malformed rows can fail validation while valid rows are still stored. It also supports idempotency because all event types share `event_id` as a natural key. The metadata object carries `queue_depth`, `sku_zone`, `session_seq`, and detector-specific details such as moving pixel count without forcing schema migrations.

## 3. API Architecture Choice

Options considered were FastAPI with SQLite, FastAPI with PostgreSQL, and a Node.js service. AI suggested FastAPI because the prompt says the scoring harness has best coverage for it, and I agreed. I chose SQLite instead of PostgreSQL because the challenge values a working containerised submission with no manual steps. SQLite is enough for 5 stores and short clips, and it makes clean-machine setup reliable.

The trade-off is that SQLite is not the final answer for 40 production stores streaming continuously. At that scale, the first thing likely to break is write contention and query latency as event volume grows. The next production step would be PostgreSQL or ClickHouse, plus an event bus and incremental materialised metrics. For the take-home, the current design keeps correctness visible: analytics functions are pure, tests exercise them directly, the POS loader handles the real Purplle export, and the FastAPI layer stays thin.
