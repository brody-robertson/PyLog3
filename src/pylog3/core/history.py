# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
"""Plot history. The CSV holds every sample; this holds enough to draw."""

from array import array
from bisect import bisect_left
from collections import deque

NAN = float("nan")


def reduce_minmax(t, v, start: int, stop: int, bucket: int) -> tuple[array, array]:
    """Keep each bucket's min and max, in time order, so spikes survive."""
    out_t, out_v = array("d"), array("d")
    for i in range(start, stop, bucket):
        chunk = v[i : min(i + bucket, stop)]
        a, b = sorted((chunk.index(min(chunk)), chunk.index(max(chunk))))
        for k in (a, b) if a != b else (a,):
            out_t.append(t[i + k])
            out_v.append(chunk[k])
    return out_t, out_v


class History:
    def __init__(self, max_samples: int = 400_000):
        self.max_samples = max_samples
        self.clear()

    def clear(self) -> None:
        self._t, self._v = array("d"), array("d")
        self._gaps: deque[float] = deque(maxlen=5000)

    def __len__(self) -> int:
        return len(self._t)

    @property
    def last_time(self) -> float:
        return self._t[-1] if self._t else 0.0

    def add(self, t: float, psi: float) -> None:
        if len(self._t) >= self.max_samples:
            half = len(self._t) // 2
            old_t, old_v = reduce_minmax(self._t, self._v, 0, half, 4)
            self._t, self._v = old_t + self._t[half:], old_v + self._v[half:]
        self._t.append(t)
        self._v.append(psi)

    def gap(self, t: float) -> None:
        # One marker per outage is enough to break the line.
        if self._t and (not self._gaps or self._gaps[-1] < self._t[-1]):
            self._gaps.append(t)

    def nearest(self, t: float) -> tuple[float, float] | None:
        if not self._t:
            return None
        i = bisect_left(self._t, t)
        if i == len(self._t) or (i and t - self._t[i - 1] <= self._t[i] - t):
            i -= 1
        return self._t[i], self._v[i]

    def view(self, t_min: float, max_points: int = 2000) -> tuple[list, list]:
        """Points from t_min on, reduced to roughly max_points, NaN at gaps."""
        n = len(self._t)
        lo = max(0, bisect_left(self._t, t_min) - 1)
        if n - lo <= max_points:
            xs, ys = self._t[lo:].tolist(), self._v[lo:].tolist()
        else:
            bucket = 2
            while (n - lo) * 2 / bucket > max_points:
                bucket *= 2
            lo -= lo % bucket  # fixed bucket edges stop the trace shimmering
            rt, rv = reduce_minmax(self._t, self._v, lo, n, bucket)
            xs, ys = rt.tolist(), rv.tolist()
            if xs[-1] != self._t[-1]:  # always show the newest sample
                xs.append(self._t[-1])
                ys.append(self._v[-1])
        for g in self._gaps:
            if xs and xs[0] < g < xs[-1]:
                i = bisect_left(xs, g)
                xs.insert(i, g)
                ys.insert(i, NAN)
        return xs, ys
