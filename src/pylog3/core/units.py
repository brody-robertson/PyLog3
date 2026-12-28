# SPDX-FileCopyrightText: 2026 brody-robertson
# SPDX-License-Identifier: GPL-3.0-only
"""Pressure units. Everything inside the app is stored in PSI."""

PASCALS = {
    "PSI": 6894.757293168361,
    "bar": 100_000.0,
    "kPa": 1_000.0,
    "MPa": 1_000_000.0,
    "inH2O": 249.08891,  # water at 4 C
    "mmHg": 133.322387415,
}
UNITS = tuple(PASCALS)
DECIMALS = {"PSI": 2, "bar": 3, "kPa": 1, "MPa": 4, "inH2O": 1, "mmHg": 1}
_BY_LOWER = {name.lower(): name for name in UNITS}


def to_psi(value: float, unit: str) -> float:
    return value if unit == "PSI" else value * PASCALS[unit] / PASCALS["PSI"]


def from_psi(psi: float, unit: str) -> float:
    return psi if unit == "PSI" else psi * PASCALS["PSI"] / PASCALS[unit]


def lookup(name: str) -> str | None:
    """Canonical unit name for a device-supplied string, or None."""
    return _BY_LOWER.get(name.strip().lower())


def fmt(psi: float | None, unit: str) -> str:
    return "---" if psi is None else f"{from_psi(psi, unit):,.{DECIMALS[unit]}f}"
