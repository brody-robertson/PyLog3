# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
from typing import Protocol

from pylog3.core.models import Identity


class DriverError(Exception):
    """A single read failed; the link may still be good."""


class ReadTimeout(DriverError):
    pass


class ProtocolError(DriverError):
    pass


class LinkError(DriverError):
    """The port is gone or unusable and must be reopened."""


class Driver(Protocol):
    device_unit: str
    source: str
    step: float  # smallest change the last reading could show, in PSI

    def open(self) -> None: ...
    def identify(self) -> Identity: ...
    def read_psi(self) -> float: ...
    def close(self) -> None: ...
