# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
"""Widget layout only. Behaviour lives in app.py."""

import dearpygui.dearpygui as dpg

from pylog3 import COPYRIGHT, __version__
from pylog3.core.units import UNITS
from pylog3.drivers.additel161 import BAUD_RATES
from pylog3.services.logger import COLUMNS
from pylog3.ui import theme

WINDOWS = {"Last 60 s": 60, "Last 5 min": 300, "Last 30 min": 1800, "All data": None}
TABLE_ROWS = 200
ABOUT = f"""PyLog3 {__version__}
{COPYRIGHT}

This program is free software under the GNU General Public License, version 3. You may share and change it under the terms of that license. It comes with ABSOLUTELY NO WARRANTY. See the LICENSE and THIRD_PARTY_NOTICES.txt files supplied with it.

PyLog3 is an independent project, not affiliated with or endorsed by Additel."""
LIVE_COLUMNS = COLUMNS[1:]  # every row is from the current event
STATS = (("min", "Minimum"), ("max", "Maximum"), ("avg", "Average"),
         ("rate", "Rate (dP/dt)"), ("count", "Samples"), ("time", "Elapsed"))


def build(app) -> None:
    px = lambda n: round(n * app.scale)  # noqa: E731
    with dpg.window(tag="main"):
        _connection(app, px)
        dpg.add_text("", tag="alert", color=theme.RED, show=False, wrap=0)
        with dpg.group(horizontal=True):
            with dpg.child_window(width=px(372), height=-px(252), tag="left"):
                _readout(app, px)
            with dpg.child_window(width=-1, height=-px(252), tag="right", no_scrollbar=True):
                _plot(app, px)
        with dpg.group(horizontal=True):
            with dpg.child_window(width=px(372), height=-1, tag="logging"):
                _logging(app, px)
            with dpg.child_window(width=-1, height=-1, tag="bottom"), dpg.tab_bar():
                _table(px)
                _events(app, px)
                _device(app, px)
                with dpg.tab(label="Messages"):
                    dpg.add_input_text(tag="messages", multiline=True, readonly=True, width=-1, height=-1)
                with dpg.tab(label="About"):
                    dpg.add_text(ABOUT, wrap=0)
    for tag, title in (("dlg_pdf", "Create Report"), ("dlg_csv", "Export CSV"), ("dlg_xlsx", "Export XLSX")):
        with dpg.file_dialog(tag=tag, label=title, show=False, modal=True, callback=app.on_export,
                             width=px(760), height=px(460), cancel_callback=lambda: None):
            dpg.add_file_extension("." + tag.removeprefix("dlg_"))


def _connection(app, px) -> None:
    s = app.settings
    with dpg.child_window(height=px(88), tag="top", no_scrollbar=True):
        with dpg.group(horizontal=True):
            dpg.add_text("TRANSDUCER", color=theme.MUTED)
            dpg.add_combo([], tag="port", width=px(400), callback=app.on_setting)
            dpg.add_button(label="Scan Ports", tag="scan", callback=app.on_scan)
            dpg.add_text("BAUD", color=theme.MUTED)
            dpg.add_combo(["Auto", *map(str, BAUD_RATES)], tag="baud", default_value=s.scan_baud, width=px(90), callback=app.on_baud)
            dpg.add_text("POLL (s)", color=theme.MUTED)
            dpg.add_input_float(tag="interval", default_value=s.interval, min_value=0.1, max_value=10.0, min_clamped=True,
                                max_clamped=True, step=0.1, format="%.1f", width=px(110), callback=app.on_setting)
        with dpg.group(horizontal=True):
            dpg.add_button(label="Connect", tag="connect", width=px(130), callback=app.on_connect)
            with dpg.drawlist(width=px(16), height=px(28)):
                dpg.draw_circle((px(8), px(15)), px(6), tag="lamp", color=theme.GRAY, fill=theme.GRAY)
            dpg.add_text("Disconnected", tag="state")
            dpg.add_spacer(width=px(16))
            dpg.add_checkbox(label="Simulation Mode", tag="simulate", default_value=s.simulate, callback=app.on_simulate)
            dpg.add_checkbox(label="Simulate faults", tag="faults", default_value=s.faults, callback=app.on_setting)
            dpg.add_text("SIMULATED DATA", tag="sim_badge", color=theme.AMBER, show=False)


def _readout(app, px) -> None:
    with dpg.group(horizontal=True):
        dpg.add_text("CURRENT PRESSURE", color=theme.MUTED)
        dpg.add_spacer(width=px(60))
        dpg.add_combo(UNITS, tag="unit", default_value=app.settings.unit, width=px(100), callback=app.on_unit)
    dpg.bind_item_font(dpg.add_text("---", tag="pressure", color=theme.CYAN), "font_big")
    dpg.add_text("Tare: off", tag="tare_text", color=theme.MUTED)
    with dpg.group(horizontal=True):
        dpg.add_button(label="Zero / Tare", tag="tare", callback=app.on_tare)
        dpg.add_button(label="Clear Tare", tag="untare", callback=app.on_untare)
        dpg.add_button(label="Reset Stats", tag="reset", callback=app.on_reset)
    dpg.add_separator()
    with dpg.table(header_row=False, policy=dpg.mvTable_SizingStretchProp):
        dpg.add_table_column(init_width_or_weight=1)
        dpg.add_table_column(init_width_or_weight=1.5)
        for tag, label in STATS:
            with dpg.table_row():
                dpg.add_text(label, color=theme.MUTED)
                dpg.bind_item_font(dpg.add_text("---", tag=f"stat_{tag}"), "font_mono")


