# PROMPT: Increase coverage for command-line utilities used in the Purplle
# challenge submission: replay, sample smoke, live dashboard, and detection.
# CHANGES MADE: Mocked network, sleeping, argv, and video processing so the
# tests are fast, deterministic, and safe inside Docker.

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

import pytest

from pipeline import detect, live_dashboard, replay, sample_smoke
from pipeline.emit import make_event


class FakeResponse:
    def __init__(self, body: bytes):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.body


def test_replay_posts_batches_and_skips_blank_lines(tmp_path, monkeypatch, capsys):
    event_path = tmp_path / "events.jsonl"
    rows = [
        {"event_id": "1", "event_type": "ENTRY"},
        {"event_id": "2", "event_type": "EXIT"},
        {"event_id": "3", "event_type": "ZONE_ENTER"},
    ]
    event_path.write_text(
        "\n".join([json.dumps(rows[0]), "", json.dumps(rows[1]), json.dumps(rows[2])]),
        encoding="utf-8",
    )
    batches = []
    monkeypatch.setattr(replay, "post_batch", lambda api_url, events: batches.append((api_url, list(events))))
    monkeypatch.setattr(replay.time, "sleep", lambda _: None)
    monkeypatch.setattr(
        sys,
        "argv",
        ["replay", "--events", str(event_path), "--api-url", "http://api", "--batch-size", "2", "--delay", "0"],
    )

    replay.main()

    assert [len(batch) for _, batch in batches] == [2, 1]
    assert batches[0][0] == "http://api"


def test_replay_post_batch_prints_response(monkeypatch, capsys):
    captured = {}

    def fake_urlopen(req, timeout):
        captured["url"] = req.full_url
        captured["timeout"] = timeout
        captured["body"] = json.loads(req.data.decode("utf-8"))
        return FakeResponse(b'{"accepted":1}')

    monkeypatch.setattr(replay.request, "urlopen", fake_urlopen)
    replay.post_batch("http://localhost:8000/", [{"event_id": "1"}])

    assert captured["url"] == "http://localhost:8000/events/ingest"
    assert captured["body"] == [{"event_id": "1"}]
    assert '{"accepted":1}' in capsys.readouterr().out


def test_sample_smoke_main_reads_official_resource_shapes(tmp_path, monkeypatch, capsys):
    data = tmp_path / "data"
    data.mkdir()
    (data / "sample_events.jsonl").write_text(
        json.dumps(
            {
                "event_type": "entry",
                "id_token": "ID_1",
                "store_code": "store_1076",
                "camera_id": "cam1",
                "event_timestamp": "2026-03-08T18:10:05.120000",
                "is_staff": False,
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (data / "pos_transactions.csv").write_text(
        "order_id,order_date,order_time,store_id,product_id,brand_name,total_amount\n"
        "1,10-04-2026,12:15:05,ST1008,399945,Faces Canada,302.33\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    sample_smoke.main()

    output = capsys.readouterr().out
    assert "events=1" in output
    assert "event_store_ids=['ST1076']" in output
    assert "pos_store_ids=['ST1008']" in output


def test_sample_smoke_skips_blank_lines_and_keeps_internal_rows(tmp_path, monkeypatch, capsys):
    data = tmp_path / "data"
    data.mkdir()
    (data / "sample_events.jsonl").write_text(
        "\n"
        + json.dumps(
            {
                "event_id": "11111111-1111-4111-8111-111111111111",
                "store_id": "ST1008",
                "camera_id": "CAM1",
                "visitor_id": "VIS_1",
                "event_type": "ENTRY",
                "timestamp": "2026-03-08T18:10:05Z",
                "zone_id": None,
                "dwell_ms": 0,
                "is_staff": False,
                "confidence": 0.8,
                "metadata": {},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (data / "pos_transactions.csv").write_text(
        "store_id,transaction_id,timestamp,basket_value_inr\n",
        encoding="utf-8",
    )
    monkeypatch.chdir(tmp_path)

    sample_smoke.main()

    output = capsys.readouterr().out
    assert "events=1" in output
    assert "event_store_ids=['ST1008']" in output


def test_live_dashboard_fetch_json_and_one_render_cycle(monkeypatch, capsys):
    monkeypatch.setattr(
        live_dashboard.request,
        "urlopen",
        lambda url, timeout: FakeResponse(
            b'{"unique_visitors":2,"conversion_rate":0.5,"queue_depth":3,'
            b'"abandonment_rate":0.25,"avg_dwell_ms_per_zone":{"SKINCARE":30000}}'
        ),
    )
    assert live_dashboard.fetch_json("http://api/metrics")["unique_visitors"] == 2

    monkeypatch.setattr(
        live_dashboard,
        "fetch_json",
        lambda url: {
            "unique_visitors": 2,
            "conversion_rate": 0.5,
            "queue_depth": 3,
            "abandonment_rate": 0.25,
            "avg_dwell_ms_per_zone": {"SKINCARE": 30000},
        },
    )
    monkeypatch.setattr(live_dashboard.time, "sleep", lambda _: (_ for _ in ()).throw(KeyboardInterrupt))
    monkeypatch.setattr(
        sys,
        "argv",
        ["live_dashboard", "--api-url", "http://api", "--store-id", "ST1008", "--interval", "0"],
    )

    with pytest.raises(KeyboardInterrupt):
        live_dashboard.main()

    assert "Store Intelligence Live Dashboard - ST1008" in capsys.readouterr().out


def test_detect_main_writes_synthetic_events_when_no_clips(tmp_path, monkeypatch, capsys):
    raw = tmp_path / "raw"
    raw.mkdir()
    output = tmp_path / "events.jsonl"
    layout = tmp_path / "layout.json"
    layout.write_text('{"zones":[]}', encoding="utf-8")
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "detect",
            "--input",
            str(raw),
            "--output",
            str(output),
            "--store-id",
            "ST1008",
            "--layout",
            str(layout),
        ],
    )

    detect.main()

    assert output.exists()
    assert "Wrote" in capsys.readouterr().out


def test_detect_main_processes_recursive_mp4_clips(tmp_path, monkeypatch, capsys):
    raw = tmp_path / "raw" / "Store 1"
    raw.mkdir(parents=True)
    (raw / "CAM 3 - entry.mp4").write_bytes(b"fake")
    output = tmp_path / "events.jsonl"
    layout = tmp_path / "layout.json"
    layout.write_text('{"zones":[]}', encoding="utf-8")

    def fake_motion_events_from_video(**kwargs):
        return [
            make_event(
                store_id=kwargs["store_id"],
                camera_id=kwargs["camera_id"],
                visitor_id="VIS_1",
                event_type="ENTRY",
                timestamp=datetime(2026, 4, 10, tzinfo=timezone.utc),
            )
        ]

    monkeypatch.setattr(detect, "motion_events_from_video", lambda clip, **kwargs: fake_motion_events_from_video(**kwargs))
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "detect",
            "--input",
            str(tmp_path / "raw"),
            "--output",
            str(output),
            "--store-id",
            "ST1008",
            "--layout",
            str(layout),
        ],
    )

    detect.main()

    assert json.loads(output.read_text(encoding="utf-8").splitlines()[0])["camera_id"] == "CAM_01"
    assert "Wrote 1 events" in capsys.readouterr().out
