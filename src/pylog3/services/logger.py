# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
"""Writes readings to SQLite on its own thread, split into recordings."""

import logging
import queue
import sqlite3
import threading
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

from pylog3.core import units
from pylog3.core.models import Sample
from pylog3.services.store import Store

log = logging.getLogger(__name__)
COLUMNS = (
    "recording", "timestamp", "elapsed_s", "pressure", "unit", "raw_psi", "tare_psi",
    "test_name", "source", "status",
)
FLUSH_SECONDS = 0.5
_STOP, _CLOSE = "stop", "close"


@dataclass
class Recording:
    """The one being logged to. rows and first_mono belong to the writer thread."""

    id: int
    name: str
    device: tuple  # (serial, device unit): readings from anything else need a new recording
    rows: int = 0
    first_mono: float | None = None


def format_row(name: str, row: tuple, step: float) -> tuple:
    """Database row -> COLUMNS. step sets the decimals: see core/units.py."""
    event_id, _seq, timestamp, elapsed, raw, tare, unit, source, status = row
    return (
        str(event_id), timestamp, f"{elapsed:.3f}",
        "" if raw is None else units.fmt(raw - tare, unit, step, ""), unit,
        "" if raw is None else units.fmt(raw, "PSI", step, ""), units.fmt(tare, "PSI", step, ""), name, source, status,
    )


class EventLogger:
    """on_event(kind, message): kind is "stopped" or "failed"."""

    def __init__(self, store: Store, on_event: Callable[[str, str], None],
                 recent: int = 200, give_up_after: float = 15.0):
        self.store = store
        self.active = False
        self.event: Recording | None = None
        self._on_event = on_event
        self._give_up_after = give_up_after
        self._lock = threading.Lock()  # guards active, event, setup and recent
        self._setup = (0.0, "PSI")
        self._recent: deque[tuple] = deque(maxlen=recent)
        self._queue: queue.SimpleQueue = queue.SimpleQueue()
        self._thread: threading.Thread | None = None

    def new_event(self, details: dict, tare_psi: float, unit: str) -> Recording:
        """Create a recording and log into it. While already logging, the switch is
        between two readings: none is lost or stored twice. If the database
        refuses, sqlite3.Error is raised and the current recording carries on."""
        event = Recording(self.store.add_event(details), details["name"],
                          (details["serial"], details["device_unit"]))
        with self._lock:
            self.event = event
            self._recent.clear()
        self.resume(tare_psi, unit)
        return event

    def resume(self, tare_psi: float, unit: str) -> None:
        if self._thread is None:
            self._thread = threading.Thread(target=self._run, name="logger")
            self._thread.start()
        with self._lock:
            self._setup = (tare_psi, unit)
            self.active = True

    def submit(self, sample: Sample) -> int | None:
        """Returns the id of the recording the sample was logged to, if any."""
        with self._lock:
            if not self.active:
                return None
            self._queue.put((self.event, *self._setup, sample))
            return self.event.id

    def stop(self) -> None:
        """Queued readings are still saved."""
        with self._lock:
            if self.active:
                self.active = False
                self._queue.put(_STOP)

    def close(self, timeout: float | None = None) -> bool:
        """Stop, save everything queued and end the thread."""
        self.stop()
        if self._thread is None:
            return True
        self._queue.put(_CLOSE)
        self._thread.join(timeout)
        return not self._thread.is_alive()

    def recent(self) -> list[tuple]:
        with self._lock:
            return list(self._recent)

    # ------------------------------------------------------------ writer thread
    def _run(self) -> None:
        batch: list[tuple] = []
        due = time.monotonic() + FLUSH_SECONDS
        item = None
        while item != _CLOSE:
            try:
                item = self._queue.get(timeout=max(0.0, due - time.monotonic()))
            except queue.Empty:
                item = None
            if isinstance(item, tuple):
                batch.append(item)
                if time.monotonic() < due:
                    continue
            error = self._save(batch) if batch else None
            if error:
                item = self._abandon(len(batch), error, item)
            elif item == _STOP:
                self._on_event("stopped", f"Saved {self.event.rows:,} rows in Recording {self.event.id}")
            batch = []
            due = time.monotonic() + FLUSH_SECONDS

    def _save(self, batch: list[tuple]) -> Exception | None:
        """Write a batch, retrying: sync tools can lock the file for a moment."""
        rows, state = [], {}
        for event, tare, unit, s in batch:
            count, first = state.get(id(event), (event, event.rows, event.first_mono))[1:]
            first = s.mono if first is None else first
            count += 1
            state[id(event)] = (event, count, first)
            rows.append((event.id, count, s.timestamp.isoformat(timespec="milliseconds"),
                         s.mono - first, s.raw_psi, tare, unit, s.source, s.status))
        give_up = time.monotonic() + self._give_up_after
        while True:
            try:
                self.store.add_samples(rows)
                break
            except Exception as exc:
                log.warning("saving %d rows failed: %s", len(rows), exc)
                if not isinstance(exc, sqlite3.OperationalError) or time.monotonic() >= give_up:
                    return exc
                time.sleep(0.25)
        with self._lock:
            for event, count, first in state.values():
                event.rows, event.first_mono = count, first
            self._recent.extend(format_row(self.event.name, r, sample.step)
                                for r, (*_, sample) in zip(rows, batch) if r[0] == self.event.id)
        return None

    def _abandon(self, lost: int, error: Exception, item):
        with self._lock:
            self.active = False
            while not self._queue.empty():
                queued = self._queue.get()
                if isinstance(queued, tuple):
                    lost += 1
                elif queued == _CLOSE:
                    item = queued
        self._on_event("failed", f"LOGGING STOPPED, {lost} readings not saved: {error}")
        return item
