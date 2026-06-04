# PROMPT: Add tests that exercise the FastAPI ingest surface and the official
# updated Purplle sample input formats so coverage satisfies the challenge gate.
# CHANGES MADE: Used temporary SQLite/POS files and direct sample-shaped payloads
# so tests are deterministic and do not depend on downloaded CCTV clips.

from __future__ import annotations

from fastapi.testclient import TestClient

from app import main
from app.storage import EventStore


def write_pos(path):
    path.write_text(
        "\n".join(
            [
                "store_id,transaction_id,timestamp,basket_value_inr",
                "ST1076,TXN_1,2026-03-08T18:13:20Z,999.00",
            ]
        ),
        encoding="utf-8",
    )


def sample_payload():
    return [
        {
            "event_type": "entry",
            "id_token": "ID_60002",
            "store_code": "store_1076",
            "camera_id": "cam1",
            "event_timestamp": "2026-03-08T18:10:22.480000",
            "is_staff": False,
            "gender_pred": "M",
            "age_pred": 31,
            "age_bucket": "25-34",
            "is_face_hidden": False,
            "group_id": "G_10",
            "group_size": 2,
        },
        {
            "event_type": "zone_entered",
            "track_id": 102,
            "store_id": "ST1076",
            "camera_id": "CAM3",
            "zone_id": "PURPLLE_MUM_1076_Z02",
            "zone_name": "Center Display",
            "zone_type": "DISPLAY",
            "is_revenue_zone": "Yes",
            "event_time": "2026-03-08T18:11:02.160000",
        },
        {
            "queue_event_id": "cfd8e3c5-7aa0-4ea3-9b59-692d50da8308",
            "event_type": "queue_completed",
            "track_id": 102,
            "store_id": "ST1076",
            "camera_id": "PURPLLE_MUM_1076_CAM6",
            "zone_id": "PURPLLE_MUM_1076_Z_BILLING_01",
            "zone_name": "Billing Counter Queue",
            "zone_type": "BILLING",
            "queue_join_ts": "2026-03-08T18:13:05.080000",
            "queue_served_ts": "2026-03-08T18:13:13.240000",
            "queue_exit_ts": "2026-03-08T18:15:31.840000",
            "wait_seconds": 8,
            "queue_position_at_join": 2,
            "abandoned": False,
        },
        {"event_type": "broken"},
    ]


def test_api_accepts_official_sample_events_and_serves_required_endpoints(tmp_path, monkeypatch):
    db_path = tmp_path / "events.db"
    pos_path = tmp_path / "pos.csv"
    write_pos(pos_path)
    monkeypatch.setattr(main, "store", EventStore(db_path))
    monkeypatch.setattr(main, "POS_PATH", str(pos_path))
    monkeypatch.setattr(main, "DEFAULT_STORE_ID", "ST1076")

    client = TestClient(main.app)
    response = client.post("/events/ingest", json=sample_payload())
    assert response.status_code == 200
    body = response.json()
    assert body["accepted"] == 3
    assert body["duplicate"] == 0
    assert body["rejected"] == 1

    duplicate = client.post("/events/ingest", json=sample_payload()[:3])
    assert duplicate.json()["duplicate"] == 3

    assert client.get("/stores/ST1076/metrics").json()["unique_visitors"] == 2
    assert client.get("/stores/ST1076/funnel").json()["stages"][0]["count"] == 2
    assert client.get("/stores/ST1076/heatmap").json()["data_confidence"] == "LOW"
    assert client.get("/stores/ST1076/anomalies").status_code == 200
    assert client.get("/Metrics").status_code == 200
    assert client.get("/health").json()["stores"]["ST1076"]["last_event_timestamp"]


def test_dashboard_and_layout_asset_are_served():
    client = TestClient(main.app)
    dashboard = client.get("/")
    assert dashboard.status_code == 200
    assert "Store Intelligence Dashboard" in dashboard.text
    assert "/stores/${storeId}/metrics" in dashboard.text

    layout = client.get("/assets/store-layout.png")
    assert layout.status_code == 200
    assert layout.headers["content-type"] == "image/png"


def test_ingest_batch_limit_returns_structured_error(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "store", EventStore(tmp_path / "events.db"))
    client = TestClient(main.app)
    response = client.post("/events/ingest", json=[{"event_type": "entry"}] * 501)
    assert response.status_code == 200
    assert response.json()["rejected"] == 501
    assert response.json()["errors"][0]["error"] == "batch limit is 500 events"
