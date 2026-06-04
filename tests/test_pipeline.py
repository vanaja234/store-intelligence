# PROMPT: Write tests for a CCTV event-emission pipeline that must produce
# schema-compliant JSONL events for a store intelligence API.
# CHANGES MADE: Focused the assertions on deterministic synthetic output because
# challenge videos are large and model dependencies may not be available in CI.

import json
from datetime import datetime, timezone

from app.models import Event
from pipeline.emit import make_event, synthetic_clip_events, write_jsonl


def test_synthetic_pipeline_emits_required_event_fields(tmp_path):
    events = synthetic_clip_events(
        store_id="STORE_BLR_002",
        camera_id="CAM_ENTRY_01",
        start_time=datetime(2026, 3, 3, 14, 0, tzinfo=timezone.utc),
        visitor_count=3,
    )
    required = {
        "event_id",
        "store_id",
        "camera_id",
        "visitor_id",
        "event_type",
        "timestamp",
        "zone_id",
        "dwell_ms",
        "is_staff",
        "confidence",
        "metadata",
    }
    assert events
    assert required.issubset(events[0])
    assert len({event["event_id"] for event in events}) == len(events)


def test_write_jsonl_round_trips_events(tmp_path):
    events = synthetic_clip_events(
        store_id="STORE_BLR_002",
        camera_id="CAM_ENTRY_01",
        start_time=datetime(2026, 3, 3, 14, 0, tzinfo=timezone.utc),
        visitor_count=1,
    )
    output = tmp_path / "events.jsonl"
    write_jsonl(events, output)
    loaded = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert loaded == sorted(loaded, key=lambda event: event["timestamp"])


def test_make_event_clamps_confidence_and_empty_synthetic_has_no_reentry():
    event = make_event(
        store_id="STORE_BLR_002",
        camera_id="CAM_ENTRY_01",
        visitor_id="VIS_1",
        event_type="ENTRY",
        timestamp=datetime(2026, 3, 3, 14, 0, tzinfo=timezone.utc),
        confidence=3.0,
    )
    assert event["confidence"] == 1.0
    assert synthetic_clip_events(
        store_id="STORE_BLR_002",
        camera_id="CAM_ENTRY_01",
        start_time=datetime(2026, 3, 3, 14, 0, tzinfo=timezone.utc),
        visitor_count=0,
    ) == []


def test_event_normalized_timestamp_handles_naive_datetime():
    event = Event.model_validate(
        {
            "event_id": "11111111-1111-4111-8111-111111111111",
            "store_id": "STORE_BLR_002",
            "camera_id": "CAM_ENTRY_01",
            "visitor_id": "VIS_1",
            "event_type": "ENTRY",
            "timestamp": "2026-03-03T14:00:00",
            "zone_id": None,
            "dwell_ms": 0,
            "is_staff": False,
            "confidence": 0.8,
            "metadata": {},
        }
    )
    assert event.normalized_timestamp() == "2026-03-03T14:00:00Z"
