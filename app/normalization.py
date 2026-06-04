from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any


def _store_id(raw: dict[str, Any]) -> str:
    value = raw.get("store_id") or raw.get("store_code") or "UNKNOWN_STORE"
    if isinstance(value, str) and value.lower().startswith("store_"):
        suffix = value.split("_", 1)[1]
        if suffix:
            return f"ST{suffix}"
    return str(value)


def _iso_utc(value: str) -> str:
    ts = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def normalize_external_event(raw: dict[str, Any]) -> dict[str, Any] | None:
    """Adapt official sample_events.jsonl rows into the internal challenge schema."""
    event_type = raw.get("event_type")
    if event_type in {"ENTRY", "EXIT", "ZONE_ENTER", "ZONE_EXIT", "ZONE_DWELL"}:
        return raw

    if event_type in {"entry", "exit"}:
        token = raw.get("id_token")
        timestamp = raw.get("event_timestamp")
        if not token or not timestamp:
            return None
        normalized_type = "ENTRY" if event_type == "entry" else "EXIT"
        return {
            "event_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{token}:{event_type}:{timestamp}")),
            "store_id": _store_id(raw),
            "camera_id": raw.get("camera_id") or "UNKNOWN_CAMERA",
            "visitor_id": token,
            "event_type": normalized_type,
            "timestamp": _iso_utc(timestamp),
            "zone_id": None,
            "dwell_ms": 0,
            "is_staff": bool(raw.get("is_staff", False)),
            "confidence": 0.65 if raw.get("is_face_hidden") else 0.82,
            "metadata": {
                "gender": raw.get("gender_pred"),
                "age": raw.get("age_pred"),
                "age_bucket": raw.get("age_bucket"),
                "group_id": raw.get("group_id"),
                "group_size": raw.get("group_size"),
                "source_schema": "sample_events",
                "session_seq": 1 if normalized_type == "ENTRY" else 99,
            },
        }

    if event_type in {"zone_entered", "zone_exited"}:
        track_id = raw.get("track_id")
        timestamp = raw.get("event_time")
        if track_id is None or not timestamp:
            return None
        normalized_type = "ZONE_ENTER" if event_type == "zone_entered" else "ZONE_EXIT"
        return {
            "event_id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"{track_id}:{event_type}:{timestamp}")),
            "store_id": _store_id(raw),
            "camera_id": raw.get("camera_id") or "UNKNOWN_CAMERA",
            "visitor_id": f"TRACK_{track_id}",
            "event_type": normalized_type,
            "timestamp": _iso_utc(timestamp),
            "zone_id": raw.get("zone_id"),
            "dwell_ms": 0,
            "is_staff": bool(raw.get("is_staff", False)),
            "confidence": 0.78,
            "metadata": {
                "sku_zone": raw.get("zone_name"),
                "zone_type": raw.get("zone_type"),
                "is_revenue_zone": raw.get("is_revenue_zone"),
                "hotspot": {"x": raw.get("zone_hotspot_x"), "y": raw.get("zone_hotspot_y")},
                "gender": raw.get("gender"),
                "age": raw.get("age"),
                "age_bucket": raw.get("age_bucket"),
                "source_schema": "sample_events",
                "session_seq": 2 if normalized_type == "ZONE_ENTER" else 3,
            },
        }

    if event_type in {"queue_completed", "queue_abandoned"}:
        event_id = raw.get("queue_event_id") or str(uuid.uuid4())
        join_ts = raw.get("queue_join_ts")
        exit_ts = raw.get("queue_exit_ts") or join_ts
        if not join_ts:
            return None
        abandoned = event_type == "queue_abandoned" or bool(raw.get("abandoned"))
        return {
            "event_id": event_id,
            "store_id": _store_id(raw),
            "camera_id": raw.get("camera_id") or "UNKNOWN_CAMERA",
            "visitor_id": f"TRACK_{raw.get('track_id')}",
            "event_type": "BILLING_QUEUE_ABANDON" if abandoned else "BILLING_QUEUE_JOIN",
            "timestamp": _iso_utc(exit_ts if abandoned else join_ts),
            "zone_id": raw.get("zone_id"),
            "dwell_ms": int(float(raw.get("wait_seconds") or 0) * 1000),
            "is_staff": bool(raw.get("is_staff", False)),
            "confidence": 0.8,
            "metadata": {
                "queue_depth": raw.get("queue_position_at_join"),
                "queue_join_ts": join_ts,
                "queue_served_ts": raw.get("queue_served_ts"),
                "queue_exit_ts": raw.get("queue_exit_ts"),
                "wait_seconds": raw.get("wait_seconds"),
                "sku_zone": raw.get("zone_name"),
                "zone_type": raw.get("zone_type"),
                "abandoned": abandoned,
                "source_schema": "sample_events",
                "session_seq": 4,
            },
        }

    return None
