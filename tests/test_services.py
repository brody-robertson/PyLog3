# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
import csv
import sqlite3
import threading
import time
import tracemalloc
import zlib
from datetime import datetime, timedelta, timezone

import pytest
from openpyxl import load_workbook

from pylog3.config import Settings
from pylog3.core import units
from pylog3.core.history import History
from pylog3.core.models import Identity, LinkState, Sample
from pylog3.core.stats import SessionStats
from pylog3.drivers.base import LinkError, ReadTimeout
from pylog3.services.acquisition import Acquisition
from pylog3.services.exporter import export, export_name
from pylog3.services.logger import COLUMNS, EventLogger
from pylog3.services.report import summarize, ticks
from pylog3.services.store import Store

WALL = datetime(2026, 1, 2, tzinfo=timezone.utc)


def sample(i, psi=100.0, status="OK"):
    return Sample(WALL + timedelta(seconds=i / 10), 50 + i / 10, psi, "PSI", "SIM", status)


DETAILS = {
    "name": "=Hydro #1/a", "operator": "Op", "notes": "Notes", "started": "2026-01-02T03:04:05.000-05:00",
    "model": "Additel 161", "serial": "123", "firmware": "", "range": "", "sensor_type": "gauge",
    "simulated": False, "device_unit": "PSI", "app_version": "t",
}


@pytest.fixture
def store(tmp_path):
    return Store(tmp_path / "PyLog3.db")


def rows_of(store, event_id):
    return list(store.samples(event_id, store.event(event_id)["row_count"]))


def wait_for(check, timeout=5):
    end = time.monotonic() + timeout
    while not check():
        assert time.monotonic() < end, "timed out"
        time.sleep(0.005)


def test_event_is_stored_and_exported(store, tmp_path):
    messages = []
    logger = EventLogger(store, lambda *m: messages.append(m))
    logger.submit(sample(0))  # nothing is recorded without an event
    event = logger.new_event(DETAILS, 10.0, "bar")
    logger.submit(sample(0))
    logger.submit(sample(1, None, "GAP: no reply"))
    logger.submit(sample(2, 24.5))
    logger.stop()
    logger.submit(sample(3))
    wait_for(lambda: messages)
    assert messages == [("stopped", "Saved 3 rows in Recording 1")]
    logger.resume(0.0, "PSI")  # same event, new tare and unit
    logger.submit(sample(9, 5.0))
    assert logger.close(5)

    rows = rows_of(store, event.id)
    assert [r[1] for r in rows] == [1, 2, 3, 4]
    assert [round(r[3], 3) for r in rows] == [0, 0.1, 0.2, 0.9]
    assert rows[1][4] is None and rows[2][4] == 24.5
    assert [r[2] for r in logger.recent()][:4] == ["0.000", "0.100", "0.200", "0.900"]
    assert [(r[3], r[5], r[6]) for r in logger.recent()] == [
        ("6.205", "100.0", "10.0"), ("", "", "10.0"), ("1.000", "24.5", "10.0"), ("5.0", "5.0", "0.0")]

    path = export(store, 1, tmp_path / "e.csv")
    with path.open(newline="", encoding="utf-8") as f:
        data = list(csv.DictReader(f))
    assert tuple(data[0]) == COLUMNS and len(data) == 4
    assert data[1]["pressure"] == data[1]["raw_psi"] == "" and data[1]["status"].startswith("GAP")
    assert (data[2]["pressure"], data[2]["unit"], data[2]["raw_psi"]) == ("1.000", "bar", "24.5")
    assert (data[3]["pressure"], data[3]["unit"], data[3]["tare_psi"]) == ("5.0", "PSI", "0.0")
    written = path.read_bytes()
    path.write_text("older")
    with path.open(), pytest.raises(PermissionError, match="e.csv is open in another program"):
        export(store, 1, path)
    assert path.read_text() == "older"
    assert export(store, 1, path).read_bytes() == written  # replaced: Windows has asked the user first

    book = load_workbook(export(store, 1, tmp_path / "e.xlsx"))
    info = {r[0].value: r[1].value for r in book["Recording"]}
    assert (info["Operator"], info["Serial number"], info["Rows"]) == ("Op", "123", 4)
    sheet = book["Data 1"]
    assert sheet.max_row == 5 and sheet["D2"].data_type == "n" and sheet["D3"].value is None
    assert sheet["H2"].data_type == "s" and not list(tmp_path.glob("*.partial"))
    assert export_name(store.event(1)) == "Recording0001_Hydro_1_a_20260102_030405"


