# PROMPT: Cover the updated resource adapters and detector fallback behavior
# for a Purplle store-intelligence challenge submission.
# CHANGES MADE: Kept the tests lightweight by using tiny temp CSV/JSON files
# and monkeypatching OpenCV import failure instead of loading real video.

from __future__ import annotations

import builtins
import sys
import types
from datetime import datetime, timezone

import numpy as np

from app.analytics import detect_anomalies
from app import main
from app.normalization import normalize_external_event
from app.pos import load_pos_transactions, parse_ts
from pipeline.detect import motion_events_from_video
from pipeline.emit import load_layout_zones


def test_normalizes_updated_sample_event_shapes():
    already_normalized = {"event_type": "ENTRY", "store_id": "ST1008"}
    assert normalize_external_event(already_normalized) == already_normalized

    assert normalize_external_event({"event_type": "entry", "event_timestamp": "2026-03-08T18:10:05"}) is None
    assert normalize_external_event({"event_type": "zone_entered", "event_time": "2026-03-08T18:10:05"}) is None
    assert normalize_external_event({"event_type": "queue_completed"}) is None

    entry = normalize_external_event(
        {
            "event_type": "entry",
            "id_token": "ID_1",
            "store_code": "store_1076",
            "camera_id": "cam1",
            "event_timestamp": "2026-03-08T18:10:05.120000",
            "is_face_hidden": True,
        }
    )
    assert entry["store_id"] == "ST1076"
    assert entry["event_type"] == "ENTRY"
    assert entry["confidence"] == 0.65

    exit_event_from_token = normalize_external_event(
        {
            "event_type": "exit",
            "id_token": "ID_1",
            "store_code": "store_1076",
            "event_timestamp": "2026-03-08T18:20:05.120000",
        }
    )
    assert exit_event_from_token["event_type"] == "EXIT"
    assert exit_event_from_token["metadata"]["session_seq"] == 99

    exit_event = normalize_external_event(
        {
            "event_type": "zone_exited",
            "track_id": 7,
            "store_id": "ST1076",
            "event_time": "2026-03-08T18:12:52.880000",
        }
    )
    assert exit_event["event_type"] == "ZONE_EXIT"
    assert exit_event["visitor_id"] == "TRACK_7"

    abandoned = normalize_external_event(
        {
            "queue_event_id": "a1e5c1d3-9e14-4df1-bd2c-4ab5cbf55f91",
            "event_type": "queue_abandoned",
            "track_id": 9,
            "store_id": "ST1076",
            "queue_join_ts": "2026-03-08T18:12:58.240000",
            "queue_exit_ts": "2026-03-08T18:14:02.880000",
            "wait_seconds": 65,
        }
    )
    assert abandoned["event_type"] == "BILLING_QUEUE_ABANDON"
    assert abandoned["dwell_ms"] == 65000
    assert abandoned["metadata"]["abandoned"] is True

    completed = normalize_external_event(
        {
            "event_type": "queue_completed",
            "track_id": 10,
            "store_id": "ST1076",
            "queue_join_ts": "2026-03-08T18:12:58.240000",
            "queue_served_ts": "2026-03-08T18:13:02.880000",
            "queue_position_at_join": 2,
        }
    )
    assert completed["event_type"] == "BILLING_QUEUE_JOIN"
    assert completed["metadata"]["queue_depth"] == 2

    assert normalize_external_event({"event_type": "unknown"}) is None


