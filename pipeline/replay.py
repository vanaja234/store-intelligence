from __future__ import annotations

import argparse
import json
import time
from pathlib import Path
from urllib import request


def post_batch(api_url: str, events: list[dict]) -> None:
    body = json.dumps(events).encode("utf-8")
    req = request.Request(
        f"{api_url.rstrip('/')}/events/ingest",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with request.urlopen(req, timeout=10) as response:  # nosec - local challenge utility
        print(response.read().decode("utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Replay JSONL events into the API.")
    parser.add_argument("--events", default="data/events.jsonl")
    parser.add_argument("--api-url", default="http://localhost:8000")
    parser.add_argument("--batch-size", type=int, default=100)
    parser.add_argument("--delay", type=float, default=0.5)
    args = parser.parse_args()

    batch: list[dict] = []
    for line in Path(args.events).read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        batch.append(json.loads(line))
        if len(batch) >= args.batch_size:
            post_batch(args.api_url, batch)
            batch.clear()
            time.sleep(args.delay)
    if batch:
        post_batch(args.api_url, batch)


if __name__ == "__main__":
    main()
