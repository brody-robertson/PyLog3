# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import dataclass
from datetime import datetime
from enum import Enum

from pylog3.core import units

UNDERPRESSURE = -8.0  # PSI. At this or lower, an alert flashes, whatever the transducer's range.


class LinkState(Enum):
    DISCONNECTED = "Disconnected"
    CONNECTING = "Connecting"
    CONNECTED = "Connected"
    RECONNECTING = "Reconnecting"
    ERROR = "Error"


@dataclass(frozen=True, slots=True)
class Sample:
    """One poll. raw_psi is None when the poll failed (a gap)."""

    timestamp: datetime  # timezone-aware wall clock
    mono: float  # monotonic seconds, used for all elapsed-time maths
    raw_psi: float | None  # before tare
    device_unit: str  # unit assumed when converting the device value
    source: str
    status: str = "OK"
    step: float = 0.1  # smallest change the transducer shows, in PSI


@dataclass(frozen=True, slots=True)
class Identity:
    model: str
    serial: str
    firmware: str = ""
    range: str = ""
    sensor_type: str = ""
    unit: str = ""  # as reported by the device; empty if it does not say
    simulated: bool = False
    maximum: float | None = None  # top of the range in PSI, if known

    def warning(self, raw_psi: float, unit: str, step: float) -> str:
        """"over" at the maximum pressure or above it, "red" within 15% of it, "yellow" within 25%,
        "under" at UNDERPRESSURE or below it, else "".

        The alerts for "over" and "under" name their limit in the unit shown. A reading that looks equal to it there
        counts as equal, even if the conversion left a small difference.
        """
        shown = lambda psi: round(units.from_psi(psi, unit), units.places(step, unit))  # noqa: E731
        if raw_psi < 0 and shown(raw_psi) <= shown(UNDERPRESSURE):
            return "under"
        if not self.maximum or self.maximum <= 0:
            return ""
        if shown(raw_psi) >= shown(self.maximum):
            return "over"
        share = raw_psi / self.maximum + 1e-9  # unit conversions round a little
        return "red" if share >= 0.85 else "yellow" if share >= 0.75 else ""
