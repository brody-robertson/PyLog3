# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
import math

import pytest

from pylog3.core import units
from pylog3.core.history import History
from pylog3.core.stats import SessionStats


@pytest.mark.parametrize("unit,value", [
    ("PSI", 14.6959488), ("bar", 1.01325), ("kPa", 101.325),
    ("MPa", 0.101325), ("mmHg", 760.0), ("inH2O", 406.7825),
])
def test_one_atmosphere(unit, value):
    assert units.to_psi(value, unit) == pytest.approx(14.6959488, rel=1e-5)
    assert units.from_psi(units.to_psi(value, unit), unit) == pytest.approx(value)


def test_stats_and_slope():
    s = SessionStats()
    for i in range(50):
        s.add(100 + i * 0.1, 5.0 * i)
    assert (s.count, s.minimum, s.maximum) == (50, 0, 245)
    assert s.average == pytest.approx(122.5)
    assert s.rate == pytest.approx(50.0)
    assert s.elapsed == pytest.approx(4.9)
    s.gap()
    assert s.rate is None and s.count == 50


def test_average_rate_and_count_cover_logged_readings_only():
    s = SessionStats()
    s.add(0, 900, logged=False)
    s.add(1, 100, logged=False)
    assert (s.minimum, s.maximum) == (100, 900)
    assert (s.average, s.rate, s.count, s.elapsed) == (None, None, 0, 0)
    s.add(2, 10)
    s.add(3, 20)
    assert (s.average, s.rate, s.count, s.elapsed) == (15, 10, 2, 1)
    s.add(4, 500, logged=False)  # logging stopped
    assert (s.average, s.rate, s.count, s.elapsed) == (15, None, 2, 1)
    s.add(9, 30)  # resumed: no rate across the pause
    assert (s.average, s.rate, s.count) == (20, None, 3)


def test_slope_with_polling_slower_than_window():
    s = SessionStats(slope_window=2)
    for i in range(4):
        s.add(i * 10, i * 30)
    assert s.rate == pytest.approx(3.0)


def test_spike_survives_view_and_compaction():
    h = History(max_samples=10_000)
    for i in range(35_000):
        h.add(i * 0.1, 99_999.0 if i == 1234 else float(i % 7))
    assert len(h) <= 10_000
    xs, ys = h.view(0, 2000)
    assert len(xs) <= 2100 and max(ys) == 99_999.0
    assert xs == sorted(xs) and xs[-1] > 3499


def test_gap_breaks_line_once():
    h = History()
    h.add(0, 1); h.gap(1); h.gap(2); h.add(3, 1)
    xs, ys = h.view(0)
    assert xs == [0, 1, 3] and math.isnan(ys[1])


def test_nearest():
    h = History()
    assert h.nearest(1) is None
    for t in range(5):
        h.add(t, t * 10)
    assert h.nearest(2.4) == (2, 20)
    assert h.nearest(2.6) == (3, 30)
    assert h.nearest(99) == (4, 40)
    assert h.nearest(-9) == (0, 0)