@pytest.mark.parametrize("unit,readings,tare,step", [
    ("PSI", (500, 500.1, None, 499.9), 0, 0.1), ("PSI", (500.1, 500.12), 0, 0.01), ("PSI", (30_000, 0), 0, 1),
    ("PSI", (500, 501), 0.5, 0.1),  # tare is a reading too
    ("kPa", (100, 101.3), 0, 0.1), ("MPa", (206.8427, 0), 0, 0.0001), ("inH2O", (400.25,), 0, 0.01),
])
def test_step_is_found_in_stored_readings(store, unit, readings, tare, step):
    event = store.add_event({**DETAILS, "device_unit": unit})
    psi = [None if r is None else units.to_psi(r, unit) for r in readings]
    store.add_samples([(event, n, "", n, p, units.to_psi(tare, unit), "PSI", "", "OK") for n, p in enumerate(psi, 1)])
    assert store.step(store.event(event)) == pytest.approx(units.to_psi(step, unit))


def test_old_simulated_readings_get_two_decimals(store):
    event = store.add_event(DETAILS)  # PyLog3 0.1.1 stored them unrounded
    store.add_samples([(event, n, "", n, 1000 + n / 7, 0, "PSI", "", "OK") for n in range(1, 50)])
    assert store.step(store.event(event)) == 0.01


def test_report(store, tmp_path):
    logger = EventLogger(store, lambda *m: None)
    odd = {**DETAILS, "name": "Test (1) \\ \u6e2c", "notes": "long " * 300, "simulated": True}
    logger.new_event(odd, 10.0, "bar")
    with pytest.raises(ValueError, match="no readings"):
        export(store, 1, tmp_path / "empty.pdf")
    for i, psi in enumerate([110, 10, None, 510, 210.5]):
        logger.submit(sample(i, psi, "GAP: no reply" if psi is None else "OK"))
    logger.stop()
    logger.resume(0.0, "PSI")
    logger.submit(sample(600, 40.0))  # after a pause of about a minute
    assert logger.close(5)

    s = summarize(store.samples(1, 6), 0.1)
    assert (s.count, s.gaps, s.paused, s.first, s.last) == (5, 1, True, 100, 40)
    assert s.minimum[1] == 0 and s.maximum == (pytest.approx(0.3), 500)
    assert s.average == pytest.approx((100 + 0 + 500 + 200.5 + 40) / 5)
    assert (s.unit, s.units, s.tares) == ("PSI", ["bar", "PSI"], [10.0, 0.0])
    assert sum(v != v for v in s.history.view(0)[1]) == 2  # the line breaks twice

    data = export(store, 1, tmp_path / "r.pdf").read_bytes()
    assert data.startswith(b"%PDF-1.4") and data.endswith(b"%%EOF\n") and data.count(b" 0 obj") == 7
    start = int(data.split(b"startxref\n")[1].split()[0])
    offsets = [int(line[:10]) for line in data[start:].splitlines()[3:10]]
    assert data[start:].startswith(b"xref") and all(data[o:].startswith(b"%d 0 obj" % n) for n, o in enumerate(offsets, 1))
    text = zlib.decompress(data.split(b"stream\n")[1].split(b"\nendstream")[0]).decode("latin-1")
    assert r"(Test \(1\) \\ ?)" in text and "SIMULATED DATA" in text and "(500.0)" in text
    assert not list(tmp_path.glob("*.partial"))


