# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
"""Opens the real window against a fake ADT161 (no serial port is touched)."""

import ctypes
import json
import time

import dearpygui.dearpygui as dpg
import pytest
import serial

from pylog3.config import Settings
from pylog3.core.models import LinkState
from pylog3.drivers.additel161 import Additel161, Module
from pylog3.ui import app as app_module
from pylog3.ui import native, panels, theme
from tests.test_drivers import BASE, REAL, FakeSerial

MRMD = b"001:R:MRMD\0"


def play(app, script) -> None:
    """Run the window. script is a generator that yields how many seconds to wait."""
    steps, due, errors = script(), 0.0, []

    def on_frame(_):
        nonlocal due
        if time.monotonic() >= due:
            try:
                due = time.monotonic() + next(steps)
            except Exception as exc:
                if not isinstance(exc, StopIteration):
                    errors.append(repr(exc))
                due = float("inf")
                dpg.stop_dearpygui()

    app.run(on_frame)
    assert not errors


def until_shown(tag, text):
    end = time.monotonic() + 10
    while dpg.get_value(tag) != text and time.monotonic() < end:
        yield 0.02


@pytest.fixture
def make_app(tmp_path, monkeypatch):
    def make(replies=None):
        app = app_module.App(tmp_path / "settings.json", tmp_path / "PyLog3.db")
        if replies:
            monkeypatch.setattr(app_module, "scan_modules", lambda *args: ([Module("COM_FAKE", 4800, "12345")], []))
            monkeypatch.setattr(app_module, "Additel161",
                                lambda cfg, unit: Additel161(cfg, unit, lambda **kw: FakeSerial(replies, **kw)))
            app.settings.simulate = False
        return app
    return make


def test_hardware_session(make_app):
    """A module that does not report its unit, and an unplug while logging."""
    replies = dict(BASE)
    app = make_app(replies)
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
        good = replies[MRMD]
        replies[MRMD] = serial.SerialException("unplugged")
        yield 0.3
        seen["reconnecting"] = app.state is LinkState.RECONNECTING and app.latest is None
        replies[MRMD] = good
        yield 0.9
        seen["recovered"] = app.state is LinkState.CONNECTED and app.latest is not None
        # The window closes while still logging.

    play(app, script)
    assert abs(seen["kpa"] - 145.0377) < 0.001
    assert seen["psi"] == seen["min"] == 1000.0
    assert seen["blocked"] and seen["logging"] and seen["reconnecting"] and seen["recovered"]
    assert app.settings.confirmed_units == {"12345": "PSI"}
    event = app.store.event(1)
    rows = list(app.store.samples(1, event["row_count"]))
    assert (event["serial"], event["device_unit"], len(app.store.events())) == ("12345", "PSI", 1)
    assert len(rows) == app.logger.event.rows  # closing the window saved everything
    assert rows[0][4] == rows[-1][4] == 1000.0 and any(r[4] is None for r in rows)


def test_reading_shows_the_modules_decimals_and_warns_near_its_maximum(make_app):
    replies, seen = dict(REAL), []
    app = make_app(replies)

    def script():
        yield 0.3
        app.on_connect()
        for text, shown in (("24999.9", "24,999.9"), ("25000.0", "25,000.0"), ("30000.0", "30,000.0"), ("500.12", "500.12")):
            replies[MRMD] = f"1:F:MRMD:{text:>8}:PSI\0".encode()
            yield from until_shown("pressure", shown)
            color = dpg.get_item_configuration("pressure")["color"][:3]
            seen.append((dpg.get_value("pressure"), [round(c * 255) if max(color) <= 1 else round(c) for c in color]))
        replies[MRMD] = b"1:F:MRMD: 26000.0:PSI\0"
        yield from until_shown("pressure", "26,000.0")
        app.on_tare()
        yield from until_shown("pressure", "0.0")
        seen.append((dpg.get_value("pressure"), dpg.get_value("tare_text")))

    play(app, script)
    assert seen[:4] == [("24,999.9", [*theme.CYAN]), ("25,000.0", [*theme.YELLOW]), ("30,000.0", [*theme.RED]),
                        ("500.12", [*theme.CYAN])]
    assert seen[4] == ("0.0", "TARE ACTIVE: 26,000.0 PSI")


