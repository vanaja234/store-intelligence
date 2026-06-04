from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from .models import Event


SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    event_id TEXT PRIMARY KEY,
    store_id TEXT NOT NULL,
    camera_id TEXT NOT NULL,
    visitor_id TEXT NOT NULL,
    event_type TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    zone_id TEXT,
    dwell_ms INTEGER NOT NULL,
    is_staff INTEGER NOT NULL,
    confidence REAL NOT NULL,
    metadata TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_store_time ON events(store_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_events_store_visitor ON events(store_id, visitor_id);
"""


class EventStore:
    def __init__(self, db_path: str | Path = "data/events.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_db(self) -> None:
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    def insert_events(self, events: Iterable[Event]) -> tuple[int, int]:
        accepted = 0
        duplicate = 0
        with self._connect() as conn:
            for event in events:
                row = (
                    str(event.event_id),
                    event.store_id,
                    event.camera_id,
                    event.visitor_id,
                    event.event_type.value,
                    event.normalized_timestamp(),
                    event.zone_id,
                    event.dwell_ms,
                    1 if event.is_staff else 0,
                    event.confidence,
                    json.dumps(event.metadata, sort_keys=True),
                )
                cur = conn.execute(
                    """
                    INSERT OR IGNORE INTO events
                    (event_id, store_id, camera_id, visitor_id, event_type, timestamp,
                     zone_id, dwell_ms, is_staff, confidence, metadata)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    row,
                )
                if cur.rowcount:
                    accepted += 1
                else:
                    duplicate += 1
        return accepted, duplicate

    def list_events(self, store_id: str | None = None) -> list[dict[str, Any]]:
        query = "SELECT * FROM events"
        params: tuple[Any, ...] = ()
        if store_id:
            query += " WHERE store_id = ?"
            params = (store_id,)
        query += " ORDER BY timestamp ASC"
        with self._connect() as conn:
            rows = conn.execute(query, params).fetchall()
        return [self._row_to_dict(row) for row in rows]

    def last_event_by_store(self) -> dict[str, str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT store_id, MAX(timestamp) AS last_ts FROM events GROUP BY store_id"
            ).fetchall()
        return {row["store_id"]: row["last_ts"] for row in rows}

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        data = dict(row)
        data["is_staff"] = bool(data["is_staff"])
        data["metadata"] = json.loads(data["metadata"])
        return data
