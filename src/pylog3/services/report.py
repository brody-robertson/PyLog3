# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
"""One landscape page per calibration event: details, statistics and a large graph."""

import math
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path

from pylog3 import __version__
from pylog3.core.history import History
from pylog3.core.units import fmt, from_psi
from pylog3.services.pdf import LETTER, Page, fit, text_width, wrap
from pylog3.services.store import Store

INK, SOFT, MUTED, GRID, AXIS = "#0b0b0b", "#52514e", "#898781", "#e1e0d9", "#c3c2b7"
TRACE, TILE, WARNING = "#2a78d6", "#f4f4f1", "#b42318"
LEFT, RIGHT = 40, 752


@dataclass
class Summary:
    """Statistics over every reading, on tared PSI values."""

    step: float  # sets the decimals: see core/units.py
    count: int = 0
    gaps: int = 0
    paused: bool = False
    average: float = 0.0
    first: float = 0.0
    last: float = 0.0
    minimum: tuple[float, float] = (0.0, 0.0)  # elapsed seconds, psi
    maximum: tuple[float, float] = (0.0, 0.0)
    duration: float = 0.0
    unit: str = "PSI"  # the last one used
    units: list[str] = field(default_factory=list)
    tares: list[float] = field(default_factory=list)
    history: History = field(default_factory=History)


def summarize(samples, step: float) -> Summary:
    s, previous, usual = Summary(step), None, None
    for _, _, _, t, raw, tare, unit, _, _ in samples:
        if previous is not None:
            now = t - previous
            # A stop and restart leaves no rows, only a jump in time.
            if usual is not None and now > 1.5 and now > 3 * usual:
                s.paused = True
                s.history.gap(t - now / 2)
            usual = now
        previous = s.duration = t
        s.unit = unit
        if unit not in s.units:
            s.units.append(unit)
        if tare not in s.tares and len(s.tares) < 10:
            s.tares.append(tare)
        if raw is None:
            s.gaps += 1
            s.history.gap(t)
            continue
        psi = raw - tare
        if not s.count:
            s.first, s.minimum, s.maximum = psi, (t, psi), (t, psi)
        s.count += 1
        s.average += (psi - s.average) / s.count
        s.last = psi
        if psi < s.minimum[1]:
            s.minimum = (t, psi)
        if psi > s.maximum[1]:
            s.maximum = (t, psi)
        s.history.add(t, psi)
    return s


def write_report(store: Store, event, step: float, target: Path) -> None:
    s = summarize(store.samples(event["id"], event["row_count"]), step)
    if not s.count:
        raise ValueError(f"Cal Event {event['id']} has no readings to report")
    page = Page(LETTER[::-1])
    y = _header(page, event)
    y = _details(page, event, s, y)
    y = _statistics(page, s, y)
    _graph(page, s, LEFT + 50, 74, RIGHT - 24, y - 30)
    _footer(page, s)
    target.write_bytes(page.to_bytes(f"Pressure Test Report - {event['name']} - Cal Event {event['id']}"))


def time_scale(duration: float) -> tuple[float, str]:
    """Seconds per axis unit, and its name."""
    return (1, "s") if duration <= 180 else (60, "min") if duration <= 7200 else (3600, "h")


def ticks(low: float, high: float, target: int) -> list[float]:
    """Round values between low and high, about target of them."""
    rough = (high - low) / target
    power = 10 ** math.floor(math.log10(rough))
    step = next(m * power for m in (1, 2, 5, 10) if m * power >= rough * 0.999)
    return [n * step for n in range(math.ceil(low / step - 1e-9), math.floor(high / step + 1e-9) + 1)]


def _label(value: float, values: list[float]) -> str:
    step = values[1] - values[0] if len(values) > 1 else 1
    return f"{value + 0.0:,.{max(0, -math.floor(math.log10(step) + 1e-9))}f}"


def _when(stamp: str | None) -> str:
    return stamp[:19].replace("T", " ") if stamp else ""


def _header(page: Page, event) -> float:
    page.text(LEFT, 566, "Pressure Test Report", 17, bold=True)
    page.text(LEFT, 550, fit(event["name"], 11, 440, True), 11, SOFT, bold=True)
    page.text(RIGHT, 567, f"Cal Event {event['id']}", 12, SOFT, align="right")
    if event["simulated"]:
        page.text(RIGHT, 550, "SIMULATED DATA - not a real measurement", 10, WARNING, True, "right")
    page.line(LEFT, 542, RIGHT, 542, AXIS, 0.75)
    return 542


def _details(page: Page, event, s: Summary, y: float) -> float:
    rows = (
        (("Started", _when(event["started"])), ("Duration", str(timedelta(seconds=round(s.duration)))),
         ("Instrument", event["model"]), ("Firmware", event["firmware"])),
        (("Ended", _when(event["last_reading"])), ("Operator", event["operator"]),
         ("Serial no.", event["serial"]), ("Range", event["range"])),
    )
    for row in rows:
        y -= 14
        for x, (label, value) in zip((LEFT, 222, 400, 580), row):
            page.text(x, y, label, 9, MUTED)
            page.text(x + 50, y, fit(value or "-", 9, 122), 9)
    if event["notes"].strip():
        for i, line in enumerate(wrap(event["notes"], 9, RIGHT - LEFT - 50, 2)):
            y -= 14 if i == 0 else 11
            if i == 0:
                page.text(LEFT, y, "Notes", 9, MUTED)
            page.text(LEFT + 50, y, line, 9)
    return y - 10


