"""SQLite store for shipments and extracted events (used by the API and CLI).

Same database file as the news cache (.cache/portpulse.db), separate tables.
A new connection per call, so FastAPI's worker threads can share it.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from pathlib import Path

from .models import Event, Shipment

DEFAULT_DB = Path(".cache/portpulse.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS shipments (id TEXT PRIMARY KEY, body TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS events (
    key TEXT PRIMARY KEY,          -- hash of the event, so the same event is stored once
    place_code TEXT NOT NULL,
    source_url TEXT NOT NULL,
    body TEXT NOT NULL
);
"""


def event_key(ev: Event) -> str:
    return hashlib.sha256(ev.model_dump_json().encode()).hexdigest()


class Store:
    def __init__(self, path: str | Path = DEFAULT_DB):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with closing(self._conn()) as db:
            db.executescript(SCHEMA)

    def _conn(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

    # shipments
    def put_shipments(self, shipments: Iterable[Shipment]) -> int:
        rows = [(s.id, s.model_dump_json()) for s in shipments]
        with closing(self._conn()) as db, db:
            db.executemany("INSERT OR REPLACE INTO shipments VALUES (?, ?)", rows)
        return len(rows)

    def shipments(self) -> list[Shipment]:
        with closing(self._conn()) as db:
            rows = db.execute("SELECT body FROM shipments ORDER BY id").fetchall()
        return [Shipment.model_validate_json(r[0]) for r in rows]

    def get_shipment(self, shipment_id: str) -> Shipment | None:
        with closing(self._conn()) as db:
            row = db.execute("SELECT body FROM shipments WHERE id = ?", (shipment_id,)).fetchone()
        return Shipment.model_validate_json(row[0]) if row else None

    def delete_shipment(self, shipment_id: str) -> bool:
        with closing(self._conn()) as db, db:
            return db.execute("DELETE FROM shipments WHERE id = ?", (shipment_id,)).rowcount > 0

    # events
    def put_events(self, events: Iterable[Event]) -> int:
        """Store events; returns how many were new."""
        rows = [(event_key(e), e.place_code, e.source_url, e.model_dump_json()) for e in events]
        with closing(self._conn()) as db, db:
            before = db.total_changes
            db.executemany("INSERT OR IGNORE INTO events VALUES (?, ?, ?, ?)", rows)
            return db.total_changes - before

    def events(self) -> list[Event]:
        with closing(self._conn()) as db:
            rows = db.execute("SELECT body FROM events ORDER BY place_code, key").fetchall()
        return [Event.model_validate_json(r[0]) for r in rows]

    def clear_events(self) -> int:
        with closing(self._conn()) as db, db:
            return db.execute("DELETE FROM events").rowcount


def load_events_jsonl(path: str | Path) -> list[Event]:
    """One Event JSON object per line (blank lines and # comments skipped)."""
    out = []
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            out.append(Event.model_validate(json.loads(line)))
        except (json.JSONDecodeError, ValueError) as e:
            raise ValueError(f"{path}:{n}: bad event: {e}") from None
    return out
