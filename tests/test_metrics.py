# PROMPT: Generate edge-case tests for a retail store analytics API that computes
# unique visitors, conversion rate, dwell time, queue depth, and abandonment from
# structured CCTV events plus POS rows.
# CHANGES MADE: Tightened the fixture to include staff exclusion, billing-window
# purchase correlation, and zero-event behavior that match this implementation.

from datetime import datetime, timezone

from app.analytics import compute_funnel, compute_heatmap, compute_metrics


def event(visitor, event_type, ts, zone=None, staff=False, dwell=0, queue_depth=None):
    metadata = {}
    if queue_depth is not None:
        metadata["queue_depth"] = queue_depth
    return {
        "event_id": f"id-{visitor}-{event_type}-{ts}",
        "store_id": "STORE_BLR_002",
        "camera_id": "CAM_ENTRY_01",
        "visitor_id": visitor,
        "event_type": event_type,
        "timestamp": ts,
        "zone_id": zone,
        "dwell_ms": dwell,
        "is_staff": staff,
        "confidence": 0.8,
        "metadata": metadata,
    }


def test_metrics_exclude_staff_and_match_pos_purchase_window():
    events = [
        event("VIS_1", "ENTRY", "2026-03-03T14:00:00Z"),
        event("VIS_1", "ZONE_ENTER", "2026-03-03T14:01:00Z", "SKINCARE"),
        event("VIS_1", "ZONE_DWELL", "2026-03-03T14:01:30Z", "SKINCARE", dwell=30000),
        event("VIS_1", "BILLING_QUEUE_JOIN", "2026-03-03T14:04:30Z", "BILLING", queue_depth=5),
        event("VIS_2", "ENTRY", "2026-03-03T14:02:00Z"),
        event("VIS_STAFF", "ENTRY", "2026-03-03T14:03:00Z", staff=True),
        event("VIS_STAFF", "ZONE_DWELL", "2026-03-03T14:03:30Z", "SKINCARE", staff=True, dwell=90000),
    ]
    pos = [
        {
            "store_id": "STORE_BLR_002",
            "transaction_id": "TXN_1",
            "timestamp": "2026-03-03T14:05:00Z",
            "timestamp_dt": datetime(2026, 3, 3, 14, 5, tzinfo=timezone.utc),
            "basket_value_inr": 1000.0,
        }
    ]

    metrics = compute_metrics(events, pos)
    assert metrics["unique_visitors"] == 2
    assert metrics["conversion_rate"] == 0.5
    assert metrics["avg_dwell_ms_per_zone"]["SKINCARE"] == 30000
    assert metrics["queue_depth"] == 5


def test_metrics_count_abandonment_and_heatmap_dwell():
    events = [
        event("VIS_1", "ENTRY", "2026-03-03T14:00:00Z"),
        event("VIS_1", "BILLING_QUEUE_ABANDON", "2026-03-03T14:02:00Z", "BILLING"),
        event("VIS_2", "ENTRY", "2026-03-03T14:03:00Z"),
        event("VIS_2", "ZONE_DWELL", "2026-03-03T14:04:00Z", "SKINCARE", dwell=45000),
    ]

    assert compute_metrics(events, [])["abandonment_rate"] == 0.5
    assert compute_heatmap(events)["zones"][0]["avg_dwell_ms"] == 45000


def test_funnel_uses_session_unit_and_heatmap_flags_low_confidence():
    events = [
        event("VIS_1", "ENTRY", "2026-03-03T14:00:00Z"),
        event("VIS_1", "REENTRY", "2026-03-03T14:03:00Z"),
        event("VIS_1", "ZONE_ENTER", "2026-03-03T14:04:00Z", "MAKEUP"),
        event("VIS_1", "BILLING_QUEUE_JOIN", "2026-03-03T14:05:00Z", "BILLING", queue_depth=2),
    ]
    pos = [
        {
            "store_id": "STORE_BLR_002",
            "transaction_id": "TXN_1",
            "timestamp": "2026-03-03T14:06:00Z",
            "timestamp_dt": datetime(2026, 3, 3, 14, 6, tzinfo=timezone.utc),
            "basket_value_inr": 500.0,
        }
    ]

    funnel = compute_funnel(events, pos)
    assert [stage["count"] for stage in funnel["stages"]] == [1, 1, 1, 1]
    assert compute_heatmap(events)["data_confidence"] == "LOW"


def test_heatmap_flags_normal_confidence_for_large_sample():
    events = [
        event(f"VIS_{index}", "ZONE_ENTER", "2026-03-03T14:00:00Z", "MAKEUP")
        for index in range(20)
    ]
    heatmap = compute_heatmap(events)
    assert heatmap["data_confidence"] == "NORMAL"
    assert heatmap["zones"][0]["heat_score"] == 100.0


def test_empty_store_returns_zero_metrics():
    metrics = compute_metrics([], [])
    assert metrics["unique_visitors"] == 0
    assert metrics["conversion_rate"] == 0.0
    assert metrics["queue_depth"] == 0
