# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
"""Main-thread controller. Worker threads only put items on self.inbox."""

import logging
import os
import queue
import sqlite3
import threading
import time
from dataclasses import asdict
from datetime import datetime, timedelta
from pathlib import Path

import dearpygui.dearpygui as dpg
from serial.tools import list_ports

from pylog3 import __version__
from pylog3.config import APP_DIR, Settings, database_path, documents_folder
from pylog3.core import units
from pylog3.core.history import History
from pylog3.core.models import UNDERPRESSURE, Identity, LinkState, Sample
from pylog3.core.stats import SessionStats
from pylog3.drivers.additel161 import BAUD_RATES, Additel161, Module, ProtocolConfig, scan_modules
from pylog3.drivers.simulator import Simulator
from pylog3.services.acquisition import Acquisition
from pylog3.services.exporter import export, export_name
from pylog3.services.logger import COLUMNS, EventLogger
from pylog3.services.store import Store
from pylog3.ui import native, panels, theme

log = logging.getLogger(__name__)
STATE_COLORS = {
    LinkState.DISCONNECTED: theme.GRAY, LinkState.CONNECTING: theme.AMBER, LinkState.CONNECTED: theme.GREEN,
    LinkState.RECONNECTING: theme.AMBER, LinkState.ERROR: theme.RED,
}
PRESSURE_COLORS = {"": theme.CYAN, "yellow": theme.YELLOW}  # by Identity.warning, else red
ALARMS = {"over": "Exceeding rated pressure", "under": "Underpressure"}  # by Identity.warning
ALARM_HOLD = 3  # seconds an alert goes on once the pressure is back to normal, so that a short peak is seen