def test_load_pos_transactions_supports_challenge_and_sample_schemas(tmp_path):
    assert load_pos_transactions(tmp_path / "missing.csv") == []

    empty = tmp_path / "empty.csv"
    empty.write_text("", encoding="utf-8")
    assert load_pos_transactions(empty) == []

    challenge = tmp_path / "challenge.csv"
    challenge.write_text(
        "\n".join(
            [
                "store_id,transaction_id,timestamp,basket_value_inr",
                "STORE_BLR_002,TXN_1,2026-03-03T14:38:12Z,1240.00",
            ]
        ),
        encoding="utf-8",
    )
    challenge_rows = load_pos_transactions(challenge)
    assert challenge_rows[0]["basket_value_inr"] == 1240.0
    assert challenge_rows[0]["timestamp_dt"] == parse_ts("2026-03-03T14:38:12Z")

    sample = tmp_path / "sample.csv"
    sample.write_text(
        "\n".join(
            [
                "order_id,order_date,order_time,store_id,product_id,brand_name,total_amount",
                "1,10-04-2026,12:15:05,ST1008,399945,Faces Canada,302.33",
                "2,10-04-2026,12:15:05,ST1008,353621,Purplle,491.77",
            ]
        ),
        encoding="utf-8",
    )
    sample_rows = load_pos_transactions(sample)
    assert sample_rows[0]["transaction_id"] == "ST1008_10-04-2026_12:15:05"
    assert sample_rows[0]["basket_value_inr"] == 794.1
    assert sample_rows[0]["brands"] == ["Faces Canada", "Purplle"]

    purplle = tmp_path / "purplle.csv"
    purplle.write_text(
        "\n".join(
            [
                "invoice_number,order_date,order_time,store_id,NMV,dep_name",
                "INV_1,10-04-2026,12:15:05,ST1008,100.00,Skin",
                "INV_1,10-04-2026,12:15:05,ST1008,50.50,Makeup",
            ]
        ),
        encoding="utf-8",
    )
    purplle_rows = load_pos_transactions(purplle)
    assert purplle_rows[0]["transaction_id"] == "INV_1"
    assert purplle_rows[0]["basket_value_inr"] == 150.5
    assert purplle_rows[0]["departments"] == ["Makeup", "Skin"]

    unsupported = tmp_path / "unsupported.csv"
    unsupported.write_text("a,b\n1,2\n", encoding="utf-8")
    try:
        load_pos_transactions(unsupported)
    except ValueError as exc:
        assert "Unsupported POS schema" in str(exc)
    else:
        raise AssertionError("unsupported schema should raise")


def test_layout_loader_and_detector_fallback_without_opencv(tmp_path, monkeypatch):
    assert load_layout_zones(tmp_path / "missing_layout.json") == []

    layout = tmp_path / "layout.json"
    layout.write_text(
        '{"zones":[{"zone_id":"BILLING_QUEUE","label":"Billing Queue","category":"billing"}]}',
        encoding="utf-8",
    )
    assert load_layout_zones(layout)[0]["zone_id"] == "BILLING_QUEUE"

    original_import = builtins.__import__

    def fake_import(name, *args, **kwargs):
        if name == "cv2":
            raise ImportError("opencv unavailable")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", fake_import)
    events = motion_events_from_video(
        tmp_path / "missing.mp4",
        store_id="ST1008",
        camera_id="CAM_ENTRY_01",
        start_time=datetime(2026, 4, 10, 6, 40, tzinfo=timezone.utc),
        sample_every_seconds=10,
        layout_zones=load_layout_zones(layout),
    )
    assert events
    assert any(event["event_type"] == "BILLING_QUEUE_JOIN" for event in events)


def test_detector_closed_video_falls_back_to_synthetic(tmp_path, monkeypatch):
    class FakeCapture:
        def __init__(self, path):
            pass

        def isOpened(self):
            return False

    fake_cv2 = types.SimpleNamespace(
        VideoCapture=FakeCapture,
    )
    monkeypatch.setitem(sys.modules, "cv2", fake_cv2)

    events = motion_events_from_video(
        tmp_path / "closed.mp4",
        store_id="ST1008",
        camera_id="CAM_01",
        start_time=datetime(2026, 4, 10, 6, 40, tzinfo=timezone.utc),
        sample_every_seconds=10,
        layout_zones=[],
    )
    assert len(events) > 2


