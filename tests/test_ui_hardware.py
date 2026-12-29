# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
"""Opens the real window against a fake ADT161 (no serial port is touched)."""

import ctypes
import time

import dearpygui.dearpygui as dpg
import serial

from pylog3.core.models import LinkState
from pylog3.drivers.additel161 import Additel161, Module
from pylog3.ui import app as app_module
from tests.test_drivers import BASE, FakeSerial


def test_hardware_session(tmp_path, monkeypatch):
    """A module that does not report its unit, and an unplug while logging."""
    replies = dict(BASE)
    monkeypatch.setattr(app_module, "scan_modules", lambda *args: ([Module("COM_FAKE", 4800, "12345")], []))
    monkeypatch.setattr(app_module, "Additel161",
                        lambda cfg, unit: Additel161(cfg, unit, lambda **kw: FakeSerial(replies, **kw)))
    app = app_module.App(tmp_path / "settings.json", tmp_path / "PyLog3.db")
    app.settings.simulate = False
    seen = {}

    def script():
        yield 0.3
        app.on_connect()
        yield 0.5
        seen["kpa"] = app.latest.raw_psi
        dpg.set_value("test_name", "hw")
        app.on_new_event()
        seen["blocked"] = not app.logger.active and "Confirm" in dpg.get_value("alert")
        dpg.set_value("device_unit", "PSI")
        app.on_device_unit()
        yield 0.4
        seen["psi"], seen["min"] = app.latest.raw_psi, app.stats.minimum
        dpg.set_value("confirm", True)
        app.on_confirm()
        app.on_new_event()
        seen["logging"] = app.logger.active
        yield 0.3
        good = replies[b"001:R:MRMD\0"]
        replies[b"001:R:MRMD\0"] = serial.SerialException("unplugged")
        yield 0.3
        seen["reconnecting"] = app.state is LinkState.RECONNECTING and app.latest is None
        replies[b"001:R:MRMD\0"] = good
        yield 0.9
        seen["recovered"] = app.state is LinkState.CONNECTED and app.latest is not None

    steps, due = script(), 0.0

    def on_frame(_):
        nonlocal due
        if time.monotonic() >= due:
            try:
                due = time.monotonic() + next(steps)
            except Exception as exc:
                if not isinstance(exc, StopIteration):
                    seen["error"] = repr(exc)
                due = float("inf")
                dpg.stop_dearpygui()  # closes while still logging

    app.run(on_frame)
    assert "error" not in seen, seen
    assert abs(seen["kpa"] - 145.0377) < 0.001
    assert seen["psi"] == seen["min"] == 1000.0
    assert seen["blocked"] and seen["logging"] and seen["reconnecting"] and seen["recovered"]
    assert app.settings.confirmed_units == {"12345": "PSI"}
    event = app.store.event(1)
    rows = list(app.store.samples(1, event["row_count"]))
    assert (event["serial"], event["device_unit"], len(app.store.events())) == ("12345", "PSI", 1)
    assert len(rows) == app.logger.event.rows  # closing the window saved everything
    assert rows[0][4] == rows[-1][4] == 1000.0 and any(r[4] is None for r in rows)


def test_unusable_database_is_reported(tmp_path, monkeypatch):
    app = app_module.App(tmp_path / "settings.json", tmp_path / "missing" / "PyLog3.db")
    alerts = []

    def on_frame(_):
        alerts.append(dpg.get_value("alert"))
        dpg.stop_dearpygui()

    app.run(on_frame)
    assert "Cannot use the database" in alerts[0]


def test_window_has_its_icons(tmp_path, monkeypatch):
    monkeypatch.setattr(app_module, "__version__", "icon test")  # a title that no other open copy has
    app = app_module.App(tmp_path / "settings.json", tmp_path / "PyLog3.db")
    user32, icons = ctypes.windll.user32, []

    def on_frame(_):
        window = user32.FindWindowW(None, "PyLog3 icon test")
        icons.extend(user32.SendMessageW(window, 0x7F, kind, 0) for kind in (0, 1))  # WM_GETICON
        dpg.stop_dearpygui()

    app.run(on_frame)
    assert icons and all(icons)
