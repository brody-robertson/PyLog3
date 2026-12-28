# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
from collections import deque


class SessionStats:
    """Running statistics on tared PSI values.

    Minimum and maximum follow every reading. The rest cover logged readings only.
    """

    def __init__(self, slope_window: float = 2.0):
        self.slope_window = slope_window
        self.reset()

    def reset(self) -> None:
        self.count = 0
        self.minimum: float | None = None
        self.maximum: float | None = None
        self.average: float | None = None
        self._first = self._last = 0.0
        self._recent: deque[tuple[float, float]] = deque()

    def add(self, mono: float, psi: float, logged: bool = True) -> None:
        self.minimum = psi if self.minimum is None else min(self.minimum, psi)
        self.maximum = psi if self.maximum is None else max(self.maximum, psi)
        if not logged:
            self._recent.clear()  # no rate, and none across a pause
            return
        if self.count == 0:
            self._first = mono
            self.average = psi
        else:
            self.average += (psi - self.average) / (self.count + 1)
        self.count += 1
        self._last = mono
        self._recent.append((mono, psi))
        # Always keep two points so slow polling still yields a rate.
        while len(self._recent) > 2 and mono - self._recent[0][0] > self.slope_window:
            self._recent.popleft()

    def gap(self) -> None:
        """Do not compute a rate across missing data."""
        self._recent.clear()

    @property
    def elapsed(self) -> float:
        return self._last - self._first if self.count else 0.0

    @property
    def rate(self) -> float | None:
        """Least-squares slope in PSI per second."""
        n = len(self._recent)
        if n < 2:
            return None
        t_mean = sum(t for t, _ in self._recent) / n
        p_mean = sum(p for _, p in self._recent) / n
        den = sum((t - t_mean) ** 2 for t, _ in self._recent)
        if den == 0:
            return None
        return sum((t - t_mean) * (p - p_mean) for t, p in self._recent) / den