def test_report_ticks():
    assert ticks(-2400, 32400, 7) == [0, 5000, 10000, 15000, 20000, 25000, 30000]
    assert ticks(0, 1, 5) == pytest.approx([0, 0.2, 0.4, 0.6, 0.8, 1.0])
    assert len(ticks(14.6, 14.7, 7)) >= 4


def test_new_event_while_logging_loses_nothing(store):
    logger = EventLogger(store, lambda *m: None)
    halt, sent = threading.Event(), []

    def feed():
        while not halt.is_set():
            sent.append(float(len(sent)))
            logger.submit(sample(len(sent), sent[-1]))
            time.sleep(0.0002)

    logger.new_event(DETAILS, 0, "PSI")
    feeder = threading.Thread(target=feed, daemon=True)
    feeder.start()
    for _ in range(4):
        time.sleep(0.15)
        logger.new_event(DETAILS, 0, "PSI")
    time.sleep(0.1)
    halt.set()
    feeder.join()
    assert logger.close(5)
    per_event = [rows_of(store, i) for i in range(1, 6)]
    assert all(rows and rows[0][3] == 0 for rows in per_event)  # elapsed restarts
    assert [r[4] for rows in per_event for r in rows] == sent


def test_short_lock_is_retried(store):
    store.timeout, messages = 0.1, []
    logger = EventLogger(store, lambda *m: messages.append(m))
    logger.new_event(DETAILS, 0, "PSI")
    other = sqlite3.connect(store.path, isolation_level=None)
    other.execute("BEGIN EXCLUSIVE")
    logger.submit(sample(0))
    time.sleep(1.0)
    other.execute("ROLLBACK")
    other.close()
    logger.submit(sample(1))
    assert logger.close(5)
    assert len(rows_of(store, 1)) == 2 and messages[0][0] == "stopped"


def test_long_lock_stops_logging_with_alert_then_recovers(store):
    store.timeout, messages = 0.1, []
    logger = EventLogger(store, lambda *m: messages.append(m), give_up_after=0.3)
    logger.new_event(DETAILS, 0, "PSI")
    other = sqlite3.connect(store.path, isolation_level=None)
    other.execute("BEGIN EXCLUSIVE")
    logger.submit(sample(0))
    wait_for(lambda: messages)
    assert messages[0][0] == "failed" and "1 readings not saved" in messages[0][1] and not logger.active
    with pytest.raises(sqlite3.OperationalError):
        logger.new_event(DETAILS, 0, "PSI")
    other.execute("ROLLBACK")
    other.close()
    logger.resume(0, "PSI")
    logger.submit(sample(5))
    assert logger.close(5)
    assert [r[1] for r in rows_of(store, 1)] == [1]


def test_export_while_logging(store, tmp_path):
    logger = EventLogger(store, lambda *m: None)
    logger.new_event(DETAILS, 0, "PSI")
    for i in range(20_000):
        logger.submit(sample(i))
    wait_for(lambda: logger.event.rows >= 20_000)
    for i in range(20_000, 20_050):
        logger.submit(sample(i))
    path = export(store, 1, tmp_path / "live.csv")
    assert logger.active and logger.close(5)
    assert len(path.read_text().splitlines()) >= 20_001
    assert len(rows_of(store, 1)) == 20_050


def test_search_and_newer_database(store):
    for n in range(3):
        store.add_event({**DETAILS, "name": f"Gauge {n}"})
    assert [e["id"] for e in store.events()] == [3, 2, 1]
    assert [e["name"] for e in store.events("gauge 1")] == ["Gauge 1"]
    with sqlite3.connect(store.path) as conn:
        conn.execute("PRAGMA user_version = 99")
    conn.close()
    with pytest.raises(sqlite3.DatabaseError, match="newer version"):
        store.events()


