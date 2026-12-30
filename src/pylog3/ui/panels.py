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
LIVE_COLUMNS = COLUMNS[1:]  # every row is from the current recording
# Default widths of the columns that can be dragged, in pixels before display scaling.
WIDTHS = {
    "layout": (372, 880),  # the left half of the window keeps its width; the right one takes the rest
    "narrow": (240, 489),  # the same, in a window narrower than NARROW: each has its own place for the divider
    "table": (94, 74, 78, 48, 78, 70, 110, 146, 112),  # share out the room there is; with less than this, it scrolls
    "events": (48, 128, 170, 60, 96, 138),
}
TABLES = "layout", "table", "events"
NARROW = 1000  # half a screen, in most cases
PORT_WIDTH = 240, 400  # least and most
# Rows whose parts go below one another when their panel is too narrow
ROWS = (("top", "row_link"), ("left", "row_tare"), ("right", "row_plot"), ("bottom", "row_export"), ("bottom", "row_events"),
        ("bottom", "row_address"), ("bottom", "row_retries"), ("bottom", "row_device"), ("bottom", "row_unit"))
EXPORTS = {"pdf": ("Create Report", "PDF report"), "csv": ("Export CSV", "CSV file"), "xlsx": ("Export XLSX", "Excel workbook")}
STATS = (("min", "Minimum"), ("max", "Maximum"), ("avg", "Average"),
         ("rate", "Rate (dP/dt)"), ("count", "Samples"), ("time", "Elapsed"))


def build(app) -> None:
    px = lambda n: round(n * app.scale)  # noqa: E731
    with dpg.window(tag="main"):
        _connection(app, px)
        dpg.add_text("", tag="alert", color=theme.RED, show=False, wrap=0)
        dpg.add_button(tag="alarm", width=-1, height=px(36), enabled=False, show=False)  # flashes, see App._draw_alarm
        with dpg.table(tag="layout", header_row=False, policy=dpg.mvTable_SizingStretchProp):
            _columns(app, "layout", ("", ""))
            with dpg.table_row():
                with dpg.group(tag="half_left"):
                    with dpg.child_window(height=-px(252), tag="left"):
                        _readout(app, px)
                    with dpg.child_window(height=-1, tag="logging"):
                        _logging(app, px)
                with dpg.group(tag="half_right"):
                    with dpg.child_window(height=-px(252), tag="right", no_scrollbar=True):
                        _plot(app, px)
                    with dpg.child_window(height=-1, tag="bottom"), dpg.tab_bar():
                        _table(app)
                        _events(app, px)
                        _device(app, px)
                        with dpg.tab(label="Messages"):
                            dpg.add_input_text(tag="messages", multiline=True, readonly=True, width=-1, height=-1)
                        _settings(app)
                        with dpg.tab(label="About"):
                            dpg.add_text(ABOUT, wrap=0)
    dpg.bind_item_theme("layout", "theme_layout")
    dpg.bind_item_theme("half_left", "theme_half")
    dpg.bind_item_theme("half_right", "theme_half")


def _columns(app, table: str, names) -> None:
    for i, name in enumerate(names):
        dpg.add_table_column(tag=f"{table}_{i}", label=name, width_fixed=table == "layout" and i == 0)
    place_columns(app, table)


def _set_columns(app, table: str, widths, resizable: bool) -> None:
    """They apply once the table is drawn if it is not resizable, else when the user asks for the default widths."""
    for i, width in enumerate(widths):
        dpg.configure_item(f"{table}_{i}", init_width_or_weight=width * app.scale)
    dpg.configure_item(table, resizable=resizable)


def place_columns(app, table: str) -> None:
    """Size a table's columns as the user left them. Until they are drawn, they cannot be dragged."""
    name = app.layout if table == "layout" else table
    saved = app.settings.columns.get(name)
    if not (isinstance(saved, list) and len(saved) == len(WIDTHS[name])
            and all(isinstance(w, (int, float)) and 0 < w < 100_000 for w in saved)):
        app.settings.columns.pop(name, None)  # none saved, or the file was edited by hand
    _set_columns(app, table, app.settings.columns.get(name) or WIDTHS[name], resizable=False)
    app.widths[table] = None


def follow_columns(app, table: str) -> None:
    """Runs after a visible table is drawn: remember the widths if the user has changed them."""
    name = app.layout if table == "layout" else table
    row = dpg.get_item_children(table, 1)[0]  # always shown, so its cells give the widths
    now = [dpg.get_item_state(cell)["content_region_avail"][0] for cell in dpg.get_item_children(row, 1)]
    before = app.widths[table]
    if before is None:
        _set_columns(app, table, WIDTHS[name], resizable=True)
        now = []
    elif now != before and sum(now) == sum(before):  # else the table itself got wider or narrower
        app.settings.columns[name] = [round(w / app.scale, 2) for w in now]
    app.widths[table] = now


