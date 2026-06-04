# PROMPT: Generate storage tests for idempotent event ingestion using event_id
# as a natural key.
# CHANGES MADE: Kept the test small and direct: insert the same validated event
# twice and assert accepted/duplicate counts plus persisted row count.

from app.models import Event
from app.storage import EventStore


def test_event_store_is_idempotent_by_event_id(tmp_path):
    store = EventStore(tmp_path / "events.db")
    payload = {
        "event_id": "11111111-1111-4111-8111-111111111111",
        "store_id": "STORE_BLR_002",
        "camera_id": "CAM_ENTRY_01",
        "visitor_id": "VIS_1",
        "event_type": "ENTRY",
        "timestamp": "2026-03-03T14:00:00Z",
        "zone_id": None,
        "dwell_ms": 0,
        "is_staff": False,
        "confidence": 0.9,
        "metadata": {"session_seq": 1},
    }
    event = Event.model_validate(payload)
    assert store.insert_events([event]) == (1, 0)
    assert store.insert_events([event]) == (0, 1)
    assert len(store.list_events("STORE_BLR_002")) == 1
