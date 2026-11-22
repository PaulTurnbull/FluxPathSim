"""Headline result quantities shared by Compare designs and the 1-D sweep (WP24). Qt-free.

Each quantity is (label, display unit, function of a :class:`fluxpathsim.results.Results` giving the value in that
unit). Currents are rms (D69); a quantity that a run does not provide (peak efficiency without the efficiency map)
gives NaN.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Callable

SQ2 = math.sqrt(2)


def _peak_eff(res) -> float:
    if res.efficiency_map is None:
        return float("nan")
    return 100 * res.efficiency_map.peak()[0]


def _power_at_max_speed(res) -> float:
    pts = [p for p in res.points if p is not None]
    return pts[-1].P_shaft / 1e3 if pts and res.mode != "fixed" else float("nan")


def _max_B(res, prefix: str) -> float:
    vals = [v for k, v in (res.field_B_rated or {}).items() if k.startswith(prefix)]
    return max(vals) if vals else float("nan")


def _min_magnet_B(res) -> float:
    vals = list((res.info or {}).get("demag_B_T", {}).values())
    return min(vals) if vals else float("nan")


def _iron_loss(res) -> float:
    lo = res.rated.losses
    return sum(lo.get(k, 0.0) for k in ("stator_teeth", "stator_yoke", "rotor_iron"))


def _typ(fn):
    """Quantity of the typical operating point (1/3 Imax torque, 1/3 maximum speed; D78); NaN when absent."""
    def get(res):
        t = getattr(res, "typical", None)
        return fn(t) if t is not None else float("nan")
    return get


@dataclass(frozen=True)
class Quantity:
    key: str
    label: str
    unit: str
    get: Callable

    def value(self, res) -> float:
        if res is None:
            return float("nan")
        try:
            return float(self.get(res))
        except Exception:
            return float("nan")


QUANTITIES = {q.key: q for q in (
    Quantity("rated_T", "Rated shaft torque", "N m", lambda r: r.rated.T_shaft),
    Quantity("rated_P", "Rated shaft power", "kW", lambda r: r.rated.P_shaft / 1e3),
    Quantity("base_speed", "Base speed", "rpm", lambda r: r.base_speed_rpm),
    Quantity("max_P", "Maximum power", "kW", lambda r: r.max_power_W / 1e3),
    Quantity("P_nmax", "Power at maximum speed", "kW", _power_at_max_speed),
    Quantity("rated_I", "Rated current", "A rms", lambda r: r.rated.I_rms),
    Quantity("rated_V", "Rated voltage line-line", "V rms", lambda r: r.rated.V_LL_rms),
    Quantity("rated_pf", "Rated power factor", "-", lambda r: r.rated.power_factor),
    Quantity("rated_eff", "Rated efficiency", "%", lambda r: 100 * r.rated.efficiency),
    Quantity("rated_loss", "Rated total loss", "W", lambda r: r.rated.losses["total"]),
    Quantity("rated_cu", "Rated copper loss", "W", lambda r: r.rated.losses["copper"]),
    Quantity("rated_fe", "Rated iron loss", "W", _iron_loss),
    Quantity("typ_T", "Typical point torque (1/3 Imax)", "N m", _typ(lambda t: t.T_shaft)),
    Quantity("typ_rpm", "Typical point speed (1/3 max)", "rpm", _typ(lambda t: t.rpm)),
    Quantity("typ_P", "Typical point power", "kW", _typ(lambda t: t.P_shaft / 1e3)),
    Quantity("typ_I", "Typical point current", "A rms", _typ(lambda t: t.I_rms)),
    Quantity("typ_eff", "Typical point efficiency", "%", _typ(lambda t: 100 * t.efficiency)),
    Quantity("typ_loss", "Typical point total loss", "W", _typ(lambda t: t.losses["total"])),
    Quantity("typ_cu", "Typical point copper loss", "W", _typ(lambda t: t.losses["copper"])),
    Quantity("typ_fe", "Typical point iron loss", "W",
             _typ(lambda t: sum(t.losses.get(k, 0.0) for k in ("stator_teeth", "stator_yoke", "rotor_iron")))),
    Quantity("typ_pf", "Typical point power factor", "-", _typ(lambda t: t.power_factor)),
    Quantity("peak_eff", "Peak efficiency", "%", _peak_eff),
    Quantity("psi_m", "psi_m", "mWb", lambda r: r.machine.psi_m_Wb * 1e3),
    Quantity("Ld_small", "Ld small current", "mH", lambda r: r.machine.Ld_small_H * 1e3),
    Quantity("Ld_rated", "Ld apparent (rated)", "mH", lambda r: r.machine.Ld_app_H * 1e3),
    Quantity("Lq_rated", "Lq apparent (rated)", "mH", lambda r: r.machine.Lq_app_H * 1e3),
    Quantity("saliency", "Saliency Lq / Ld (rated)", "-", lambda r: r.machine.saliency),
    Quantity("Ich", "Characteristic current psi_m / Ld", "A rms", lambda r: r.machine.characteristic_current_A / SQ2),
    Quantity("Rs", "Rs", "mOhm", lambda r: r.machine.Rs_ohm * 1e3),
    Quantity("bemf", "Back-EMF line-line rms (fundamental)", "V", lambda r: r.back_emf.E1_LL_rms_V),
    Quantity("B_tooth", "Stator tooth peak B (rated)", "T", lambda r: _max_B(r, "stator.tooth")),
    Quantity("B_yoke", "Stator yoke peak B (rated)", "T", lambda r: _max_B(r, "stator.yoke")),
    Quantity("B_magnet_min", "Lowest magnet B at id = -Imax", "T", _min_magnet_B),
    Quantity("mass_total", "Total active mass", "kg", lambda r: r.masses.total_kg),
    Quantity("mass_stator", "Stator steel mass", "kg", lambda r: r.masses.stator_steel_kg),
    Quantity("mass_rotor", "Rotor steel mass", "kg", lambda r: r.masses.rotor_steel_kg),
    Quantity("mass_winding", "Winding mass", "kg", lambda r: r.masses.winding_kg),
    Quantity("mass_magnets", "Magnet mass", "kg", lambda r: r.masses.magnets_kg),
)}

#: shown first in the sweep output choices
DEFAULT_SWEEP_OUTPUTS = ("rated_T", "max_P", "typ_eff")


def fmt(x: float, sig: int = 4) -> str:
    if x is None or not math.isfinite(x):
        return "-"
    if x != 0 and (abs(x) >= 10 ** (sig + 1) or abs(x) < 1e-3):
        return f"{x:.{sig - 1}e}"
    s = f"{x:.{sig}g}"
    return f"{x:.0f}" if "e" in s else s


def label_with_unit(key: str) -> str:
    q = QUANTITIES[key]
    return q.label if q.unit == "-" else f"{q.label} ({q.unit})"
