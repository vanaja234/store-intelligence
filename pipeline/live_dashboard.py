from __future__ import annotations

import argparse
import json
import time
from urllib import request


def fetch_json(url: str) -> dict:
    with request.urlopen(url, timeout=5) as response:  # nosec - local challenge utility
        return json.loads(response.read().decode("utf-8"))


def main() -> None:
    parser = argparse.ArgumentParser(description="Terminal dashboard for live store metrics.")
    parser.add_argument("--api-url", default="http://localhost:8000")
    parser.add_argument("--store-id", default="ST1008")
    parser.add_argument("--interval", type=float, default=2.0)
    args = parser.parse_args()

    while True:
        metrics = fetch_json(f"{args.api_url.rstrip('/')}/stores/{args.store_id}/metrics")
        print("\033[2J\033[H", end="")
        print(f"Store Intelligence Live Dashboard - {args.store_id}")
        print("=" * 56)
        print(f"Unique visitors : {metrics['unique_visitors']}")
        print(f"Conversion rate : {metrics['conversion_rate']:.2%}")
        print(f"Queue depth     : {metrics['queue_depth']}")
        print(f"Abandonment     : {metrics['abandonment_rate']:.2%}")
        print("Dwell by zone   :", metrics["avg_dwell_ms_per_zone"])
        time.sleep(args.interval)


if __name__ == "__main__":
    main()
