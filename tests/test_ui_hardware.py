# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
"""Opens the real window against a fake ADT161 (no serial port is touched)."""

import ctypes
import json
import time
from ctypes import wintypes

import dearpygui.dearpygui as dpg
import pytest
import serial

from pylog3.config import Settings
from pylog3.core.models import LinkState
from pylog3.drivers.additel161 import Additel161, Module
from pylog3.services.exporter import export_name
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
        for text, shown in (("22499.9", "22,499.9"), ("22500.0", "22,500.0"), ("25500.0", "25,500.0"), ("500.12", "500.12")):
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
    assert seen[:4] == [("22,499.9", [*theme.CYAN]), ("22,500.0", [*theme.YELLOW]), ("25,500.0", [*theme.RED]),
                        ("500.12", [*theme.CYAN])]
    assert seen[4] == ("0.0", "TARE ACTIVE: 26,000.0 PSI")


def test_export_asks_where_to_save(make_app, monkeypatch, tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    first.mkdir()
    second.mkdir()
    answers = [None, OSError("no such place"), first / "a.csv", second / "b.pdf"]
    app, asked, seen, opened = make_app(), [], [], []

    def ask_save(owner, title, folder, name, label):  # in place of Windows' Save As window
        asked.append((folder, name, label))
        time.sleep(0.1)
        answer = answers[len(asked) - 1]
        if isinstance(answer, OSError):
            raise answer
        return answer

    monkeypatch.setattr(native, "ask_save", ask_save)
    monkeypatch.setattr(app_module, "documents_folder", lambda: "documents")
    monkeypatch.setattr(app_module.os, "startfile", opened.append)

    def script():
        yield 0.3
        app.on_connect()
        yield 0.5
        dpg.set_value("test_name", "Save as")
        app.on_new_event()
        yield 0.5
        for kind in ("csv", "csv", "csv", "pdf"):
            app.on_export(None, None, kind)
            waiting = dpg.is_item_enabled("export_csv")  # the export buttons wait for an answer
            end = time.monotonic() + 10
            while app.busy and time.monotonic() < end:
                yield 0.02
            seen.append((waiting, dpg.is_item_enabled("export_csv"), dpg.get_value("alert"), app.settings.export_folder))
            app.alert("")

    play(app, script)
    name = export_name(app.store.event(1))
    assert asked == [("documents", f"{name}.csv", "CSV file")] * 3 + [(str(first), f"{name}.pdf", "PDF report")]
    assert seen == [(False, True, "", ""), (False, True, "Export failed: no such place", ""),
                    (False, True, "", str(first)), (False, True, "", str(second))]
    assert [p.name for p in (*first.iterdir(), *second.iterdir())] == ["a.csv", "b.pdf"] and opened == [second / "b.pdf"]


def cut_off(app) -> list[str]:
    """What sticks out of its panel, or runs into the next cell of a table. The two big tables scroll instead."""
    found = []
    for panel in ("top", "left", "logging", "right", "bottom"):
        edge = round(10 * app.scale) + dpg.get_item_state(panel)["content_region_avail"][0]
        rows = [(edge, dpg.get_item_children(panel, 1))]
        while rows:
            limit, items = rows.pop()
            for i, item in enumerate(items):
                kind, state = dpg.get_item_type(item).split("::")[1], dpg.get_item_state(item)
                if dpg.get_item_alias(item) in ("table", "events") or (kind == "mvTab" and not dpg.is_item_visible(item)):
                    continue
                if kind == "mvTableRow":
                    cells = dpg.get_item_children(item, 1)
                    starts = [dpg.get_item_state(cell)["pos"][0] for cell in cells[1:]]
                    rows += [(end, [cell]) for cell, end in zip(cells, [*starts, edge])]
                elif kind in ("mvGroup", "mvTabBar", "mvTab", "mvTable"):
                    rows.append((limit, dpg.get_item_children(item, 1)))
                elif state.get("visible") and "rect_size" in state and state["pos"][0] + state["rect_size"][0] > limit + 1:
                    found.append(f"{panel}: {dpg.get_item_alias(item) or dpg.get_item_label(item) or dpg.get_value(item)}")
    return found


def test_nothing_is_cut_off_in_the_smallest_window(make_app):
    replies, found = dict(REAL), {}
    app = make_app(replies)
    app.settings.unit = "mmHg"  # the longest numbers

    def script():
        yield 0.3
        app.on_connect()
        yield 0.5
        app.on_tare()
        replies[MRMD] = b"1:F:MRMD: 30000.0:PSI\0"
        dpg.set_viewport_width(1)  # as narrow as Windows lets it be
        yield 0.3
        yield from [0] * 5  # frames
        rect = wintypes.RECT()
        ctypes.windll.user32.GetWindowRect(app.window, ctypes.byref(rect))
        found["width"] = (rect.right - rect.left) / app.scale
        tabs = dpg.get_item_children("bottom", 1)[0]
        for tab in dpg.get_item_children(tabs, 1):
            dpg.set_value(tabs, tab)
            dpg.set_value("export_status", "Saved Recording0001_" + "long_name_" * 9 + ".xlsx")
            yield from [0] * 5  # frames
            found[dpg.get_item_label(tab)] = cut_off(app)
        replies[MRMD] = serial.SerialException("ClearCommError failed (PermissionError(13, 'The device does not work.', None, 22))")
        yield 0.3
        found["unplugged"] = cut_off(app) + ([] if "ClearCommError" in dpg.get_value("state") else ["not unplugged"])

    play(app, script)
    assert found.pop("width") <= 527  # fits half a 1024 pixel wide screen
    assert len(found) == 6 and not any(found.values()), found


def widths(table) -> list[int]:
    row = dpg.get_item_children(table, 1)[0]
    return [dpg.get_item_state(cell)["content_region_avail"][0] for cell in dpg.get_item_children(row, 1)]


def shared(shares, columns):
    """The width of these columns, divided in the given proportions."""
    return pytest.approx([share * sum(columns) / sum(shares) for share in shares], abs=1.5)


def drag_divider(app, left):
    """Imitate dragging the line between the two halves of the window."""
    app.settings.columns[app.layout] = [left, 500]
    panels.place_columns(app, "layout")
    yield from [0] * 5  # frames
    del app.settings.columns[app.layout]
    left, right = widths("layout")
    app.widths["layout"] = [left + 9, right - 9]  # in the frame before
    yield from [0] * 2


def test_window_and_columns_are_remembered_and_reset(make_app, tmp_path):
    scale, seen = native.enable_dpi(), {}
    place = native.opening_place([], scale)
    place = [place["x_pos"] + 7, place["y_pos"] + 5, place["width"], place["height"]]
    columns = {"layout": [500, 700], "events": [1, 1, 1, 1, 1, 1], "table": ["damaged"]}
    (tmp_path / "settings.json").write_text(json.dumps({"window": place, "columns": columns}))
    app = make_app()

    def change():
        yield 0.3
        seen["first"] = app.settings.window, widths("layout")[0], widths("table")
        yield from drag_divider(app, 420)
        ctypes.windll.user32.ShowWindow(app.window, 3)  # maximize
        yield 0.3

    play(app, change)
    assert seen["first"] == (place, round(500 * scale), shared(panels.WIDTHS["table"], seen["first"][2]))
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
    assert seen["restored"] == (place, shared([1] * 6, seen["restored"][1]))
    assert seen["reset"] == (round(372 * scale), shared(panels.WIDTHS["events"], seen["reset"][1]))
    saved = Settings.load(tmp_path / "settings.json")
    assert (saved.window, saved.maximized, saved.columns) == (place, False, {})


def test_a_narrow_window_has_its_own_divider(make_app):
    app, seen = make_app(), []

    def resize(width):
        dpg.set_viewport_width(round(width * app.scale))
        yield 0.2
        yield from [0] * 5  # frames
        seen.append((app.layout, round(widths("layout")[0] / app.scale)))

    def script():
        yield 0.3
        wide = dpg.get_viewport_width() / app.scale
        yield from drag_divider(app, 420)
        yield from resize(760)
        yield from drag_divider(app, 300)
        yield from resize(700)
        yield from resize(wide)
        yield from resize(760)
        app.on_reset_columns()
        yield from resize(700)
        yield from resize(wide)

    play(app, script)
    assert seen == [("narrow", 240), ("narrow", 300), ("layout", 420), ("narrow", 300), ("narrow", 240), ("layout", 372)]


@pytest.mark.parametrize("saved", [[-9000, 50, 1300, 900], [50, -900, 1300, 900], [0, 0, 90_000, 900]])
def test_a_window_that_would_be_out_of_reach_is_centered(saved):
    assert native.opening_place(saved, 1.0) == native.opening_place([], 1.0)


def test_unusable_database_is_reported(tmp_path):
    app = app_module.App(tmp_path / "settings.json", tmp_path / "missing" / "PyLog3.db")
    alerts = []

    def script():
        for tab in ("tab_data", "tab_events"):
            dpg.set_value(dpg.get_item_children("bottom", 1)[0], tab)
            yield from [0] * 5  # frames
            alerts.append(dpg.get_value("alert"))

    play(app, script)
    assert len(alerts) == 2 and all("Cannot use the database" in alert for alert in alerts), alerts


def test_window_has_its_icons(make_app, monkeypatch):
    monkeypatch.setattr(app_module, "__version__", "icon test")  # a title that no other open copy has
    user32, icons = ctypes.windll.user32, []

    def on_frame(_):
        window = user32.FindWindowW(None, "PyLog3 icon test")
        icons.extend(user32.SendMessageW(window, 0x7F, kind, 0) for kind in (0, 1))  # WM_GETICON
        dpg.stop_dearpygui()

    make_app().run(on_frame)
    assert icons and all(icons)