def test_eight_hours_of_samples(store):
    """The data volume of 8 h at 0.1 s, as fast as it will go."""
    total = 8 * 3600 * 10
    logger = EventLogger(store, lambda *m: None)
    history, stats = History(max_samples=100_000), SessionStats()
    logger.new_event(DETAILS, 0, "PSI")
    tracemalloc.start()
    for i in range(total):
        s = sample(i, float(i % 30_000))
        logger.submit(s)
        history.add(s.mono, s.raw_psi)
        stats.add(s.mono, s.raw_psi)
        while i % 1000 == 0 and logger._queue.qsize() > 5000:
            time.sleep(0.001)
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    assert logger.close(60)
    count = 0
    for i, row in enumerate(store.samples(1, total)):
        assert row[1] == i + 1 and row[4] == i % 30_000
        count += 1
    assert count == total == stats.count and len(history) <= 100_000
    # At most one flush interval of rows is held, far more here than at 10 per second.
    assert peak < 120_000_000


class Script:
    """Driver that plays back a list of values and exceptions."""

    device_unit, source, step = "PSI", "TEST", 0.5

    def __init__(self, steps, serials=("A",)):
        self.steps, self.serials, self.opens, self.closed = list(steps), list(serials), 0, False

    def open(self):
        self.opens += 1

    def identify(self):
        serial = self.serials[min(self.opens, len(self.serials)) - 1]
        if isinstance(serial, Exception):
            raise serial
        return Identity("Test", serial)

    def read_psi(self):
        step = self.steps.pop(0) if self.steps else 1.0
        if isinstance(step, Exception):
            raise step
        return step

    def close(self):
        self.closed = True


def run(driver, until, interval=0.002):
    samples, events = [], []
    acq = Acquisition(driver, interval, samples.append, lambda *e: events.append(e), 0.001)
    acq.start()
    wait_for(lambda: until(samples, events))
    acq.stop()
    acq.join(5)
    assert not acq.is_alive() and driver.closed
    return samples, [e[0] for e in events], events


def test_timeout_makes_gap_and_continues():
    samples, states, _ = run(Script([1.0, ReadTimeout("x"), 2.0]), lambda s, e: len(s) >= 3)
    assert [s.raw_psi for s in samples[:3]] == [1.0, None, 2.0] and samples[0].step == 0.5
    assert states == [LinkState.CONNECTING, LinkState.CONNECTED, LinkState.DISCONNECTED]


def test_unplug_reconnects_after_retries():
    driver = Script([1.0, LinkError("gone"), 2.0], ["A", LinkError("still gone"), "A"])
    samples, states, _ = run(driver, lambda s, e: len(s) >= 3)
    assert [s.raw_psi for s in samples[:3]] == [1.0, None, 2.0]
    assert states.count(LinkState.RECONNECTING) == 2 and driver.opens == 3


def test_swapped_module_stops():
    _, states, events = run(
        Script([1.0, LinkError("gone")], ["A", "B"]), lambda s, e: e[-1][0] is LinkState.ERROR
    )
    assert "different module" in events[-1][1]


def test_failed_first_connect_is_error():
    _, states, _ = run(Script([], [ReadTimeout("no reply")]), lambda s, e: len(e) >= 2)
    assert states == [LinkState.CONNECTING, LinkState.ERROR]


def test_schedule_does_not_drift():
    def seconds():
        samples, _, _ = run(Script([]), lambda s, e: len(s) >= 51, interval=0.02)
        return samples[50].mono - samples[0].mono

    # A busy computer can hold up one try. Drift would show in all of them.
    assert any(seconds() == pytest.approx(1.0, abs=0.05) for _ in range(3))


def test_settings_round_trip_and_repair(tmp_path):
    path = tmp_path / "s.json"
    saved = Settings(scan_baud="38400", confirmed_units={"1": "kPa"}, window=[-8, 0, 960, 1040], columns={"events": [1, 2.5]})
    saved.save(path)
    assert Settings.load(path) == saved
    path.write_text('{"window": [1, 2, 3], "columns": [4]}')
    assert (Settings.load(path).window, Settings.load(path).columns) == ([], {})
    path.write_text('{"scan_baud": "7", "baud": 9600, "interval": 99, "unit": "x", "old": 1}')
    s = Settings.load(path)
    assert (s.scan_baud, s.interval, s.unit) == ("Auto", 10.0, "PSI")
    path.write_text("garbage")
    assert Settings.load(path).scan_baud == "Auto"
