# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
from dataclasses import dataclass
from datetime import datetime
from enum import Enum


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

    def warning(self, raw_psi: float) -> str:
        """"over" at or above the maximum pressure, "near" within 5,000 psi of it, else "".

        On a transducer under 10,000 psi that would be most of the range, so "near" is its top sixth.
        """
        top = self.maximum or 0
        if top <= 0:
            return ""
        if raw_psi >= top * (1 - 1e-6):  # unit conversions round a little
            return "over"
        return "near" if raw_psi >= top - (5000 if top >= 10_000 else top / 6) else ""