def fit(app) -> None:
    """Adapt the panels to the room they have. Runs after every frame, on the sizes just drawn."""
    px = lambda n: round(n * app.scale)  # noqa: E731
    layout = "narrow" if dpg.get_viewport_client_width() < px(NARROW) else "layout"
    if layout != app.layout:
        app.layout = layout
        place_columns(app, "layout")
    wide = lambda item: dpg.get_item_rect_size(item)[0]  # noqa: E731
    room = {tag: dpg.get_item_state(tag)["content_region_avail"][0] for tag in ("top", "left", "right", "bottom")}
    for panel, row in ROWS:
        parts = dpg.get_item_children(row, 1)
        dpg.configure_item(row, horizontal=sum(map(wide, parts)) + px(8) * (len(parts) - 1) <= room[panel])
    # The list of transducers shrinks first, before the rest of its row moves down.
    first, second = dpg.get_item_children("row_port", 1)
    others, below = wide(first) - wide("port"), px(8) + wide(second)
    one_row = others + px(PORT_WIDTH[0]) + below <= room["top"]
    dpg.configure_item("row_port", horizontal=one_row)
    dpg.configure_item("port", width=min(px(PORT_WIDTH[1]), room["top"] - others - (below if one_row else 0)))
    # Long texts wrap at their panel's edge. The link's state comes after the Connect button and the lamp.
    dpg.configure_item("state", wrap=room["top"] - px(162))
    dpg.configure_item("export_status", wrap=room["bottom"])
    short = room["bottom"] < px(270)
    for kind, (label, _) in EXPORTS.items():
        dpg.configure_item(f"export_{kind}", label=label.split()[1] if short else label)
    for table in ("table", "events"):
        dpg.configure_item(table, scrollX=room["bottom"] < px(sum(WIDTHS[table])))
    # Leave room for a scroll bar even if there is none: if the digits depended on it, both could flip back and forth.
    text, space = dpg.get_value("pressure"), wide("left") - px(34)
    fonts = [font for font in theme.BIG_FONTS if dpg.get_text_size(text, font=font)[0] <= space]
    dpg.bind_item_font("pressure", (fonts or theme.BIG_FONTS[-1:])[0])


def _connection(app, px) -> None:
    s = app.settings
    with dpg.child_window(auto_resize_y=True, tag="top", no_scrollbar=True):
        with dpg.group(horizontal=True, tag="row_port"):
            with dpg.group(horizontal=True):
                dpg.add_text("TRANSDUCER", color=theme.MUTED)
                dpg.add_combo([], tag="port", width=px(PORT_WIDTH[1]), callback=app.on_setting)
                dpg.add_button(label="Scan Ports", tag="scan", callback=app.on_scan)
            with dpg.group(horizontal=True):
                dpg.add_text("BAUD", color=theme.MUTED)
                dpg.add_combo(["Auto", *map(str, BAUD_RATES)], tag="baud", default_value=s.scan_baud, width=px(82), callback=app.on_baud)
                dpg.add_text("POLL (s)", color=theme.MUTED)
                dpg.add_input_float(tag="interval", default_value=s.interval, min_value=0.1, max_value=10.0, min_clamped=True,
                                    max_clamped=True, step=0.1, format="%.1f", width=px(108), callback=app.on_setting)
        with dpg.group(horizontal=True, tag="row_link"):
            with dpg.group(horizontal=True):
                dpg.add_button(label="Connect", tag="connect", width=px(130), callback=app.on_connect)
                with dpg.drawlist(width=px(16), height=px(28)):
                    dpg.draw_circle((px(8), px(15)), px(6), tag="lamp", color=theme.GRAY, fill=theme.GRAY)
                dpg.add_text("Disconnected", tag="state")
            dpg.add_text("SIMULATED DATA", tag="sim_badge", color=theme.AMBER, show=False)


def _readout(app, px) -> None:
    with dpg.table(header_row=False, policy=dpg.mvTable_SizingStretchProp):
        dpg.add_table_column()
        dpg.add_table_column(width_fixed=True, init_width_or_weight=px(78))
        with dpg.table_row():
            dpg.add_text("CURRENT PRESSURE", color=theme.MUTED)
            dpg.add_combo(UNITS, tag="unit", default_value=app.settings.unit, width=-1, callback=app.on_unit)
    dpg.add_text("---", tag="pressure", color=theme.CYAN)
    dpg.add_text("Tare: off", tag="tare_text", color=theme.MUTED)
    with dpg.group(horizontal=True, tag="row_tare"):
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
    dpg.add_button(label="New Recording", tag="new_event", width=-1, height=px(36), callback=app.on_new_event)
    dpg.add_button(label="Stop Recording", tag="log", width=-1, callback=app.on_log)
    dpg.add_text("No recording yet", tag="log_text", color=theme.MUTED, wrap=0)


