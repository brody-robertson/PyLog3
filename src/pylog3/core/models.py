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
        """"red" within 15% of the maximum pressure or above it, "yellow" within 25%, else ""."""
        if not self.maximum or self.maximum <= 0:
            return ""
        share = raw_psi / self.maximum + 1e-6  # unit conversions round a little
        return "red" if share >= 0.85 else "yellow" if share >= 0.75 else ""
