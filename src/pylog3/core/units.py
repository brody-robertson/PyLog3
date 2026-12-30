# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
"""Pressure units. Everything inside the app is stored in PSI.

A step is the smallest change a transducer shows, in PSI: 0.1 if it sends 500.1.
Pressures are written with just enough decimals to show one step.
"""

import math

PASCALS = {
    "PSI": 6894.757293168361,
    "bar": 100_000.0,
    "kPa": 1_000.0,
    "MPa": 1_000_000.0,
    "inH2O": 249.08891,  # water at 4 C
    "mmHg": 133.322387415,
}
UNITS = tuple(PASCALS)
_BY_LOWER = {name.lower(): name for name in UNITS}


def to_psi(value: float, unit: str) -> float:
    return value if unit == "PSI" else value * PASCALS[unit] / PASCALS["PSI"]


def from_psi(psi: float, unit: str) -> float:
    return psi if unit == "PSI" else psi * PASCALS["PSI"] / PASCALS[unit]


def lookup(name: str) -> str | None:
    """Canonical unit name for a device-supplied string, or None."""
    return _BY_LOWER.get(name.strip().lower())


def places(step: float, unit: str) -> int:
    """Decimals needed to show one step in this unit."""
    return max(0, math.ceil(-math.log10(from_psi(step, unit)) - 1e-6))


def fmt(psi: float | None, unit: str, step: float, comma: str = ",") -> str:
    """The "z" keeps a tiny negative value from showing as -0.0."""
    return "---" if psi is None else f"{from_psi(psi, unit):z{comma}.{places(step, unit)}f}"