def _statistics(page: Page, s: Summary, y: float) -> float:
    per, name = time_scale(s.duration)
    unit = s.unit
    at = lambda t: f"at {t / per:,.{1 if per == 1 else 2}f} {name}"  # noqa: E731
    y -= 44
    page.box(LEFT, y, RIGHT - LEFT, 44, TILE)
    large = (("Maximum", s.maximum[1], at(s.maximum[0])), ("Minimum", s.minimum[1], at(s.minimum[0])),
             ("Average", s.average, "all readings"))
    for i, (label, value, note) in enumerate(large):
        x = LEFT + 10 + i * 130
        page.text(x, y + 31, label, 8, SOFT)
        page.text(x + 48, y + 31, note, 8, MUTED)
        number = fmt(value, unit, s.step)
        page.text(x, y + 11, number, 15, bold=True)
        page.text(x + 3 + text_width(number, 15, True), y + 11, unit, 9, SOFT)
    small = ((f"Start ({unit})", fmt(s.first, unit, s.step)), (f"End ({unit})", fmt(s.last, unit, s.step)),
             (f"Change ({unit})", f"{'+' if s.last > s.first else ''}{fmt(s.last - s.first, unit, s.step)}"),
             ("Readings", f"{s.count:,}"), ("Missed", f"{s.gaps:,}"))
    for i, (label, value) in enumerate(small):
        x = LEFT + 404 + i * 64
        page.text(x, y + 31, label, 8, SOFT)
        page.text(x, y + 12, value, 10)
    return y


def _graph(page: Page, s: Summary, x0: float, y0: float, x1: float, y1: float) -> None:
    per, name = time_scale(s.duration)
    unit = s.unit
    times, values = s.history.view(0, 3000)
    low, high = from_psi(s.minimum[1], unit), from_psi(s.maximum[1], unit)
    pad = (high - low) * 0.08 or max(abs(high) * 0.01, 0.01)
    low, high, end = low - pad, high + pad, max(s.duration, 0.1) / per
    px = lambda t: x0 + (x1 - x0) * t / end  # noqa: E731
    py = lambda v: y0 + (y1 - y0) * (v - low) / (high - low)  # noqa: E731

    page.text(LEFT, y1 + 12, f"Pressure ({unit})", 9, SOFT)
    marks = ticks(low, high, 10)
    for v in marks:
        page.line(x0, py(v), x1, py(v), GRID)
        page.text(x0 - 6, py(v) - 3, _label(v, marks), 8, MUTED, align="right")
    marks = ticks(0, end, 12)
    for t in marks:
        page.line(px(t), y0, px(t), y0 - 3, AXIS)
        page.text(px(t), y0 - 13, _label(t, marks), 8, MUTED, align="center")
    page.line(x0, y0, x1, y0, AXIS, 0.75)
    page.text((x0 + x1) / 2, y0 - 26, f"Elapsed time ({name})", 9, SOFT, align="center")

    average = py(from_psi(s.average, unit))
    page.line(x0, average, x1, average, MUTED, 0.75, "3 3")
    page.text(x1 + 5, average - 3, "Avg", 8, SOFT)

    part: list[tuple[float, float]] = []
    for t, psi in zip(times, values):
        if math.isnan(psi):  # missed readings or a pause
            page.curve(part, TRACE)
            part = []
        else:
            part.append((px(t / per), py(from_psi(psi, unit))))
    page.curve(part, TRACE)

    for word, (t, psi), below in (("Max", s.maximum, False), ("Min", s.minimum, True)):
        x, y = px(t / per), py(from_psi(psi, unit))
        page.dot(x, y, "#ffffff", 4)
        page.dot(x, y, TRACE, 2.75)
        text = f"{word} {fmt(psi, unit, s.step)}"
        half = text_width(text, 8, True) / 2
        x, y = min(max(x, x0 + half + 2), x1 - half), y + (-14 if below else 7)
        page.box(x - half - 1, y - 1.5, 2 * half + 2, 8.5, "#ffffff")  # keep grid lines off the label
        page.text(x, y, text, 8, INK, True, "center")


def _footer(page: Page, s: Summary) -> None:
    notes = []
    if any(s.tares):
        values = ", ".join(fmt(t, s.unit, s.step) for t in s.tares)
        notes.append(f"Pressures are after tare ({values} {s.unit}).")
    if len(s.units) > 1:
        notes.append(f"Displayed unit changed during the event ({', '.join(s.units)}); this report uses {s.unit}.")
    if s.gaps or s.paused:
        notes.append("Breaks in the line are missed readings or pauses in logging.")
    page.text(LEFT, 34, fit(" ".join(notes), 8, RIGHT - LEFT), 8, SOFT)
    page.text(LEFT, 22, f"PyLog3 {__version__}", 8, MUTED)
    page.text(RIGHT, 22, f"Report created {datetime.now():%Y-%m-%d %H:%M}", 8, MUTED, align="right")