class App:
    def __init__(self, settings_path: Path = APP_DIR / "settings.json", database: Path | None = None):
        self.settings_path = settings_path
        self.settings = Settings.load(settings_path)
        self.inbox: queue.SimpleQueue = queue.SimpleQueue()
        self.store = Store(database or database_path())
        self.logger = EventLogger(self.store, lambda kind, text: self.inbox.put((f"log_{kind}", text)))
        self.acq: Acquisition | None = None
        self.state = LinkState.DISCONNECTED
        self.identity: Identity | None = None
        self.stats = SessionStats(self.settings.slope_window)
        self.history = History()
        self.latest: Sample | None = None
        self.alarm: tuple[str, Sample] | None = None  # while an alert flashes: which one, and the last reading that called for it
        self.origin: Sample | None = None  # defines plot time zero
        self.tare = 0.0
        self.step = 0.1  # smallest change the transducer shows, in PSI
        self.paused = False
        self.modules: dict[str, Module] = {}  # by label, from the last scan
        self.busy: set[str] = set()  # background jobs in progress
        self.messages: list[str] = []
        self._plot_dirty = self._text_dirty = True
        self._plot_due = self._text_due = 0.0
        self.selected: int | None = None  # recording chosen for export
        self.open_report = False  # show the next finished report in the PDF viewer
        self._table_rows = -1
        self.scale = 1.0
        self.window = None  # its Windows handle
        self.layout = "layout"  # or "narrow": which widths the halves of the window use
        self.widths: dict[str, list | None] = {}  # table -> column widths in the last frame, None if set but not drawn yet
        self._saved: dict | None = None  # settings as last written
        self._save_due = 0.0

    # ---------------------------------------------------------------- lifecycle
    def run(self, on_frame=None) -> None:
        self.scale = native.enable_dpi()
        dpg.create_context()
        try:
            # Callbacks run in our loop, so all state stays on this thread.
            dpg.configure_app(manual_callback_management=True)
            theme.load_fonts(self.scale)
            theme.build_themes(self.scale)
            panels.build(self)
            dpg.create_viewport(title=f"PyLog3 {__version__}", **native.opening_place(self.settings.window, self.scale))
            dpg.setup_dearpygui()
            dpg.show_viewport()
            self.window = native.find_window(dpg.get_viewport_title())
            native.style_window(self.window)
            dpg.set_primary_window("main", True)
            self.on_simulate()  # names the simulator, or looks for transducers
            self.refresh_events()
            self.refresh_controls()
            dpg.render_dearpygui_frame()  # everything gets its size here, and it would undo a maximized start
            if self.settings.maximized:
                native.maximize(self.window)
            while dpg.is_dearpygui_running():
                self._guard(self._layout)
                self._guard(self._callbacks)
                self._guard(self._drain)
                self._guard(self._draw)
                if on_frame:
                    on_frame(self)
                dpg.render_dearpygui_frame()
        finally:
            self.shutdown()
            dpg.destroy_context()

    def shutdown(self) -> None:
        """Stop polling first, then let the logger write what is queued."""
        if self.acq:
            self.acq.stop()
            self.acq.join(15)
        self.logger.close(40)
        self.save_settings()

    def save_settings(self) -> None:
        """Called every two seconds too, as Windows can shut down without closing PyLog3 first."""
        self._save_due = time.monotonic() + 2
        state = asdict(self.settings)
        if state != self._saved:
            self._saved = state
            self.settings.save(self.settings_path)

    def _layout(self) -> None:
        """Runs right after a frame: fit the panels, and keep track of what the user moves."""
        for table in filter(dpg.is_item_visible, panels.TABLES):
            panels.follow_columns(self, table)
        panels.fit(self)
        native.note_place(self.window, self.settings)
        if time.monotonic() >= self._save_due:
            self.save_settings()

    def on_reset_columns(self) -> None:
        self.settings.columns = {}
        for table in panels.TABLES:
            panels.place_columns(self, table)

    def _guard(self, step) -> None:
        try:
            step()
        except Exception as exc:  # a UI bug must not end a running test
            log.exception("UI step failed")
            self.alert(f"Internal error: {exc}")

    def _callbacks(self) -> None:
        for job in dpg.get_callback_queue() or ():
            self._guard(lambda: dpg.run_callbacks([job]))

    def _background(self, name: str, work) -> None:
        """Run work() off the UI thread; its result arrives as (name, result, error)."""
        if name in self.busy:
            return
        self.busy.add(name)

        def target():
            try:
                self.inbox.put((name, work(), None))
            except Exception as exc:
                log.warning("%s failed", name, exc_info=True)
                self.inbox.put((name, None, exc))

        threading.Thread(target=target, name=name, daemon=True).start()
        self.refresh_controls()

    # ------------------------------------------------------------------- inbox
    def _drain(self) -> None:
        for _ in range(5000):  # bounded, so a backlog cannot stall a frame
            try:
                item = self.inbox.get_nowait()
            except queue.Empty:
                return
            if item[0] == "sample":
                self._sample(*item[1:])
            else:
                getattr(self, f"_got_{item[0]}")(*item[1:])

    def _sample(self, s: Sample, event_id: int | None) -> None:
        if self.origin is None:
            self.origin = s
        t = s.mono - self.origin.mono
        if s.raw_psi is None:
            self.history.gap(t)
            self.stats.gap()
            self.latest = None  # never show an old value as current
        elif s.device_unit != self.driver_unit:
            return  # converted before the user changed the device unit
        else:
            self.latest, self.step = s, s.step
            level = self._level()
            if level in ALARMS:
                if not self.alarm or self.alarm[0] != level:
                    self.say(f"{ALARMS[level]}: {self._fmt(s.raw_psi)} {self.settings.unit}")
                self.alarm = level, s
            elif self.alarm and s.mono - self.alarm[1].mono > ALARM_HOLD:  # a gap or a lost link does not end it
                self.alarm = None
            self.history.add(t, s.raw_psi)
            # A reading still queued from the previous event does not count for this one.
            logged = event_id is not None and event_id == self.logger.event.id
            self.stats.add(s.mono, s.raw_psi - self.tare, logged)
        self._plot_dirty = self._text_dirty = True

    def _got_link(self, state: LinkState, text: str, identity: Identity | None) -> None:
        self.state = state
        self.say(text)
        if identity:
            self.identity = identity
            parts = [f"{identity.model}  SN {identity.serial}"]
            parts += [f"{k}: {v}" for k, v in (("Firmware", identity.firmware), ("Range", identity.range),
                                              ("Type", identity.sensor_type)) if v]
            dpg.set_value("identity", "   ".join(parts))
            self._show_unit()
        if state in (LinkState.ERROR, LinkState.DISCONNECTED):
            self.acq = None
            self.latest = self.alarm = None
            if self.logger.active:
                self.logger.stop()
            if state is LinkState.ERROR:
                self.alert(text)
        elif state is not LinkState.CONNECTED:
            self.latest = None
        dpg.set_value("state", text)
        dpg.configure_item("lamp", color=STATE_COLORS[state], fill=STATE_COLORS[state])
        self._text_dirty = True
        self.refresh_controls()

    def _got_log_stopped(self, text: str) -> None:
        self.say(text)
        self._text_dirty = True
        self.refresh_events()
        self.refresh_controls()

    def _got_log_failed(self, text: str) -> None:
        self.alert(text)
        self._text_dirty = True
        self.refresh_controls()

    def _got_scan(self, result, error) -> None:
        self.busy.discard("scan")
        modules, problems = result or ([], [])
        self.modules = {m.label: m for m in modules}
        labels = list(self.modules)
        chosen = next((x for x in labels if self.modules[x].port == self.settings.port), labels[0] if labels else "")
        dpg.configure_item("port", items=labels)
        dpg.set_value("port", chosen or "No transducer found")
        if chosen:
            self.settings.port = self.modules[chosen].port
            self.say("Found " + ", ".join(f"{m.label} at {m.baud} baud" for m in modules))
        else:
            self.say("No transducer found. Check the cable, then press Scan Ports.")
        self.alert(f"Port scan failed: {error}" if error else
                   "" if modules or not problems else f"Could not check every port: {'; '.join(problems)}")
        self.refresh_controls()

    def _got_save_as(self, choice, error) -> None:
        self.busy.discard("save_as")
        event_id, target = choice or (None, None)
        if error:
            self.alert(f"Export failed: {error}")
        elif target:  # else cancelled
            self.settings.export_folder = str(target.parent)
            self.open_report = target.suffix.lower() == ".pdf"
            self.start_export(event_id, target)
        self.refresh_controls()

    def _got_export(self, path, error) -> None:
        self.busy.discard("export")
        if error:
            self.alert(f"Export failed: {error}")
        else:
            self.say(f"Exported {path}")
            dpg.set_value("export_status", f"Saved {path.name}")
            if self.open_report:
                try:
                    os.startfile(path)
                except OSError:  # no PDF viewer; the file is still saved
                    log.warning("Could not open %s", path, exc_info=True)
        self.open_report = False
        self.refresh_controls()

    # ---------------------------------------------------------------- callbacks
    @property
    def driver_unit(self) -> str:
        """Unit the device sends: its own word if it reports one, else the setting."""
        return self.identity.unit if self.identity and self.identity.unit else self.settings.device_unit

    def on_setting(self) -> None:
        s, get = self.settings, dpg.get_value
        if get("port") in self.modules:
            s.port = self.modules[get("port")].port
        s.interval, s.faults, s.operator = round(get("interval"), 2), get("faults"), get("operator")
        s.address, s.timeout, s.retries = get("address"), get("timeout"), get("retries")
        s.slope_window = self.stats.slope_window = get("slope")
        if self.acq:
            self.acq.interval = s.interval
        self.refresh_controls()

    def on_scan(self) -> None:
        """List only ports where a transducer answers a read-only question."""
        address, baud = self.settings.address, self.settings.scan_baud
        bauds = BAUD_RATES if baud == "Auto" else (int(baud),)
        self.modules = {}
        dpg.configure_item("port", items=[])
        dpg.set_value("port", "Looking for transducers...")
        self._background("scan", lambda: scan_modules(list_ports.comports(), address, bauds))

    def on_baud(self) -> None:
        self.settings.scan_baud = dpg.get_value("baud")
        self.on_scan()

    def on_simulate(self) -> None:
        self.settings.simulate = dpg.get_value("simulate")
        self.identity = None
        self._show_unit()
        if self.settings.simulate:
            dpg.configure_item("port", items=[])
            dpg.set_value("port", "Simulator (see Settings tab)")
            self.refresh_controls()
        else:
            self.on_scan()

    def on_connect(self) -> None:
        if self.acq:
            self.say("Disconnecting...")
            self.acq.stop()  # the final link event completes this
            self.refresh_controls()
            return
        s = self.settings
        if s.simulate:
            driver = Simulator(faults=s.faults)
        else:
            module = self.modules[dpg.get_value("port")]
            driver = Additel161(ProtocolConfig(module.port, module.baud, s.address, s.timeout, s.retries), s.device_unit)
        self.alert("")
        self.identity = None
        self._new_session()
        self.acq = Acquisition(driver, s.interval, self._from_worker,
                               lambda *event: self.inbox.put(("link", *event)))
        self.acq.start()
        self.refresh_controls()

    def _from_worker(self, sample: Sample) -> None:
        """Acquisition thread: log first, independent of the UI."""
        self.inbox.put(("sample", sample, self.logger.submit(sample)))

    def _new_session(self) -> None:
        self.history.clear()
        self.stats.reset()
        self.latest = self.origin = self.alarm = None
        self.tare = 0.0
        self._plot_dirty = self._text_dirty = True

    def on_unit(self) -> None:
        self.settings.unit = dpg.get_value("unit")
        self._plot_dirty = self._text_dirty = True

    def on_device_unit(self) -> None:
        self.settings.device_unit = dpg.get_value("device_unit")
        if self.acq and not self.settings.simulate:
            self.acq.driver.device_unit = self.settings.device_unit
            self._new_session()  # earlier values used the wrong conversion
        self._show_unit()
        self.refresh_controls()

    def _show_unit(self) -> None:
        reported = bool(self.identity and self.identity.unit)
        dpg.set_value("device_unit", self.driver_unit)
        dpg.set_value("confirm", reported or self._unit_confirmed())
        dpg.set_value("unit_note", "The device reports its own unit, so there is nothing to confirm." if reported else
                      "Most modules report their unit when connected. If one does not, logging stays off until "
                      "you check the reading against a known pressure and confirm the unit here.")

    def _unit_confirmed(self) -> bool:
        return bool(self.identity) and self.settings.confirmed_units.get(self.identity.serial) == self.settings.device_unit

    def on_confirm(self) -> None:
        if self.identity and not self.identity.unit:
            if dpg.get_value("confirm"):
                self.settings.confirmed_units[self.identity.serial] = self.settings.device_unit
            else:
                self.settings.confirmed_units.pop(self.identity.serial, None)
        self.refresh_controls()

    def on_tare(self) -> None:
        if self.latest:
            self._set_tare(self.latest.raw_psi)

    def on_untare(self) -> None:
        self._set_tare(0.0)

    def _set_tare(self, psi: float) -> None:
        self.tare = psi
        self.stats.reset()
        self._plot_dirty = self._text_dirty = True

    def on_reset(self) -> None:
        self.stats.reset()
        self._text_dirty = True

    def on_log(self) -> None:
        if self.logger.active:
            self.logger.stop()
        elif problem := self._log_problem() or self._resume_problem():
            self.alert(problem)
            return
        else:
            self.logger.resume(self.tare, self.settings.unit)
            self.alert("")
            self.say(f"Logging resumed in Recording {self.logger.event.id}")
        self._text_dirty = True
        self.refresh_controls()

    def on_new_event(self) -> None:
        """End the current recording, if any, and start logging into a new one."""
        name = dpg.get_value("test_name").strip()
        problem = self._log_problem() or ("" if name else "Enter a test name before starting a recording.")
        if problem:
            self.alert(problem)
            return
        details = {
            **asdict(self.identity), "name": name, "operator": dpg.get_value("operator").strip(),
            "notes": dpg.get_value("notes").strip(), "device_unit": self.driver_unit, "app_version": __version__,
            "started": datetime.now().astimezone().isoformat(timespec="milliseconds"),
        }
        try:
            event = self.logger.new_event(details, self.tare, self.settings.unit)
        except (sqlite3.Error, OSError) as exc:
            self.alert(f"Could not start a recording in {self.store.path}: {exc}")
            return
        self.stats.reset()  # statistics describe one recording
        self.alert("")
        self.say(f"Recording {event.id} started: {name}")
        self.selected = event.id
        self._table_rows = -1
        self._text_dirty = True
        self.refresh_events()
        self.refresh_controls()

    def _log_problem(self) -> str:
        if self.state is not LinkState.CONNECTED or not self.identity:
            return "Connect before logging."
        if not self.identity.unit and not self._unit_confirmed():
            return "Confirm the device unit on the Device tab before logging hardware data."
        return ""

    def _resume_problem(self) -> str:
        event = self.logger.event
        if event is None or event.device != (self.identity.serial, self.driver_unit):
            return "Press New Recording: this is a different module or device unit."
        return ""

    def refresh_events(self) -> None:
        try:
            events = self.store.events(dpg.get_value("search"))
        except (sqlite3.Error, OSError) as exc:
            self.alert(f"Cannot use the database {self.store.path}: {exc}")
            return
        if self.selected is None and events:
            self.selected = events[0]["id"]  # newest
        dpg.delete_item("events", children_only=True, slot=1)
        if not events:
            panels.blank_event()
        for e in events:
            instrument = f"{e['model']} {e['serial']}"
            with dpg.table_row(parent="events"):
                dpg.add_selectable(label=str(e["id"]), tag=f"event_{e['id']}", span_columns=True, user_data=e["id"],
                                   height=round(27 * self.scale), callback=self.on_select, default_value=e["id"] == self.selected)
                dpg.add_text(event_time(e))
                dpg.add_text(e["name"])
                dpg.add_text(f"{e['row_count']:,}", tag=f"event_rows_{e['id']}")
                dpg.add_text(e["operator"])
                dpg.add_text(instrument)
        self._guard(self._show_selected)

    def on_select(self, sender, app_data, user_data) -> None:
        self.selected = user_data
        for row in dpg.get_item_children("events", 1):
            item = dpg.get_item_children(row, 1)[0]
            dpg.set_value(item, dpg.get_item_user_data(item) == user_data)
        self._guard(self._show_selected)
        self.refresh_controls()

    def _show_selected(self) -> None:
        text = "No recordings yet"
        if self.selected:
            event = self.store.event(self.selected)
            text = f"Selected: #{event['id']}  {event_time(event)}"
        dpg.set_value("export_status", text)

    def on_export(self, sender, app_data, kind) -> None:
        """Ask where to save the selected recording."""
        try:
            event = self.store.event(self.selected)
        except (sqlite3.Error, OSError, LookupError) as exc:
            self.alert(f"Cannot export: {exc}")
            return
        self._guard(self._show_selected)  # instead of what was saved last
        title, label = panels.EXPORTS[kind]
        name, folder = f"{export_name(event)}.{kind}", self.settings.export_folder

        def ask():
            """Off the UI thread, so the readings keep coming. A network folder can take long to answer too."""
            place = folder if folder and Path(folder).is_dir() else str(documents_folder())  # none yet, or it is gone
            return event["id"], native.ask_save(self.window, title, place, name, label)

        self._background("save_as", ask)

    def start_export(self, event_id: int, target: Path) -> None:
        self._background("export", lambda: export(self.store, event_id, target))

    def on_plot_option(self) -> None:
        self._plot_dirty = True
        if not dpg.get_value("autofit"):
            dpg.set_axis_limits_auto("y")

    def on_pause(self) -> None:
        self.paused = not self.paused
        dpg.configure_item("pause", label="Resume Plot" if self.paused else "Pause Plot")
        dpg.bind_item_theme("pause", "button_amber" if self.paused else 0)
        if self.paused:  # unlock the axes so the user can pan and zoom
            dpg.set_axis_limits_auto("x")
            dpg.set_axis_limits_auto("y")
        self._plot_dirty = True

    def on_clear(self) -> None:
        self.history.clear()
        dpg.set_value("trace", [[], []])
        self._plot_dirty = True

    # ------------------------------------------------------------------ drawing
    def _fmt(self, psi: float | None) -> str:
        return units.fmt(psi, self.settings.unit, self.step)

    def say(self, text: str) -> None:
        log.info(text)
        self.messages = [*self.messages[-199:], f"{time.strftime('%H:%M:%S')}  {text}"]
        dpg.set_value("messages", "\n".join(reversed(self.messages)))

    def alert(self, text: str) -> None:
        """Show a red message that stays until the next successful action."""
        if text:
            self.say(text)
        dpg.set_value("alert", text)
        dpg.configure_item("alert", show=bool(text))

    def refresh_controls(self) -> None:
        idle, logging_on = self.acq is None, self.logger.active
        sim = self.settings.simulate
        hw_idle = idle and not sim and "scan" not in self.busy
        unit_known = bool(self.identity and self.identity.unit)
        enabled = {
            "port": hw_idle, "baud": hw_idle, "address": hw_idle, "timeout": hw_idle, "retries": hw_idle,
            "scan": hw_idle, "simulate": idle and "scan" not in self.busy,
            "faults": idle and sim, "interval": not logging_on,
            "connect": not idle or sim or (hw_idle and bool(self.modules)),
            "unit": not logging_on, "device_unit": not logging_on and not sim and not unit_known,
            "confirm": not logging_on and not sim and not unit_known and self.state is LinkState.CONNECTED,
            "tare": not logging_on and not idle, "untare": not logging_on,
            "new_event": self.state is LinkState.CONNECTED,
            "log": logging_on or (self.state is LinkState.CONNECTED and self.logger.event is not None),
            **dict.fromkeys(("export_pdf", "export_csv", "export_xlsx"),
                            self.selected is not None and not self.busy & {"export", "save_as"}),
        }
        for tag, value in enabled.items():
            dpg.configure_item(tag, enabled=value)
        connect = {LinkState.CONNECTED: "green", LinkState.ERROR: "red", LinkState.DISCONNECTED: "gray"}
        dpg.configure_item("connect", label="Connect" if idle else "Disconnect")
        dpg.bind_item_theme("connect", f"button_{connect.get(self.state, 'amber')}")
        dpg.configure_item("log", label="Resume Recording" if self.logger.event and not logging_on else "Stop Recording")
        dpg.bind_item_theme("log", "button_amber" if logging_on else 0)
        dpg.bind_item_theme("new_event", "button_cyan" if enabled["new_event"] else 0)
        dpg.configure_item("sim_badge", show=sim and not idle)

    def _draw(self) -> None:
        now = time.monotonic()
        self._draw_alarm(now)
        if self._text_dirty and now >= self._text_due:
            self._text_dirty, self._text_due = False, now + 0.05
            self._draw_text()
        if self._plot_dirty and not self.paused and now >= self._plot_due:
            self._plot_dirty = False
            self._draw_plot()
            # Never spend more than about 10% of the time redrawing.
            self._plot_due = now + max(0.033, 10 * (time.monotonic() - now))
        self._draw_hover()

    def _level(self) -> str:
        """Whether the pressure on the transducer is too high or too low. Tare does not change that, so it does not count."""
        if not self.latest or not self.identity:
            return ""
        return self.identity.warning(self.latest.raw_psi, self.settings.unit, self.step)

    def _draw_alarm(self, now: float) -> None:
        if self.alarm:
            level = self.alarm[0]
            limit, more = (UNDERPRESSURE, " or lower") if level == "under" else (self.identity.maximum, "")
            text = f"{ALARMS[level].upper()} ({self._fmt(limit)} {self.settings.unit}{more})"
            dpg.configure_item("alarm", label=text)
            # Once a second: more than three flashes a second can cause seizures.
            dpg.bind_item_theme("alarm", "alarm_on" if now % 1 < 0.5 else "alarm_off")
        dpg.configure_item("alarm", show=bool(self.alarm))

    def _draw_text(self) -> None:
        unit, st = self.settings.unit, self.stats
        text = self._fmt(self.latest.raw_psi - self.tare if self.latest else None)
        negative = self.latest and text.startswith("-")
        dpg.set_value("pressure", text)
        dpg.configure_item("pressure", color=theme.RED if negative else PRESSURE_COLORS.get(self._level(), theme.RED))
        dpg.set_value("tare_text", f"TARE ACTIVE: {self._fmt(self.tare)} {unit}" if self.tare else "Tare: off")
        dpg.configure_item("tare_text", color=theme.AMBER if self.tare else theme.MUTED)
        for tag, value in (("min", st.minimum), ("max", st.maximum), ("avg", st.average)):
            dpg.set_value(f"stat_{tag}", f"{self._fmt(value)} {unit}")
        dpg.set_value("stat_rate", f"{self._fmt(st.rate)} {unit}/s")
        dpg.set_value("stat_count", f"{st.count:,}")
        dpg.set_value("stat_time", str(timedelta(seconds=int(st.elapsed))))
        event = self.logger.event
        if event:
            state = "LOGGING" if self.logger.active else "Stopped"
            dpg.set_value("log_text", f"{state}: Recording {event.id}, {event.rows:,} rows\n{event.name}")
            if event.rows != self._table_rows and dpg.is_item_visible("tab_data"):
                self._table_rows = event.rows
                self._draw_table()
                self._text_due += 0.2  # the table is the costly part
            if dpg.does_item_exist(f"event_rows_{event.id}"):
                dpg.set_value(f"event_rows_{event.id}", f"{event.rows:,}")
        dpg.configure_item("log_text", color=theme.AMBER if self.logger.active else theme.MUTED)

    def _draw_table(self) -> None:
        rows = self.logger.recent()[::-1] or [("",) * len(COLUMNS)]
        for r in range(panels.TABLE_ROWS):
            dpg.configure_item(f"row_{r}", show=r < len(rows))
            if r < len(rows):
                for c, value in enumerate(rows[r][1:]):
                    # Time of day fits the column; the file has the full stamp.
                    dpg.set_value(f"cell_{r}_{c}", value[11:23] if c == 0 else value)

    def _draw_plot(self) -> None:
        unit = self.settings.unit
        window = panels.WINDOWS[dpg.get_value("window")]
        end = self.history.last_time
        xs, ys = self.history.view(end - window if window else 0.0)
        ys = [units.from_psi(y - self.tare, unit) for y in ys]
        dpg.set_value("trace", [xs, ys])
        dpg.configure_item("y", label=f"Pressure ({unit})")
        start = max(0.0, end - window) if window else (xs[0] if xs else 0.0)
        dpg.set_axis_limits("x", start, max(end, start + (min(window, 10) if window else 10)))
        if dpg.get_value("autofit"):
            seen = [y for x, y in zip(xs, ys) if x >= start and y == y]  # y == y skips NaN
            if seen:
                low, high = min(seen), max(seen)
                pad = max((high - low) * 0.06, abs(high) * 1e-4, units.from_psi(0.05, unit))
                dpg.set_axis_limits("y", low - pad, high + pad)

    def _draw_hover(self) -> None:
        """Label the reading under the mouse."""
        point = self.history.nearest(dpg.get_plot_mouse_pos()[0]) if self.origin and dpg.is_item_hovered("plot") else None
        if point:
            t, psi = point
            clock = self.origin.timestamp + timedelta(seconds=t)
            unit, psi = self.settings.unit, psi - self.tare
            text = f"{self._fmt(psi)} {unit}\n{t:.2f} s\n{clock:%H:%M:%S}.{clock.microsecond // 1000:03d}"
            dpg.configure_item("hover", label=text, default_value=(t, units.from_psi(psi, unit)))
        dpg.configure_item("hover", show=bool(point))


def event_time(event) -> str:
    return event["started"][:19].replace("T", " ")
