"""Display units for the GUI (spec §6.1: unit toggle mm or inch for lengths; SI elsewhere).

The design always holds canonical values (mm, A peak, ...); only the displayed text changes, so toggling
units never alters a stored value. A value is converted back only when the user edits that field.
"""

from __future__ import annotations

import math

LENGTH_SYSTEMS = ("mm", "in")
_FACTORS = {"in": {"mm": ("in", 25.4), "mm2": ("in2", 25.4 ** 2)}}
#: always applied: currents are stored as peak (engine convention, D12) but shown and entered as rms (Paul, CP9,
#: D69: emphasizes that it is an AC current)
_ALWAYS = {"A peak": ("A rms", math.sqrt(2))}


def _lookup(unit: str, length: str):
    if unit in _ALWAYS:
        return _ALWAYS[unit]
    return _FACTORS.get(length, {}).get(unit, (unit, 1.0))


def display_unit(unit: str, length: str = "mm") -> str:
    """Unit label shown for a canonical unit under the chosen length system."""
    return _lookup(unit, length)[0]


def factor(unit: str, length: str = "mm") -> float:
    """Canonical value = displayed value x factor."""
    return _lookup(unit, length)[1]


def to_display(value, unit: str, length: str = "mm"):
    if value is None or isinstance(value, (str, bool)):
        return value
    return value / factor(unit, length)


def from_display(value, unit: str, length: str = "mm"):
    if value is None or isinstance(value, (str, bool)):
        return value
    return value * factor(unit, length)


def fmt_number(x, sig: int = 7) -> str:
    """Compact text for an input value: up to ``sig`` significant figures, no trailing zeros."""
    if x is None:
        return ""
    if isinstance(x, bool):
        return str(x)
    if isinstance(x, int):
        return str(x)
    if not math.isfinite(x):
        return "-"
    if x == 0:
        return "0"
    return f"{x:.{sig}g}"


def fmt_derived(x, unit: str = "", length: str = "mm", sig: int = 4) -> str:
    """Text for a read-only derived value in display units (4 significant figures)."""
    if x is None:
        return "-"
    if isinstance(x, str):
        return x
    if isinstance(x, int) and not isinstance(x, bool):
        return str(x)
    v = to_display(float(x), unit, length)
    if not math.isfinite(v):
        return "-"
    if v != 0 and (abs(v) >= 10 ** sig or abs(v) < 1e-3):
        return f"{v:.{sig - 1}e}"
    s = f"{v:.{sig}g}"
    if "e" in s:                               # e.g. 1.235e+03 -> 1235
        s = f"{v:.0f}"
    return s
