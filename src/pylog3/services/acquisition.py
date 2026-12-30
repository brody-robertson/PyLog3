# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
"""Polling thread. Owns the driver; never touches the UI."""

import logging
import threading
import time
from collections.abc import Callable
from datetime import datetime

from pylog3.core.models import Identity, LinkState, Sample
from pylog3.drivers.base import Driver, DriverError, LinkError

log = logging.getLogger(__name__)
MAX_FAILURES = 5  # consecutive bad polls before the port is reopened


class Acquisition(threading.Thread):
    """Calls on_sample(Sample) and on_event(LinkState, message, Identity | None).

    The final event is always DISCONNECTED or ERROR, sent after the port closes.
    """

    def __init__(
        self,
        driver: Driver,
        interval: float,
        on_sample: Callable[[Sample], None],
        on_event: Callable[[LinkState, str, Identity | None], None],
        first_backoff: float = 0.5,
    ):
        super().__init__(name="acquisition", daemon=True)
        self.driver = driver
        self.interval = interval
        self._on_sample = on_sample
        self._on_event = on_event
        self._first_backoff = first_backoff
        self._halt = threading.Event()

    def stop(self) -> None:
        self._halt.set()

    def run(self) -> None:
        final = (LinkState.DISCONNECTED, "Disconnected")
        try:
            self._run()
        except DriverError as exc:
            final = (LinkState.ERROR, str(exc))
        except Exception as exc:
            log.exception("acquisition failed")
            final = (LinkState.ERROR, f"Unexpected error: {exc}")
        finally:
            self.driver.close()
            self._on_event(*final, None)

    def _run(self) -> None:
        self._on_event(LinkState.CONNECTING, "Connecting", None)
        self.driver.open()
        identity = self.driver.identify()
        self._on_event(LinkState.CONNECTED, f"{identity.model} SN {identity.serial}", identity)
        failures = 0
        due = time.monotonic()
        while not self._halt.is_set():
            unit = self.driver.device_unit
            try:
                psi = self.driver.read_psi()
            except DriverError as exc:
                failures += 1
                self._emit(None, unit, f"GAP: {exc}")
                if isinstance(exc, LinkError) or failures >= MAX_FAILURES:
                    self._reconnect(str(exc), identity)
                    failures = 0
            else:
                failures = 0
                self._emit(psi, unit, "OK")
            # Fixed schedule, so the interval does not drift. If a poll overran,
            # skip the missed slots instead of firing a burst.
            due += self.interval
            now = time.monotonic()
            if due < now:
                due = now
            self._halt.wait(due - now)

    def _emit(self, psi: float | None, unit: str, status: str) -> None:
        self._on_sample(
            Sample(datetime.now().astimezone(), time.monotonic(), psi, unit, self.driver.source, status, self.driver.step)
        )

    def _reconnect(self, reason: str, expected: Identity) -> None:
        delay = self._first_backoff
        while not self._halt.is_set():
            self._on_event(LinkState.RECONNECTING, f"Reconnecting: {reason}", None)
            self.driver.close()
            if self._halt.wait(delay):
                return
            delay = min(delay * 2, 10.0)
            try:
                self.driver.open()
                found = self.driver.identify()
            except DriverError as exc:
                reason = str(exc)
                continue
            if found.serial != expected.serial:
                raise LinkError(
                    f"A different module (SN {found.serial}) was connected. Press Connect to use it."
                )
            self._on_event(LinkState.CONNECTED, f"Reconnected to SN {found.serial}", found)
            return