def _plot(app, px) -> None:
    with dpg.group(horizontal=True, tag="row_plot"):
        with dpg.group(horizontal=True):
            dpg.add_combo(list(WINDOWS), tag="window", default_value="Last 60 s", width=px(120), callback=app.on_plot_option)
            dpg.add_checkbox(label="Auto-fit Y", tag="autofit", default_value=True, callback=app.on_plot_option)
        with dpg.group(horizontal=True):
            dpg.add_button(label="Pause Plot", tag="pause", callback=app.on_pause)
            dpg.add_button(label="Clear Plot", tag="clear", callback=app.on_clear)
    with dpg.plot(tag="plot", width=-1, height=-1, crosshairs=True, no_title=True, no_mouse_pos=True):
        dpg.add_plot_axis(dpg.mvXAxis, label="Elapsed time (s)", tag="x")
        with dpg.plot_axis(dpg.mvYAxis, label="Pressure", tag="y"):
            dpg.add_line_series([], [], tag="trace")
        dpg.add_plot_annotation(tag="hover", show=False, offset=(px(12), -px(12)), color=theme.HOVER)
    dpg.bind_item_theme("trace", "theme_trace")


def _table(app) -> None:
    with dpg.tab(label="Live Data", tag="tab_data"):
        with dpg.table(tag="table", header_row=True, scrollY=True, freeze_rows=1, borders_innerH=True,
                       policy=dpg.mvTable_SizingStretchProp, height=-1, inner_width=round(sum(WIDTHS["table"]) * app.scale)):
            _columns(app, "table", LIVE_COLUMNS)
            for r in range(TABLE_ROWS):
                with dpg.table_row(tag=f"row_{r}", show=r == 0):
                    for c in range(len(LIVE_COLUMNS)):
                        dpg.add_text("", tag=f"cell_{r}_{c}")
        dpg.bind_item_font("table", "font_mono")


def _events(app, px) -> None:
    with dpg.tab(label="Recordings", tag="tab_events"):
        with dpg.group(horizontal=True, tag="row_events"):
            with dpg.group(horizontal=True, tag="row_export"):
                dpg.add_input_text(tag="search", hint="Search recordings", width=px(150), callback=app.refresh_events)
                with dpg.group(horizontal=True):
                    for kind, (label, _) in EXPORTS.items():
                        dpg.add_button(label=label, tag=f"export_{kind}", user_data=kind, callback=app.on_export)
            dpg.add_text("", tag="export_status", color=theme.MUTED)
        with dpg.table(tag="events", header_row=True, scrollY=True, freeze_rows=1, borders_innerH=True,
                       policy=dpg.mvTable_SizingStretchProp, height=-1, inner_width=px(sum(WIDTHS["events"]))):
            _columns(app, "events", ("No.", "Started", "Test name", "Rows", "Operator", "Instrument"))
            blank_event()


def blank_event() -> None:
    """The column widths are read from the first row, so there must always be one."""
    with dpg.table_row(parent="events"):
        for _ in WIDTHS["events"]:
            dpg.add_text("")


def _device(app, px) -> None:
    s = app.settings
    with dpg.tab(label="Device"):
        def setting(label, add, value, low, high, **options):
            with dpg.group(horizontal=True, xoffset=px(102)):
                dpg.add_text(label)
                add(default_value=value, min_value=low, max_value=high, min_clamped=True, max_clamped=True, width=px(104),
                    callback=app.on_setting, **options)

        with dpg.group(horizontal=True, tag="row_device"):
            with dpg.group(horizontal=True, tag="row_address"):
                setting("Address", dpg.add_input_int, s.address, 1, 127, tag="address")
                setting("Timeout (s)", dpg.add_input_float, s.timeout, 0.05, 5, tag="timeout", step=0.05, format="%.2f")
            with dpg.group(horizontal=True, tag="row_retries"):
                setting("Retries", dpg.add_input_int, s.retries, 0, 5, tag="retries")
                setting("dP/dt window (s)", dpg.add_input_float, s.slope_window, 0.5, 60, tag="slope", step=0.5, format="%.1f")
        with dpg.group(horizontal=True, tag="row_unit"):
            with dpg.group(horizontal=True, xoffset=px(102)):
                dpg.add_text("Device unit")
                dpg.add_combo(UNITS, tag="device_unit", default_value=s.device_unit, width=px(104), callback=app.on_device_unit)
            dpg.add_checkbox(label="Checked at a known pressure", tag="confirm", callback=app.on_confirm)
        dpg.add_text("", tag="unit_note", color=theme.MUTED, wrap=0)
        dpg.add_text("No device connected", tag="identity", color=theme.MUTED, wrap=0)
        dpg.add_text(f"Database: {app.store.path}", color=theme.MUTED, wrap=0)


def _settings(app) -> None:
    s = app.settings
    with dpg.tab(label="Settings", tag="tab_settings"):
        dpg.add_checkbox(label="Simulation Mode", tag="simulate", default_value=s.simulate, callback=app.on_simulate)
        dpg.add_checkbox(label="Simulate faults", tag="faults", default_value=s.faults, callback=app.on_setting)
        dpg.add_text("Simulation can be changed while disconnected.", color=theme.MUTED, wrap=0)
        dpg.add_button(label="Reset Column Sizes", tag="reset_columns", callback=app.on_reset_columns)
