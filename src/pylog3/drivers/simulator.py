# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
"""Synthetic 30,000 psi pressure test."""

import random
import time

from pylog3.core.models import Identity
from pylog3.drivers.base import LinkError, ReadTimeout

MAXIMUM = 30_000
# (duration s, end pressure psi); pressure moves linearly within a step. It goes just over the
# maximum for a few seconds, to show the warning.
PROFILE = (
    (4, 0), (12, 10_000), (8, 9_985), (12, 20_000), (8, 19_965),
    (14, 30_050), (30, 29_700), (6, 0), (6, 0),
)
CYCLE = sum(d for d, _ in PROFILE)


def profile_pressure(t: float) -> float:
    t %= CYCLE
    start = 0.0
    for duration, end in PROFILE:
        if t < duration:
            return start + (end - start) * t / duration
        t -= duration
        start = end
    return start


class Simulator:
    source = "SIMULATED"
    step = 0.1  # like a real 30,000 psi module

    def __init__(self, faults: bool = False, noise_psi: float = 2.5, seed=None, clock=time.monotonic):
        self.device_unit = "PSI"
        self.faults = faults
        self._noise = noise_psi
        self._rng = random.Random(seed)
        self._clock = clock
        self._t0: float | None = None

    def open(self) -> None:
        if self._t0 is None:  # keep the profile running across reconnects
            self._t0 = self._clock()

    def identify(self) -> Identity:
        return Identity("Simulator", "SIM-30K", "", f"0 to {MAXIMUM:,} psi", "gauge", "PSI", simulated=True,
                        maximum=MAXIMUM)

    def read_psi(self) -> float:
        if self.faults:
            roll = self._rng.random()
            if roll < 0.003:
                raise LinkError("simulated unplug")
            if roll < 0.02:
                raise ReadTimeout("simulated timeout")
        return round(profile_pressure(self._clock() - self._t0) + self._rng.gauss(0, self._noise), 1)

    def close(self) -> None:
        pass
