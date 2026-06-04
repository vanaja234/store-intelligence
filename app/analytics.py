from __future__ import annotations

from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import Any

from .pos import parse_ts


BILLING_ZONES = {"BILLING", "BILLING_COUNTER", "CHECKOUT", "POS"}


def _customer_events(events: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [event for event in events if not event["is_staff"]]


def _sessions(events: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    sessions: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for event in _customer_events(events):
        sessions[event["visitor_id"]].append(event)
    return sessions


def _billing_window_sessions(events: list[dict[str, Any]], tx_time: datetime) -> set[str]:
    start = tx_time - timedelta(minutes=5)
    visitors: set[str] = set()
    for event in _customer_events(events):
        ts = parse_ts(event["timestamp"])
        zone = (event.get("zone_id") or "").upper()
        if start <= ts <= tx_time and (
            "BILLING" in zone or event["event_type"] == "BILLING_QUEUE_JOIN"
        ):
            visitors.add(event["visitor_id"])
    return visitors


def converted_visitors(events: list[dict[str, Any]], pos_rows: list[dict[str, Any]]) -> set[str]:
    converted: set[str] = set()
    store_ids = {event["store_id"] for event in events}
    for row in pos_rows:
        if row.get("store_id") not in store_ids:
            continue
        tx_time = row.get("timestamp_dt") or parse_ts(row["timestamp"])
        converted.update(_billing_window_sessions(events, tx_time))
    return converted


def compute_metrics(events: list[dict[str, Any]], pos_rows: list[dict[str, Any]]) -> dict[str, Any]:
    sessions = _sessions(events)
    unique_visitors = len(sessions)
    converted = converted_visitors(events, pos_rows)

    dwell_totals: dict[str, list[int]] = defaultdict(list)
    queue_depths: list[int] = []
    abandon_sessions: set[str] = set()
    for event in _customer_events(events):
        if event["event_type"] == "ZONE_DWELL" and event.get("zone_id"):
            dwell_totals[event["zone_id"]].append(event["dwell_ms"])
        if event["event_type"] == "BILLING_QUEUE_JOIN":
            depth = event.get("metadata", {}).get("queue_depth")
            if isinstance(depth, int):
                queue_depths.append(depth)
        if event["event_type"] == "BILLING_QUEUE_ABANDON":
            abandon_sessions.add(event["visitor_id"])

    avg_dwell = {
        zone: round(sum(values) / len(values), 2)
        for zone, values in sorted(dwell_totals.items())
        if values
    }
    return {
        "unique_visitors": unique_visitors,
        "conversion_rate": round(len(converted) / unique_visitors, 4) if unique_visitors else 0.0,
        "avg_dwell_ms_per_zone": avg_dwell,
        "queue_depth": queue_depths[-1] if queue_depths else 0,
        "abandonment_rate": round(len(abandon_sessions) / unique_visitors, 4) if unique_visitors else 0.0,
    }


def compute_funnel(events: list[dict[str, Any]], pos_rows: list[dict[str, Any]]) -> dict[str, Any]:
    sessions = _sessions(events)
    entry = set(sessions)
    zone_visit = {
        visitor
        for visitor, visitor_events in sessions.items()
        if any(event["event_type"] in {"ZONE_ENTER", "ZONE_DWELL"} for event in visitor_events)
    }
    billing_queue = {
        visitor
        for visitor, visitor_events in sessions.items()
        if any(event["event_type"] == "BILLING_QUEUE_JOIN" for event in visitor_events)
    }
    purchase = converted_visitors(events, pos_rows)
    stages = [
        ("entry", entry),
        ("zone_visit", zone_visit),
        ("billing_queue", billing_queue),
        ("purchase", purchase),
    ]
    result = []
    previous_count = None
    for name, visitors in stages:
        count = len(visitors)
        drop_off = 0.0 if previous_count in (None, 0) else round(1 - (count / previous_count), 4)
        result.append({"stage": name, "count": count, "drop_off_pct": round(drop_off * 100, 2)})
        previous_count = count
    return {"unit": "session", "stages": result}


def compute_heatmap(events: list[dict[str, Any]]) -> dict[str, Any]:
    sessions = _sessions(events)
    zone_visits: dict[str, set[str]] = defaultdict(set)
    dwell: dict[str, list[int]] = defaultdict(list)
    for event in _customer_events(events):
        zone = event.get("zone_id")
        if not zone:
            continue
        if event["event_type"] in {"ZONE_ENTER", "ZONE_DWELL"}:
            zone_visits[zone].add(event["visitor_id"])
        if event["event_type"] == "ZONE_DWELL":
            dwell[zone].append(event["dwell_ms"])
    max_visits = max((len(visitors) for visitors in zone_visits.values()), default=1)
    zones = []
    for zone in sorted(zone_visits):
        visits = len(zone_visits[zone])
        zones.append(
            {
                "zone_id": zone,
                "visit_frequency": visits,
                "avg_dwell_ms": round(sum(dwell[zone]) / len(dwell[zone]), 2) if dwell[zone] else 0,
                "heat_score": round((visits / max_visits) * 100, 2),
            }
        )
    return {
        "data_confidence": "LOW" if len(sessions) < 20 else "NORMAL",
        "zones": zones,
    }


def _event_day(event: dict[str, Any]) -> str:
    return parse_ts(event["timestamp"]).date().isoformat()


def detect_anomalies(events: list[dict[str, Any]], pos_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    event_times = [parse_ts(event["timestamp"]) for event in events]
    now = max(event_times, default=datetime.now(timezone.utc))
    anomalies: list[dict[str, Any]] = []
    metrics = compute_metrics(events, pos_rows)
    if metrics["queue_depth"] >= 8:
        anomalies.append(
            {
                "type": "BILLING_QUEUE_SPIKE",
                "severity": "CRITICAL",
                "suggested_action": "Open another billing counter immediately.",
            }
        )
    elif metrics["queue_depth"] >= 5:
        anomalies.append(
            {
                "type": "BILLING_QUEUE_SPIKE",
                "severity": "WARN",
                "suggested_action": "Ask floor staff to monitor checkout wait time.",
            }
        )

    current_day = now.date().isoformat()
    current_events = [event for event in events if _event_day(event) == current_day]
    history_events = [event for event in events if _event_day(event) != current_day]
    if current_events and history_events:
        current_rate = compute_metrics(current_events, pos_rows)["conversion_rate"]
        history_rate = compute_metrics(history_events, pos_rows)["conversion_rate"]
        if history_rate > 0 and current_rate < history_rate * 0.7:
            anomalies.append(
                {
                    "type": "CONVERSION_DROP",
                    "severity": "WARN" if current_rate >= history_rate * 0.5 else "CRITICAL",
                    "suggested_action": "Review staffing, queue wait time, and POS availability.",
                    "current_conversion_rate": current_rate,
                    "baseline_conversion_rate": history_rate,
                }
            )

    recent_cutoff = now - timedelta(minutes=30)
    zones_with_recent_visits = {
        event["zone_id"]
        for event in _customer_events(events)
        if event.get("zone_id")
        and event["event_type"] in {"ZONE_ENTER", "ZONE_DWELL"}
        and parse_ts(event["timestamp"]) >= recent_cutoff
    }
    known_zones = {
        event["zone_id"]
        for event in _customer_events(events)
        if event.get("zone_id") and event["event_type"] in {"ZONE_ENTER", "ZONE_DWELL"}
    }
    for zone in sorted(known_zones - zones_with_recent_visits):
        anomalies.append(
            {
                "type": "DEAD_ZONE",
                "severity": "INFO",
                "zone_id": zone,
                "suggested_action": f"Check merchandising or camera coverage for {zone}.",
            }
        )
    return anomalies
