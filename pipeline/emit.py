from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


def make_event(
    *,
    store_id: str,
    camera_id: str,
    visitor_id: str,
    event_type: str,
    timestamp: datetime,
    zone_id: str | None = None,
    dwell_ms: int = 0,
    is_staff: bool = False,
    confidence: float = 0.75,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "event_id": str(uuid.uuid4()),
        "store_id": store_id,
        "camera_id": camera_id,
        "visitor_id": visitor_id,
        "event_type": event_type,
        "timestamp": timestamp.astimezone(timezone.utc).isoformat().replace("+00:00", "Z"),
        "zone_id": zone_id,
        "dwell_ms": dwell_ms,
        "is_staff": is_staff,
        "confidence": round(max(0.0, min(1.0, confidence)), 3),
        "metadata": metadata or {},
    }


def write_jsonl(events: list[dict[str, Any]], output_path: str | Path) -> None:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for event in events:
            handle.write(json.dumps(event, sort_keys=True) + "\n")


def load_layout_zones(layout_path: str | Path = "data/store_layout.json") -> list[dict[str, Any]]:
    path = Path(layout_path)
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    return list(data.get("zones", []))


def synthetic_clip_events(
    *,
    store_id: str,
    camera_id: str,
    start_time: datetime,
    visitor_count: int = 12,
    zones: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    events: list[dict[str, Any]] = []
    layout_zones = zones or load_layout_zones()
    candidate_zones = [
        zone
        for zone in layout_zones
        if zone.get("category") not in {"entry", "floor"}
    ]
    if not candidate_zones:
        candidate_zones = [
            {"zone_id": "SKINCARE", "label": "Skincare", "category": "skin"},
            {"zone_id": "MAKEUP", "label": "Makeup", "category": "makeup"},
            {"zone_id": "BILLING_QUEUE", "label": "Billing Queue", "category": "billing"},
        ]
    billing_zones = [zone for zone in candidate_zones if zone.get("category") == "billing"]
    for index in range(visitor_count):
        visitor_id = f"VIS_{camera_id}_{index:04d}"
        base = start_time + timedelta(seconds=index * 55)
        is_staff = index % 7 == 0
        events.append(
            make_event(
                store_id=store_id,
                camera_id=camera_id,
                visitor_id=visitor_id,
                event_type="ENTRY",
                timestamp=base,
                is_staff=is_staff,
                confidence=0.82,
                metadata={"session_seq": 1},
            )
        )
        if billing_zones and index % 4 == 3:
            zone_info = billing_zones[(index // 4) % len(billing_zones)]
        else:
            zone_info = candidate_zones[index % len(candidate_zones)]
        zone = zone_info["zone_id"]
        events.append(
            make_event(
                store_id=store_id,
                camera_id=camera_id,
                visitor_id=visitor_id,
                event_type="ZONE_ENTER",
                timestamp=base + timedelta(seconds=20),
                zone_id=zone,
                is_staff=is_staff,
                confidence=0.76,
                metadata={"sku_zone": zone_info.get("label", zone), "session_seq": 2},
            )
        )
        if not is_staff:
            events.append(
                make_event(
                    store_id=store_id,
                    camera_id=camera_id,
                    visitor_id=visitor_id,
                    event_type="ZONE_DWELL",
                    timestamp=base + timedelta(seconds=50),
                    zone_id=zone,
                    dwell_ms=30000 + (index % 4) * 10000,
                    confidence=0.71,
                    metadata={"sku_zone": zone_info.get("label", zone), "session_seq": 3},
                )
            )
        if zone_info.get("category") == "billing" and not is_staff:
            events.append(
                make_event(
                    store_id=store_id,
                    camera_id=camera_id,
                    visitor_id=visitor_id,
                    event_type="BILLING_QUEUE_JOIN",
                    timestamp=base + timedelta(seconds=90),
                    zone_id=zone,
                    confidence=0.73,
                    metadata={"queue_depth": 1 + (index % 6), "session_seq": 4},
                )
            )
        elif billing_zones and index % 5 == 2 and not is_staff:
            billing_zone = billing_zones[(index // 5) % len(billing_zones)]
            events.append(
                make_event(
                    store_id=store_id,
                    camera_id=camera_id,
                    visitor_id=visitor_id,
                    event_type="BILLING_QUEUE_JOIN",
                    timestamp=base + timedelta(seconds=100),
                    zone_id=billing_zone["zone_id"],
                    confidence=0.7,
                    metadata={"queue_depth": 1 + (index % 5), "session_seq": 4},
                )
            )
        events.append(
            make_event(
                store_id=store_id,
                camera_id=camera_id,
                visitor_id=visitor_id,
                event_type="EXIT",
                timestamp=base + timedelta(minutes=4),
                is_staff=is_staff,
                confidence=0.8,
                metadata={"session_seq": 5},
            )
        )
    if visitor_count:
        events.append(
            make_event(
                store_id=store_id,
                camera_id=camera_id,
                visitor_id=f"VIS_{camera_id}_0001",
                event_type="REENTRY",
                timestamp=start_time + timedelta(minutes=16),
                confidence=0.66,
                metadata={"session_seq": 6, "reason": "appearance/trajectory match"},
            )
        )
    return sorted(events, key=lambda event: event["timestamp"])
