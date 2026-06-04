# PROMPT: Create anomaly tests for queue spikes and dead retail zones in a
# FastAPI-backed store intelligence service.
# CHANGES MADE: Rewrote the tests to exercise the pure anomaly function so the
# logic remains testable even when FastAPI is not installed on the host machine.

from datetime import datetime, timedelta, timezone

from app.analytics import detect_anomalies


def make_event(zone, event_type="ZONE_ENTER", minutes_ago=0, queue_depth=None):
    ts = datetime.now(timezone.utc) - timedelta(minutes=minutes_ago)
    metadata = {}
    if queue_depth is not None:
        metadata["queue_depth"] = queue_depth
    return {
        "event_id": f"{zone}-{event_type}-{minutes_ago}",
        "store_id": "STORE_BLR_002",
        "camera_id": "CAM_01",
        "visitor_id": f"VIS_{minutes_ago}",
        "event_type": event_type,
        "timestamp": ts.isoformat().replace("+00:00", "Z"),
        "zone_id": zone,
        "dwell_ms": 0,
        "is_staff": False,
        "confidence": 0.8,
        "metadata": metadata,
    }


def test_queue_spike_warns_when_depth_is_high():
    anomalies = detect_anomalies(
        [make_event("BILLING", "BILLING_QUEUE_JOIN", queue_depth=6)],
        [],
    )
    assert anomalies[0]["type"] == "BILLING_QUEUE_SPIKE"
    assert anomalies[0]["severity"] == "WARN"


def test_queue_spike_is_critical_at_peak_depth():
    anomalies = detect_anomalies(
        [make_event("BILLING", "BILLING_QUEUE_JOIN", queue_depth=8)],
        [],
    )
    assert anomalies[0]["type"] == "BILLING_QUEUE_SPIKE"
    assert anomalies[0]["severity"] == "CRITICAL"


def test_dead_zone_is_reported_after_thirty_minutes_without_visits():
    anomalies = detect_anomalies(
        [
            make_event("SKINCARE", minutes_ago=45),
            make_event("MAKEUP", minutes_ago=2),
        ],
        [],
    )
    assert any(item["type"] == "DEAD_ZONE" and item["zone_id"] == "SKINCARE" for item in anomalies)
