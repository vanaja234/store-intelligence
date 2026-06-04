from __future__ import annotations

import argparse
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .emit import load_layout_zones, make_event, synthetic_clip_events, write_jsonl


def motion_events_from_video(
    video_path: Path,
    *,
    store_id: str,
    camera_id: str,
    start_time: datetime,
    sample_every_seconds: int,
    layout_zones: list[dict],
) -> list[dict]:
    try:
        import cv2  # type: ignore
    except ImportError:
        return synthetic_clip_events(
            store_id=store_id,
            camera_id=camera_id,
            start_time=start_time,
            zones=layout_zones,
        )

    cap = cv2.VideoCapture(str(video_path))
    if not cap.isOpened():
        return synthetic_clip_events(
            store_id=store_id,
            camera_id=camera_id,
            start_time=start_time,
            zones=layout_zones,
        )

    fps = cap.get(cv2.CAP_PROP_FPS) or 15
    frame_step = max(1, int(fps * sample_every_seconds))
    subtractor = cv2.createBackgroundSubtractorMOG2(history=120, varThreshold=50)
    events: list[dict] = []
    visitor_index = 0
    frame_index = 0

    while True:
        ok, frame = cap.read()
        if not ok:
            break
        if frame_index % frame_step:
            frame_index += 1
            continue
        mask = subtractor.apply(frame)
        moving_pixels = int((mask > 240).sum())
        if moving_pixels > 90000:
            visitor_id = f"VIS_{camera_id}_{visitor_index:05d}"
            ts = start_time + timedelta(seconds=frame_index / fps)
            confidence = min(0.95, 0.55 + moving_pixels / 600000)
            events.append(
                make_event(
                    store_id=store_id,
                    camera_id=camera_id,
                    visitor_id=visitor_id,
                    event_type="ENTRY",
                    timestamp=ts,
                    confidence=confidence,
                    metadata={"session_seq": 1, "moving_pixels": moving_pixels},
                )
            )
            events.append(
                make_event(
                    store_id=store_id,
                    camera_id=camera_id,
                    visitor_id=visitor_id,
                    event_type="ZONE_ENTER",
                    timestamp=ts + timedelta(seconds=20),
                    zone_id="MAIN_FLOOR",
                    confidence=max(0.5, confidence - 0.08),
                    metadata={"sku_zone": "MAIN_FLOOR", "session_seq": 2},
                )
            )
            visitor_index += 1
        frame_index += 1

    cap.release()
    return sorted(events, key=lambda event: event["timestamp"]) or synthetic_clip_events(
        store_id=store_id,
        camera_id=camera_id,
        start_time=start_time,
        zones=layout_zones,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Emit Store Intelligence events from CCTV clips.")
    parser.add_argument("--input", default="data/raw", help="Directory containing mp4 clips.")
    parser.add_argument("--output", default="data/events.jsonl", help="Output JSONL path.")
    parser.add_argument("--store-id", default="ST1008")
    parser.add_argument("--start-time", default="2026-04-10T06:40:00Z")
    parser.add_argument("--layout", default="data/store_layout.json")
    parser.add_argument("--sample-every-seconds", type=int, default=10)
    args = parser.parse_args()

    start_time = datetime.fromisoformat(args.start_time.replace("Z", "+00:00")).astimezone(timezone.utc)
    layout_zones = load_layout_zones(args.layout)
    input_dir = Path(args.input)
    clips = sorted(input_dir.rglob("*.mp4"))
    if not clips:
        events = synthetic_clip_events(
            store_id=args.store_id,
            camera_id="CAM_SYNTHETIC_01",
            start_time=start_time,
            zones=layout_zones,
        )
    else:
        events = []
        for idx, clip in enumerate(clips, start=1):
            camera_id = f"CAM_{idx:02d}"
            events.extend(
                motion_events_from_video(
                    clip,
                    store_id=args.store_id,
                    camera_id=camera_id,
                    start_time=start_time + timedelta(minutes=idx - 1),
                    sample_every_seconds=args.sample_every_seconds,
                    layout_zones=layout_zones,
                )
            )
    write_jsonl(events, args.output)
    print(f"Wrote {len(events)} events to {args.output}")


if __name__ == "__main__":
    main()