def _logging(app, px) -> None:
    dpg.add_input_text(tag="test_name", hint="Test name (required)", width=-1)
    with dpg.group(horizontal=True):
        dpg.add_input_text(tag="operator", hint="Operator", default_value=app.settings.operator, width=px(120), callback=app.on_setting)
        dpg.add_input_text(tag="notes", hint="Notes", width=-1)
    dpg.add_button(label="New Cal Event", tag="new_event", width=-1, height=px(36), callback=app.on_new_event)
    dpg.add_button(label="Stop Logging", tag="log", width=-1, callback=app.on_log)
    dpg.add_text("No cal event yet", tag="log_text", color=theme.MUTED, wrap=px(345))


def _plot(app, px) -> None:
    with dpg.group(horizontal=True):
        dpg.add_combo(list(WINDOWS), tag="window", default_value="Last 60 s", width=px(120), callback=app.on_plot_option)
        dpg.add_checkbox(label="Auto-fit Y", tag="autofit", default_value=True, callback=app.on_plot_option)
        dpg.add_button(label="Pause Plot", tag="pause", callback=app.on_pause)
        dpg.add_button(label="Clear Plot", callback=app.on_clear)
        dpg.bind_item_font(dpg.add_text("", tag="hover", color=theme.CYAN), "font_mono")
    with dpg.plot(tag="plot", width=-1, height=-1, crosshairs=True, no_title=True, no_mouse_pos=True):
        dpg.add_plot_axis(dpg.mvXAxis, label="Elapsed time (s)", tag="x")
        with dpg.plot_axis(dpg.mvYAxis, label="Pressure", tag="y"):
            dpg.add_line_series([], [], tag="trace")
    dpg.bind_item_theme("trace", "theme_trace")


def _table(px) -> None:
    with dpg.tab(label="Live Data", tag="tab_data"):
        with dpg.table(tag="table", header_row=True, scrollY=True, freeze_rows=1, borders_innerH=True,
                       policy=dpg.mvTable_SizingStretchProp, height=-1):
            for name, weight in zip(LIVE_COLUMNS, (1.4, 1.1, 1.4, 0.7, 1.4, 1.2, 1.5, 1.5, 2.0)):
                dpg.add_table_column(label=name, init_width_or_weight=weight)
            for r in range(TABLE_ROWS):
                with dpg.table_row(tag=f"row_{r}", show=False):
                    for c in range(len(LIVE_COLUMNS)):
                        dpg.add_text("", tag=f"cell_{r}_{c}")
        dpg.bind_item_font("table", "font_mono")


def _events(app, px) -> None:
    with dpg.tab(label="Cal Events", tag="tab_events"):
        with dpg.group(horizontal=True):
            dpg.add_input_text(tag="search", hint="Search events", width=px(150), callback=app.refresh_events)
            for kind, label in (("pdf", "Create Report"), ("csv", "Export CSV"), ("xlsx", "Export XLSX")):
                dpg.add_button(label=label, tag=f"export_{kind}", user_data=f"dlg_{kind}", callback=app.on_export_dialog)
            dpg.add_text("", tag="export_status", color=theme.MUTED)
        with dpg.table(tag="events", header_row=True, scrollY=True, freeze_rows=1, borders_innerH=True,
                       policy=dpg.mvTable_SizingStretchProp, height=-1):
            for name, weight in (("Event", 0.6), ("Started", 1.6), ("Test name", 2), ("Rows", 0.8),
                                 ("Operator", 1.2), ("Instrument", 1.8)):
                dpg.add_table_column(label=name, init_width_or_weight=weight)


def _device(app, px) -> None:
    s = app.settings
    with dpg.tab(label="Device"):
        with dpg.group(horizontal=True):
            dpg.add_text("Address")
            dpg.add_input_int(tag="address", default_value=s.address, min_value=1, max_value=127, min_clamped=True,
                              max_clamped=True, width=px(100), callback=app.on_setting)
            dpg.add_text("Timeout (s)")
            dpg.add_input_float(tag="timeout", default_value=s.timeout, min_value=0.05, max_value=5, min_clamped=True,
                                max_clamped=True, step=0.05, format="%.2f", width=px(110), callback=app.on_setting)
            dpg.add_text("Retries")
            dpg.add_input_int(tag="retries", default_value=s.retries, min_value=0, max_value=5, min_clamped=True,
                              max_clamped=True, width=px(100), callback=app.on_setting)
            dpg.add_text("dP/dt window (s)")
            dpg.add_input_float(tag="slope", default_value=s.slope_window, min_value=0.5, max_value=60, min_clamped=True,
                                max_clamped=True, step=0.5, format="%.1f", width=px(110), callback=app.on_setting)
        with dpg.group(horizontal=True):
            dpg.add_text("Device unit")
            dpg.add_combo(UNITS, tag="device_unit", default_value=s.device_unit, width=px(100), callback=app.on_device_unit)
            dpg.add_checkbox(label="I checked this unit against a known pressure", tag="confirm", callback=app.on_confirm)
        dpg.add_text("", tag="unit_note", color=theme.MUTED, wrap=0)
        dpg.add_text("No device connected", tag="identity", color=theme.MUTED)
        dpg.add_text(f"Database: {app.store.path}", color=theme.MUTED)