def widths(table) -> list[int]:
    row = dpg.get_item_children(table, 1)[0]
    return [dpg.get_item_state(cell)["content_region_avail"][0] for cell in dpg.get_item_children(row, 1)]


def test_window_and_columns_are_remembered_and_reset(make_app, tmp_path):
    scale, seen = native.enable_dpi(), {}
    place = native.opening_place([], scale)
    place = [place["x_pos"] + 7, place["y_pos"] + 5, place["width"], place["height"]]
    columns = {"layout": [400, 1], "events": [1, 1, 1, 1, 1, 1], "table": ["damaged"]}
    (tmp_path / "settings.json").write_text(json.dumps({"window": place, "columns": columns}))
    app = make_app()

    def change():
        yield 0.3
        seen["first"] = app.settings.window, widths("layout")[0], widths("table")
        dpg.configure_item("layout_0", init_width_or_weight=420 * scale)  # as if dragged there
        dpg.configure_item("layout", resizable=False)
        yield 0.1
        dpg.configure_item("layout", resizable=True)
        ctypes.windll.user32.ShowWindow(app.window, 3)  # maximize
        yield 0.3

    play(app, change)
    table = panels.WIDTHS["table"]
    assert seen["first"][:2] == (place, round(400 * scale))
    assert seen["first"][2] == pytest.approx([w * sum(seen["first"][2]) / sum(table) for w in table], abs=1.5)
    app = make_app()

    def reset():
        yield 0.3
        seen["second"] = app.settings.maximized, widths("layout")[0]
        ctypes.windll.user32.ShowWindow(app.window, 9)  # restore
        dpg.set_value(dpg.get_item_children("bottom", 1)[0], "tab_events")
        yield 0.3
        seen["restored"] = app.settings.window, widths("events")
        app.on_reset_columns()
        yield 0.2
        seen["reset"] = widths("layout")[0], widths("events")

    play(app, reset)
    assert seen["second"] == (True, round(420 * scale))
    assert seen["restored"][0] == place and max(seen["restored"][1]) - min(seen["restored"][1]) <= 1
    left, events = seen["reset"]
    assert left == round(372 * scale) and events[2] > 3 * events[0]
    saved = Settings.load(tmp_path / "settings.json")
    assert (saved.window, saved.maximized, saved.columns) == (place, False, {})


@pytest.mark.parametrize("saved", [[-9000, 50, 1300, 900], [50, -900, 1300, 900], [0, 0, 90_000, 900]])
def test_a_window_that_would_be_out_of_reach_is_centered(saved):
    assert native.opening_place(saved, 1.0) == native.opening_place([], 1.0)


def test_unusable_database_is_reported(tmp_path):
    app = app_module.App(tmp_path / "settings.json", tmp_path / "missing" / "PyLog3.db")
    alerts = []

    def on_frame(_):
        alerts.append(dpg.get_value("alert"))
        dpg.stop_dearpygui()

    app.run(on_frame)
    assert "Cannot use the database" in alerts[0]


def test_window_has_its_icons(make_app, monkeypatch):
    monkeypatch.setattr(app_module, "__version__", "icon test")  # a title that no other open copy has
    user32, icons = ctypes.windll.user32, []

    def on_frame(_):
        window = user32.FindWindowW(None, "PyLog3 icon test")
        icons.extend(user32.SendMessageW(window, 0x7F, kind, 0) for kind in (0, 1))  # WM_GETICON
        dpg.stop_dearpygui()

    make_app().run(on_frame)
    assert icons and all(icons)
