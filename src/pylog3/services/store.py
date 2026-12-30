# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
"""SQLite storage: one row per recording, one per reading.

The tables and the code call a recording an event. Version 0.1.3 and older showed
it as a "cal event", and their databases still have to open, so the names stay.

The file sits beside PyLog3.exe and may be copied, synced or on a USB stick, so
it uses the default rollback journal: between commits it is one complete file.
Transactions are kept short because readers and the writer block each other.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from pylog3.core import units

VERSION = 1
SCHEMA = """
BEGIN IMMEDIATE;
CREATE TABLE IF NOT EXISTS cal_event (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    operator TEXT NOT NULL,
    notes TEXT NOT NULL,
    started TEXT NOT NULL,
    model TEXT NOT NULL,
    serial TEXT NOT NULL,
    firmware TEXT NOT NULL,
    range TEXT NOT NULL,
    sensor_type TEXT NOT NULL,
    simulated INTEGER NOT NULL,
    device_unit TEXT NOT NULL,
    app_version TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sample (
    event_id INTEGER NOT NULL REFERENCES cal_event(id),
    seq INTEGER NOT NULL,           -- 1, 2, 3... within the event
    timestamp TEXT NOT NULL,        -- ISO 8601 with UTC offset
    elapsed_s REAL NOT NULL,        -- since the event's first reading
    raw_psi REAL,                   -- before tare; NULL when a poll failed
    tare_psi REAL NOT NULL,
    unit TEXT NOT NULL,             -- unit shown to the user at the time
    source TEXT NOT NULL,
    status TEXT NOT NULL,
    PRIMARY KEY (event_id, seq)
) WITHOUT ROWID;
PRAGMA user_version = 1;
COMMIT;
"""
EVENT_FIELDS = (
    "name", "operator", "notes", "started", "model", "serial", "firmware", "range",
    "sensor_type", "simulated", "device_unit", "app_version",
)
# seq has no holes, so its maximum is the row count and needs no table scan.
_SELECT = """
SELECT e.*,
    COALESCE((SELECT MAX(seq) FROM sample WHERE event_id = e.id), 0) AS row_count,
    (SELECT timestamp FROM sample WHERE event_id = e.id ORDER BY seq DESC LIMIT 1) AS last_reading
FROM cal_event e
"""


class Store:
    def __init__(self, path: Path, timeout: float = 3.0):
        self.path = path
        self.timeout = timeout

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """Open for one short piece of work. Commits on success."""
        conn = sqlite3.connect(self.path, timeout=self.timeout)
        try:
            conn.row_factory = sqlite3.Row
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                conn.executescript(SCHEMA)
            elif version != VERSION:
                raise sqlite3.DatabaseError(f"{self.path.name} was made by a newer version of PyLog3")
            conn.execute("PRAGMA foreign_keys = ON")
            with conn:
                yield conn
        finally:
            conn.close()

    def add_event(self, details: dict) -> int:
        marks = ", ".join("?" * len(EVENT_FIELDS))
        with self.connect() as conn:
            return conn.execute(
                f"INSERT INTO cal_event ({', '.join(EVENT_FIELDS)}) VALUES ({marks})",
                [details[f] for f in EVENT_FIELDS],
            ).lastrowid

    def add_samples(self, rows: list[tuple]) -> None:
        # OR REPLACE makes a retry after an uncertain commit harmless.
        with self.connect() as conn:
            conn.executemany("INSERT OR REPLACE INTO sample VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", rows)

    def events(self, search: str = "", limit: int = 200) -> list[sqlite3.Row]:
        """Newest first."""
        with self.connect() as conn:
            return conn.execute(
                _SELECT + "WHERE instr(lower(e.id || ' ' || name || ' ' || operator || ' ' || serial), lower(?))"
                " ORDER BY e.id DESC LIMIT ?", (search.strip(), limit),
            ).fetchall()

    def event(self, event_id: int) -> sqlite3.Row:
        with self.connect() as conn:
            row = conn.execute(_SELECT + "WHERE e.id = ?", (event_id,)).fetchone()
        if row is None:
            raise LookupError(f"Recording {event_id} is not in the database")
        return row

    def step(self, event) -> float:
        """The smallest change in an event's readings, in PSI: 0.1 if the transducer sent 500.1."""
        unit = event["device_unit"]
        with self.connect() as conn:
            for decimals in range(7):
                scale = units.from_psi(10**decimals, unit)
                if not conn.execute(
                    "SELECT EXISTS (SELECT 1 FROM sample WHERE event_id = :id AND ("
                    "abs(raw_psi * :scale - round(raw_psi * :scale)) > 0.001"
                    " OR abs(tare_psi * :scale - round(tare_psi * :scale)) > 0.001))",
                    {"id": event["id"], "scale": scale},
                ).fetchone()[0]:
                    return units.to_psi(10.0**-decimals, unit)
        return 0.01  # PyLog3 0.1.1 and older did not round simulated readings

    def samples(self, event_id: int, last_seq: int, page: int = 5000) -> Iterator[tuple]:
        """Rows 1..last_seq, read in pages so a long export never blocks logging."""
        for start in range(0, last_seq, page):
            with self.connect() as conn:
                rows = conn.execute(
                    "SELECT * FROM sample WHERE event_id = ? AND seq > ? AND seq <= ? ORDER BY seq",
                    (event_id, start, min(start + page, last_seq)),
                ).fetchall()
            yield from map(tuple, rows)