def test_detector_motion_branch_emits_entry_and_zone_events(tmp_path, monkeypatch):
    released = {"value": False}

    class FakeCapture:
        def __init__(self, path):
            self.reads = 0

        def isOpened(self):
            return True

        def get(self, prop):
            return 15

        def read(self):
            self.reads += 1
            if self.reads == 1:
                return True, object()
            return False, None

        def release(self):
            released["value"] = True

    class FakeSubtractor:
        def apply(self, frame):
            return np.full((400, 400), 255, dtype=np.uint8)

    fake_cv2 = types.SimpleNamespace(
        CAP_PROP_FPS=5,
        VideoCapture=FakeCapture,
        createBackgroundSubtractorMOG2=lambda history, varThreshold: FakeSubtractor(),
    )
    monkeypatch.setitem(sys.modules, "cv2", fake_cv2)

    events = motion_events_from_video(
        tmp_path / "clip.mp4",
        store_id="ST1008",
        camera_id="CAM_01",
        start_time=datetime(2026, 4, 10, 6, 40, tzinfo=timezone.utc),
        sample_every_seconds=10,
        layout_zones=[],
    )

    assert released["value"] is True
    assert [event["event_type"] for event in events] == ["ENTRY", "ZONE_ENTER"]
    assert events[0]["metadata"]["moving_pixels"] == 160000


def test_detector_opened_video_without_motion_falls_back_to_synthetic(tmp_path, monkeypatch):
    class FakeCapture:
        def __init__(self, path):
            self.reads = 0

        def isOpened(self):
            return True

        def get(self, prop):
            return 15

        def read(self):
            self.reads += 1
            if self.reads == 1:
                return True, object()
            return False, None

        def release(self):
            pass

    class FakeSubtractor:
        def apply(self, frame):
            return np.zeros((20, 20), dtype=np.uint8)

    fake_cv2 = types.SimpleNamespace(
        CAP_PROP_FPS=5,
        VideoCapture=FakeCapture,
        createBackgroundSubtractorMOG2=lambda history, varThreshold: FakeSubtractor(),
    )
    monkeypatch.setitem(sys.modules, "cv2", fake_cv2)

    events = motion_events_from_video(
        tmp_path / "quiet.mp4",
        store_id="ST1008",
        camera_id="CAM_01",
        start_time=datetime(2026, 4, 10, 6, 40, tzinfo=timezone.utc),
        sample_every_seconds=10,
        layout_zones=[],
    )

    assert len(events) > 2
    assert events[0]["event_type"] == "ENTRY"


def test_conversion_drop_and_normalized_validation_error(tmp_path, monkeypatch):
    history = {
        "event_id": "11111111-1111-4111-8111-111111111111",
        "store_id": "ST1076",
        "camera_id": "CAM1",
        "visitor_id": "VIS_1",
        "event_type": "BILLING_QUEUE_JOIN",
        "timestamp": "2026-03-07T18:13:00Z",
        "zone_id": "BILLING",
        "dwell_ms": 0,
        "is_staff": False,
        "confidence": 0.8,
        "metadata": {"queue_depth": 1},
    }
    current = {**history, "event_id": "22222222-2222-4222-8222-222222222222", "visitor_id": "VIS_2", "timestamp": "2026-03-08T18:13:00Z"}
    pos = [{"store_id": "ST1076", "timestamp": "2026-03-07T18:13:30Z", "basket_value_inr": 500.0}]
    anomalies = detect_anomalies([history, current], pos)
    assert any(item["type"] == "CONVERSION_DROP" for item in anomalies)

    class DummyRequest:
        state = types.SimpleNamespace()

    monkeypatch.setattr(main, "store", main.EventStore(tmp_path / "events.db"))
    response = main.ingest_events(
        [{"event_type": "entry", "id_token": "ID_1", "event_timestamp": "not-a-date"}],
        DummyRequest(),
    )
    assert response.accepted == 0
    assert response.rejected == 1
