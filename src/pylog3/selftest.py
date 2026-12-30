# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
"""Drives the real window through a simulated session (also used on the .exe)."""

import json
import re
import time
from pathlib import Path

import dearpygui.dearpygui as dpg
from openpyxl import load_workbook

from pylog3.config import Settings
from pylog3.core.models import LinkState
from pylog3.ui import theme
from pylog3.ui.app import App


def run(folder: Path) -> int:
    settings = folder / "settings.json"
    settings.unlink(missing_ok=True)
    database = folder / "PyLog3.db"
    database.unlink(missing_ok=True)
    app = App(settings, database)
    app.settings.simulate = True
    checks: dict[str, bool] = {}
    frames = 0

    def script():
        checks["icon_packed"] = theme.ICON_FILE.exists()
        yield 0.5
        app.on_connect()
        yield 1.5
        checks["connected"] = app.state is LinkState.CONNECTED and app.latest is not None
        checks["one_decimal"] = bool(re.fullmatch(r"-?[\d,]+\.\d", dpg.get_value("pressure")))
        checks["stats_wait"] = app.stats.count == 0 and app.stats.average is None and app.stats.rate is None
        app.on_new_event()
        checks["name_required"] = not app.logger.active
        dpg.set_value("test_name", "Self test")
        app.on_tare()
        app.on_new_event()
        checks["logging"] = app.logger.active
        yield 6
        app.on_pause()
        count, rows = app.stats.count, app.logger.event.rows
        app.on_clear()
        yield 1
        checks["pause_keeps_logging"] = app.stats.count > count and app.logger.event.rows > rows
        app.on_pause()
        yield 3
        dpg.output_frame_buffer(str(folder / "screenshot.png"))
        yield 1
        dpg.set_value("test_name", "Second event")
        app.on_new_event()  # while still logging
        yield 1.5
        app.on_log()  # stop, then resume the same event
        yield 0.7
        app.on_log()
        yield 1
        app.on_log()
        yield 0.7
        rows = [list(app.store.samples(n, app.store.event(n)["row_count"])) for n in (1, 2)]
        checks["stats_match_log"] = app.stats.count == len(rows[1])
        checks["events_split"] = len(app.store.events()) == 2 and rows[1][0][3] == 0 and len(rows[1]) > 20
        times = [r[3] for r in rows[0]]
        checks["rows_complete"] = abs(len(times) - (times[-1] / 0.1 + 1)) <= 1
        app.on_select(None, None, 1)
        checks["pick_event"] = app.selected == 1 and "#1 " in dpg.get_value("export_status")
        app.start_export(app.selected, folder / "export", ".xlsx")
        yield 1.5
        exports = list(folder.glob("export*.xlsx"))
        checks["xlsx"] = bool(exports) and load_workbook(exports[-1])["Data 1"].max_row == len(times) + 1
        app.start_export(app.selected, folder / "report", ".pdf")
        yield 1
        reports = list(folder.glob("report*.pdf"))
        checks["report"] = bool(reports) and reports[-1].read_bytes().startswith(b"%PDF")
        app.on_connect()
        yield 1
        checks["disconnected"] = app.state is LinkState.DISCONNECTED and app.acq is None
        checks["window_remembered"] = len(Settings.load(settings).window) == 4
        checks["no_alert"] = not dpg.get_value("alert")

    steps = script()
    due = time.monotonic()
    started = time.monotonic()

    def on_frame(_):
        nonlocal due, frames
        frames += 1
        if time.monotonic() >= due:
            try:
                due = time.monotonic() + next(steps)
            except StopIteration:
                due = float("inf")
                dpg.stop_dearpygui()

    app.run(on_frame)
    passed = len(checks) == 16 and all(checks.values())
    result = {"passed": passed, "fps": round(frames / (time.monotonic() - started), 1), "checks": checks}
    (folder / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return 0 if passed else 1
