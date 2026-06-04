from __future__ import annotations

import json
from pathlib import Path

from app.analytics import compute_funnel, compute_heatmap, compute_metrics
from app.normalization import normalize_external_event
from app.pos import load_pos_transactions


def main() -> None:
    event_path = Path("data/sample_events.jsonl")
    pos_path = Path("data/pos_transactions.csv")

    events = []
    for line in event_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        raw = json.loads(line)
        normalized = normalize_external_event(raw) or raw
        events.append(normalized)

    pos_rows = load_pos_transactions(pos_path)
    print(f"events={len(events)}")
    print(f"event_store_ids={sorted({event['store_id'] for event in events})}")
    print(f"pos_store_ids={sorted({row['store_id'] for row in pos_rows})}")
    print(f"metrics={compute_metrics(events, pos_rows)}")
    print(f"funnel={compute_funnel(events, pos_rows)}")
    print(f"heatmap={compute_heatmap(events)}")


if __name__ == "__main__":
    main()
