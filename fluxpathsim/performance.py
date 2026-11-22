"""Operating points and envelopes (WP18-WP19, D61, D62).

Everything is computed on the flux maps (WP15-16) with the steady-state dq voltage equations (motor convention,
peak values, omega = p omega_m electrical):

    v_d = Rs i_d - omega lambda_q(i_d, i_q),    v_q = Rs i_q + omega lambda_d(i_d, i_q)

under the current limit |i| <= Imax (peak, D12) and the voltage limit |v| <= Vmax = mmax Vdc / sqrt(3) (peak phase
voltage at the top of the SVPWM linear range; mmax is a fraction of that range). End-winding leakage is in the
maps. Iron and mechanical losses act as a drag torque on the shaft (spec §2.5 item 4): T_shaft = T_em - (P_fe +
P_mech) / omega_m; the terminal power is P_in = 3/2 (v_d i_d + v_q i_q) = P_cu + T_em omega_m = P_shaft + all
losses.

Current angle gamma (D61): measured from the +q axis towards -d, i_d = -I sin(gamma), i_q = I cos(gamma); MTPA
angles of an IPM lie between 0 and 90 deg. Surface magnets (WP36): the search also covers the small negative angles
(id > 0) inside the flux map, since their MTPA line sits at id = 0 within a fraction of a degree.

* :class:`PMMachine` — the PM machine model (flux map + Rs + limits + optional loss model); the performance
  solver is reached through :func:`machine_model`, a registry keyed by machine type (D31; "pm" in v1).
* :meth:`PMMachine.point`, :meth:`~PMMachine.point_I_gamma` — any (id, iq) or (I, gamma) at a speed, with
  limit flags (fixed-(I, gamma) control mode).
* :meth:`~PMMachine.mtpa` — maximum torque per ampere at a current (1-D search over gamma).
* :meth:`~PMMachine.max_torque` — largest EM torque at a speed under both limits: the MTPA point when it meets
  the voltage limit (control "id0": the id = 0 point, and above base speed the smallest -id on the current limit
  that holds the voltage, D127), else along every current-angle ray the largest feasible current (Imax or the voltage
  limit), maximised over the angle; labelled MTPA, FW or MTPV by the active limits. (SLSQP on the (id, iq)
  plane stalled inside the feasible region on the saturated Prius maps.)
* :meth:`~PMMachine.torque_request` — a torque (EM or shaft) at minimum current: on MTPA when the voltage allows,
  else (flux weakening) along every current-angle ray the feasible current interval under the voltage limit and
  the current giving the torque, minimised over the angle with two zoom stages (the ray bounds are cached per
  speed for efficiency maps); generating requests use SLSQP from the mirrored MTPA point. None if the torque
  is not reachable.
* :meth:`~PMMachine.base_speed` — highest speed at which the MTPA point at Imax meets the voltage limit.

**Control law (WP36b, D127).** Below the voltage limit the machine follows its current-angle law, :meth:`~PMMachine.law`:
MTPA (control "envelope", the default) or **id = 0** (control "id0": iq only, the usual surface-magnet controller).
Base speed, the maximum-torque point while the voltage allows, torque requests below the voltage limit, the rated
and typical points all use the law; above base speed the maximum-torque and minimum-current searches under both
limits are the same for both laws (field weakening, MTPV). :meth:`~PMMachine.mtpa` stays the true MTPA in both
(flux-map plots, design checks, FEMM points). Points below the voltage limit are labelled by the law: "MTPA" or
"id=0".
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.optimize import brentq, minimize, minimize_scalar

RPM_TO_RAD = 2 * math.pi / 60
ACTIVE_TOL = 1e-4             # a limit is "active" within this relative distance

CONTROL_LAWS = {"mtpa": "MTPA", "id0": "id=0"}   # law -> region label of the points below the voltage limit (D127)

__all__ = ["CONTROL_LAWS", "OperatingPoint", "PMMachine", "Envelope", "EfficiencyMap", "envelope", "efficiency_map", "machine_model",
           "register_machine", "v_max"]


def control_law(design) -> str:
    """Current-angle law of a design's control mode (D127): "id0" for control "id0", else "mtpa"."""
    return "id0" if getattr(design.operating, "control", "envelope") == "id0" else "mtpa"


def v_max(design) -> float:
    """Peak phase voltage limit (V): mmax x Vdc / sqrt(3)."""
    return design.operating.mmax * design.operating.Vdc_V / math.sqrt(3)


# ---------------------------------------------------------------------------
# Operating point
# ---------------------------------------------------------------------------

@dataclass
class OperatingPoint:
    rpm: float
    i_d: float                    # A peak
    i_q: float
    T_em: float                   # N m
    T_shaft: float
    lambda_d: float               # Wb
    lambda_q: float
    v_d: float                    # V peak
    v_q: float
    losses: dict                  # W: copper, stator_teeth, stator_yoke, rotor_iron, mechanical, total
    Imax: float
    Vmax: float
    p: int
    region: str = ""              # "MTPA" | "id=0" | "FW" | "MTPV" | "fixed" | ""
    notes: tuple = ()

    @property
    def I(self) -> float:
        return math.hypot(self.i_d, self.i_q)

    @property
    def I_rms(self) -> float:
        return self.I / math.sqrt(2)

    @property
    def gamma_deg(self) -> float:
        """Current angle from +q towards -d (D61)."""
        return math.degrees(math.atan2(-self.i_d, self.i_q)) if self.I > 0 else 0.0

    @property
    def V(self) -> float:
        return math.hypot(self.v_d, self.v_q)

    @property
    def V_LL_rms(self) -> float:
        return self.V * math.sqrt(3) / math.sqrt(2)

    @property
    def omega_m(self) -> float:
        return self.rpm * RPM_TO_RAD

    @property
    def P_shaft(self) -> float:
        return self.T_shaft * self.omega_m

    @property
    def P_in(self) -> float:
        """Terminal (electrical input) power, W: 3/2 (vd id + vq iq) = P_cu + T_em omega_m = P_shaft + all losses
        (iron and mechanical losses are inside T_em omega_m, as a drag on the shaft)."""
        return 1.5 * (self.v_d * self.i_d + self.v_q * self.i_q)

    @property
    def efficiency(self) -> float:
        """Motoring: P_shaft / P_in; generating: P_in / P_shaft (both negative); nan at zero power."""
        if self.P_shaft > 0 and self.P_in > 0:
            return self.P_shaft / self.P_in
        if self.P_shaft < 0 and self.P_in < 0:
            return self.P_in / self.P_shaft
        return float("nan")

    @property
    def power_factor(self) -> float:
        VI = self.V * self.I
        return 1.5 * (self.v_d * self.i_d + self.v_q * self.i_q) / (1.5 * VI) if VI > 0 else float("nan")

    @property
    def current_ok(self) -> bool:
        return self.I <= self.Imax * (1 + ACTIVE_TOL)

    @property
    def voltage_ok(self) -> bool:
        return self.V <= self.Vmax * (1 + ACTIVE_TOL)

    def as_dict(self) -> dict:
        return {"rpm": self.rpm, "T_shaft_Nm": self.T_shaft, "T_em_Nm": self.T_em, "P_shaft_W": self.P_shaft,
                "id_A": self.i_d, "iq_A": self.i_q, "I_A": self.I, "gamma_deg": self.gamma_deg, "V_peak": self.V,
                "V_LL_rms": self.V_LL_rms, "power_factor": self.power_factor, "efficiency": self.efficiency,
                "region": self.region, **{f"loss_{k}_W": v for k, v in self.losses.items()}}


# ---------------------------------------------------------------------------
# Machine-type dispatch (D31)
# ---------------------------------------------------------------------------

_MACHINES: dict = {}


def register_machine(kind: str, cls) -> None:
    """Register a machine model class for a machine type (v1: "pm")."""
    _MACHINES[kind] = cls


def machine_model(design, kind: str | None = None, **kw):
    """Performance model of a design, dispatched by machine type (D31). The input schema has no machine-type
    field yet; every v1 design is a PM machine."""
    kind = kind or getattr(design, "machine_type", "pm") or "pm"
    if kind not in _MACHINES:
        raise ValueError(f"No performance model registered for machine type '{kind}'.")
    return _MACHINES[kind].from_design(design, **kw)


# ---------------------------------------------------------------------------
# PM machine
# ---------------------------------------------------------------------------

class PMMachine:
    """PM synchronous machine on its flux maps."""

    kind = "pm"

    def __init__(self, fm, Rs: float, Vmax: float, Imax: float, loss_model=None, name: str = "",
                 control_law: str = "mtpa"):
        if control_law not in CONTROL_LAWS:
            raise ValueError(f"Unknown control law '{control_law}' (known: {', '.join(CONTROL_LAWS)}).")
        if Imax > fm.i_grid_A * (1 + 1e-9):
            raise ValueError(f"Imax {Imax:g} A exceeds the flux map ({fm.i_grid_A:g} A).")
        self.fm, self.Rs, self.Vmax, self.Imax = fm, float(Rs), float(Vmax), float(Imax)
        self.loss_model, self.name, self.p = loss_model, name, fm.p
        self._mtpa_tab = None
        self.control_law = control_law
        self.law_label = CONTROL_LAWS[control_law]
        # WP32 (D112): bar windings have a speed-dependent (AC) resistance; it enters the voltage equation and the
        # copper loss consistently, so P_in = P_cu + T_em omega_m holds. Round wire: R = Rs at every speed.
        self._ac = loss_model is not None and getattr(loss_model, "ac_copper", False)

    def R(self, rpm):
        """Phase resistance at the speed: Rs (DC) unless the winding's AC copper loss is modelled (bars, WP32)."""
        if not self._ac:
            return self.Rs
        r = self.loss_model.resistance(rpm)
        return float(r) if np.ndim(r) == 0 else r

    @classmethod
    def from_design(cls, design, map_settings=None, loss_settings=None, cache=True, progress=None,
                    **rotor_kw) -> "PMMachine":
        from fluxpathsim.fluxmap import flux_map
        from fluxpathsim.losses import LossModel
        from fluxpathsim.model import derived

        fm = flux_map(design, map_settings, cache=cache, progress=progress, **rotor_kw)
        lm = LossModel(design, fm, loss_settings)
        return cls(fm, derived(design).winding.Rs_ohm, v_max(design), design.operating.Imax_A, lm, design.name,
                   control_law(design))

    # -- basic quantities -------------------------------------------------------------
    def omega_e(self, rpm):
        return self.p * np.asarray(rpm, float) * RPM_TO_RAD

    def torque(self, i_d, i_q):
        return self.fm.torque(i_d, i_q)

    def voltage_dq(self, i_d, i_q, rpm):
        ld, lq = self.fm.lambda_dq(i_d, i_q)
        w = self.omega_e(rpm)
        R = self.R(rpm)
        return R * np.asarray(i_d, float) - w * lq, R * np.asarray(i_q, float) + w * ld

    def voltage(self, i_d, i_q, rpm):
        vd, vq = self.voltage_dq(i_d, i_q, rpm)
        return np.hypot(vd, vq)

    def _losses(self, i_d, i_q, rpm) -> tuple[dict, tuple]:
        if self.loss_model is None:
            cu = 1.5 * self.Rs * (i_d ** 2 + i_q ** 2)
            return {"copper": cu, "stator_teeth": 0.0, "stator_yoke": 0.0, "rotor_iron": 0.0, "mechanical": 0.0,
                    "iron": 0.0, "total": cu}, ()
        L = self.loss_model.evaluate(i_d, i_q, rpm)
        d = {k: float(v) for k, v in L.as_dict().items()}
        out = {"copper": d["copper_W"], "stator_teeth": d["stator_teeth_W"], "stator_yoke": d["stator_yoke_W"],
               "rotor_iron": d["rotor_iron_W"], "mechanical": d["mechanical_W"]}
        out["iron"] = out["stator_teeth"] + out["stator_yoke"] + out["rotor_iron"]
        out["total"] = d["total_W"]
        return out, L.notes

    def drag_torque(self, i_d, i_q, rpm) -> float:
        """(P_fe + P_mech) / omega_m (N m); 0 at standstill."""
        wm = float(rpm) * RPM_TO_RAD
        if wm <= 0 or self.loss_model is None:
            return 0.0
        L = self.loss_model.evaluate(i_d, i_q, rpm)
        return float(L.iron + L.mechanical) / wm

    def point(self, i_d: float, i_q: float, rpm: float, region: str = "") -> OperatingPoint:
        i_d, i_q, rpm = float(i_d), float(i_q), float(rpm)
        ld, lq = self.fm.lambda_dq(i_d, i_q)
        vd, vq = self.voltage_dq(i_d, i_q, rpm)
        T = float(self.torque(i_d, i_q))
        losses, notes = self._losses(i_d, i_q, rpm)
        wm = rpm * RPM_TO_RAD
        Ts = T - (losses["iron"] + losses["mechanical"]) / wm if wm > 0 else T
        return OperatingPoint(rpm, i_d, i_q, T, Ts, float(ld), float(lq), float(vd), float(vq), losses,
                              self.Imax, self.Vmax, self.p, region, notes)

    def point_I_gamma(self, I: float, gamma_deg: float, rpm: float) -> OperatingPoint:
        """Fixed (I, gamma) operating point (control mode "fixed"); check ``current_ok`` / ``voltage_ok``."""
        g = math.radians(gamma_deg)
        return self.point(-I * math.sin(g), I * math.cos(g), rpm, "fixed")

    # -- MTPA ---------------------------------------------------------------------------
    def mtpa(self, I: float) -> tuple[float, float, float, float]:
        """(gamma_deg, id, iq, T_em) of maximum torque at current magnitude I (A peak)."""
        if I <= 0:
            return 0.0, 0.0, 0.0, 0.0
        T = lambda gd: float(self.torque(-I * math.sin(math.radians(gd)), I * math.cos(math.radians(gd))))
        grid = np.linspace(0.0, 90.0, 181)
        id_top = float(self.fm.id_A[-1])                  # > 0 only for surface magnets (WP36): allow id > 0
        if id_top > 0:
            lo = -math.degrees(math.asin(min(id_top / I, 1.0) * (1 - 1e-12)))
            grid = np.concatenate([np.linspace(lo, 0.0, max(2, int(math.ceil(-lo / 0.5)) + 1))[:-1], grid])
        g = np.radians(grid)
        Tg = self.torque(-I * np.sin(g), I * np.cos(g))
        k = int(np.argmax(Tg))
        lo, hi = grid[max(k - 1, 0)], grid[min(k + 1, len(grid) - 1)]
        r = minimize_scalar(lambda gd: -T(gd), bounds=(lo, hi), method="bounded", options={"xatol": 1e-9})
        gd = float(r.x) if -r.fun >= Tg[k] else float(grid[k])
        gr = math.radians(gd)
        return gd, -I * math.sin(gr), I * math.cos(gr), T(gd)

    def law(self, I: float) -> tuple[float, float, float, float]:
        """(gamma_deg, id, iq, T_em) of the control law at current magnitude I (A peak): MTPA, or id = 0 (D127)."""
        if self.control_law == "id0":
            I = max(float(I), 0.0)
            return 0.0, 0.0, I, (float(self.torque(0.0, I)) if I > 0 else 0.0)
        return self.mtpa(I)

    def mtpa_table(self, n: int = 121) -> dict:
        """Control-law trajectory (MTPA, or id = 0) on n currents from 0 to Imax (cached): I, gamma_deg, id, iq,
        T."""
        if self._mtpa_tab is None or len(self._mtpa_tab["I"]) != n:
            I = np.linspace(0.0, self.Imax, n)
            rows = np.array([self.law(x) for x in I])
            self._mtpa_tab = {"I": I, "gamma_deg": rows[:, 0], "id": rows[:, 1], "iq": rows[:, 2], "T": rows[:, 3]}
        return self._mtpa_tab

    def _mtpa_for_torque(self, T: float) -> Optional[float]:
        """Current magnitude on the control law giving EM torque T >= 0 (None above its torque at Imax)."""
        tab = self.mtpa_table()
        if T <= 0:
            return 0.0
        if T > tab["T"][-1] * (1 + 1e-12):
            return None
        Ts = np.maximum.accumulate(tab["T"])
        guess = float(np.interp(T, Ts, tab["I"]))
        f = lambda x: self.law(x)[3] - T
        a, b = max(guess * 0.9, 1e-9 * self.Imax), min(guess * 1.1 + 1e-6 * self.Imax, self.Imax)
        if f(a) > 0:
            a = 1e-9 * self.Imax
        if f(b) < 0:
            b = self.Imax
        return brentq(f, a, b, xtol=1e-10 * self.Imax, rtol=1e-12)

    # -- limits ---------------------------------------------------------------------------
    def base_speed(self) -> float:
        """Highest speed (rpm) at which the control-law point at Imax (MTPA, or id = 0) meets the voltage limit."""
        _, i_d, i_q, _ = self.law(self.Imax)
        ld, lq = self.fm.lambda_dq(i_d, i_q)
        a = ld ** 2 + lq ** 2
        R, n = self.Rs, 0.0
        for _ in range(1 if not self._ac else 20):       # AC resistance depends on the speed: fixed point (WP32)
            b = R * (i_q * ld - i_d * lq)
            c = R ** 2 * (i_d ** 2 + i_q ** 2) - self.Vmax ** 2
            if c >= 0:
                return 0.0
            w = (-b + math.sqrt(b * b - a * c)) / a
            n_new = w / self.p / RPM_TO_RAD
            if self._ac and abs(n_new - n) <= 1e-9 * n_new:
                break
            n = n_new
            if self._ac:
                R = self.R(n)
        return n_new

    def _classify(self, i_d, i_q, rpm) -> str:
        cur = math.hypot(i_d, i_q) >= self.Imax * (1 - ACTIVE_TOL)
        vol = float(self.voltage(i_d, i_q, rpm)) >= self.Vmax * (1 - ACTIVE_TOL)
        if vol and not cur:
            return "MTPV"
        if vol and cur:
            return "FW"
        return self.law_label

    def _ray_current(self, gamma_rad: float, rpm: float, n_I: int = 200) -> float:
        """Largest current I <= Imax along the ray at angle gamma with |v| <= Vmax (0 if none)."""
        Im, Vm = self.Imax, self.Vmax
        s, c = math.sin(gamma_rad), math.cos(gamma_rad)
        V = lambda I: float(self.voltage(-I * s, I * c, rpm))
        if V(Im) <= Vm:
            return Im
        I = np.linspace(0.0, Im, n_I + 1)
        Vs = self.voltage(-I * s, I * c, rpm)
        ok = np.nonzero(Vs <= Vm)[0]
        if len(ok) == 0:
            return 0.0
        k = int(ok[-1])                                   # last feasible sample; k + 1 is infeasible
        return brentq(lambda x: V(x) - Vm, I[k], I[k + 1], xtol=1e-12 * Im, rtol=1e-14)

    def max_torque(self, rpm: float, n_g: int = 181) -> Optional[OperatingPoint]:
        """Largest EM torque (motoring) at speed rpm under the current and voltage limits; None if no positive
        torque is reachable. Two levels: along each current-angle ray the largest feasible current (torque
        rises with current along a ray), then a bounded 1-D maximisation over the angle."""
        Im, Vm = self.Imax, self.Vmax
        g0, i_d0, i_q0, _ = self.law(Im)
        if float(self.voltage(i_d0, i_q0, rpm)) <= Vm:
            return self.point(i_d0, i_q0, rpm, self.law_label)
        if self.control_law == "id0":
            return self._id0_field_weakening(rpm, n_g)
        return self._max_torque_search(rpm, n_g)

    def _id0_field_weakening(self, rpm: float, n_g: int = 181) -> Optional[OperatingPoint]:
        """Field weakening of an id = 0 controller (D127): on the current limit the smallest -id (current angle)
        that holds the voltage limit, as a drive adds just enough -id; where the maximum-torque search finds MTPV
        (current below Imax), that point."""
        best = self._max_torque_search(rpm, n_g)
        if best is None or best.region == "MTPV":
            return best
        Im, Vm = self.Imax, self.Vmax
        V = lambda gr: float(self.voltage(-Im * math.sin(gr), Im * math.cos(gr), rpm))
        g = np.radians(np.linspace(0.0, 90.0, n_g))
        Vs = self.voltage(-Im * np.sin(g), Im * np.cos(g), rpm)
        ok = np.nonzero(Vs <= Vm)[0]
        if len(ok) == 0:
            return best
        k = int(ok[0])                                    # first feasible angle; k - 1 is infeasible
        gr = float(g[k]) if k == 0 else brentq(lambda x: V(x) - Vm, g[k - 1], g[k], xtol=1e-13)
        i_d, i_q = -Im * math.sin(gr), Im * math.cos(gr)
        if float(self.torque(i_d, i_q)) <= 0:
            return best
        return self.point(i_d, i_q, rpm, self._classify(i_d, i_q, rpm))

    def _max_torque_search(self, rpm: float, n_g: int = 181) -> Optional[OperatingPoint]:
        """Largest EM torque at the speed under both limits over every current angle (the voltage limit binds)."""
        Im, Vm = self.Imax, self.Vmax

        def T_of(gr: float) -> float:
            I = self._ray_current(gr, rpm)
            return float(self.torque(-I * math.sin(gr), I * math.cos(gr))) if I > 0 else -np.inf

        # coarse stage, vectorised over all rays: last feasible sample, then bisection to the voltage limit
        grid = np.radians(np.linspace(0.0, 90.0, n_g))
        sg, cg = np.sin(grid)[:, None], np.cos(grid)[:, None]
        Is = np.linspace(0.0, Im, 201)[None, :]
        Vs = self.voltage(-Is * sg, Is * cg, rpm)
        feas = Vs <= Vm
        last = np.where(feas.any(axis=1), feas.shape[1] - 1 - np.argmax(feas[:, ::-1], axis=1), -1)
        lo = np.where(last >= 0, Is[0, np.maximum(last, 0)], 0.0)
        hi = np.where(last >= 0, Is[0, np.minimum(last + 1, Is.shape[1] - 1)], 0.0)
        full = last == Is.shape[1] - 1
        for _ in range(40):
            mid = 0.5 * (lo + hi)
            ok = self.voltage(-mid * sg[:, 0], mid * cg[:, 0], rpm) <= Vm
            lo, hi = np.where(ok, mid, lo), np.where(ok, hi, mid)
        Iray = np.where(full, Im, lo)
        Tg = np.where(last >= 0, self.torque(-Iray * sg[:, 0], Iray * cg[:, 0]), -np.inf)
        k = int(np.argmax(Tg))
        if not np.isfinite(Tg[k]) or Tg[k] <= 0:
            return None
        lo, hi = grid[max(k - 1, 0)], grid[min(k + 1, n_g - 1)]
        with np.errstate(invalid="ignore"):      # infeasible rays give -inf; the guard below keeps the grid best
            r = minimize_scalar(lambda gr: -T_of(gr), bounds=(lo, hi), method="bounded", options={"xatol": 1e-10})
        gr = float(r.x) if -r.fun >= Tg[k] else float(grid[k])
        I = self._ray_current(gr, rpm)
        i_d, i_q = -I * math.sin(gr), I * math.cos(gr)
        return self.point(i_d, i_q, rpm, self._classify(i_d, i_q, rpm))

    # -- ray machinery (motoring) -------------------------------------------------------------
    def _ray_bounds(self, g: np.ndarray, rpm: float, n_I: int = 101) -> tuple[np.ndarray, np.ndarray]:
        """Feasible current interval [I_lo, I_hi] within [0, Imax] along each ray at angles g (rad) under the
        voltage limit (single interval assumed: the voltage limit is a convex, ellipse-like region). Rays with no
        feasible current get I_lo = inf."""
        Im, Vm = self.Imax, self.Vmax
        sg, cg = np.sin(g)[:, None], np.cos(g)[:, None]
        Is = np.linspace(0.0, Im, n_I)[None, :]
        feas = self.voltage(-Is * sg, Is * cg, rpm) <= Vm
        has = feas.any(axis=1)
        first = np.argmax(feas, axis=1)
        last = feas.shape[1] - 1 - np.argmax(feas[:, ::-1], axis=1)
        s1, c1 = sg[:, 0], cg[:, 0]
        V = lambda I: self.voltage(-I * s1, I * c1, rpm)

        def bisect(lo, hi, lo_feasible):
            for _ in range(48):
                mid = 0.5 * (lo + hi)
                ok = V(mid) <= Vm
                go_lo = ok if lo_feasible else ~ok
                lo, hi = np.where(go_lo, mid, lo), np.where(go_lo, hi, mid)
            return lo if lo_feasible else hi

        Isv = Is[0]
        I_lo = np.where(first == 0, 0.0, bisect(Isv[np.maximum(first - 1, 0)], Isv[first], False))
        I_hi = np.where(last == n_I - 1, Im, bisect(Isv[last], Isv[np.minimum(last + 1, n_I - 1)], True))
        return np.where(has, I_lo, np.inf), np.where(has, I_hi, -np.inf)

    def _ray_torque_current(self, T: float, g: np.ndarray, I_hi: np.ndarray) -> np.ndarray:
        """Current along each ray giving torque T (torque rises with current along a ray); inf if T(I_hi) < T."""
        s1, c1 = np.sin(g), np.cos(g)
        Tf = lambda I: self.torque(-I * s1, I * c1)
        top = np.maximum(I_hi, 0.0)
        reach = Tf(top) >= T
        lo, hi = np.zeros_like(top), top.copy()
        for _ in range(48):
            mid = 0.5 * (lo + hi)
            up = Tf(mid) < T
            lo, hi = np.where(up, mid, lo), np.where(up, hi, mid)
        return np.where(reach, hi, np.inf)

    def _min_current_motoring(self, T: float, rpm: float, n_g: int = 181) -> Optional[tuple[float, float]]:
        """Minimum-current (id, iq) with T_em >= T (= T unless the voltage limit binds from below) and both
        limits met, by rays over the current angle with two zoom stages."""
        key = round(float(rpm), 9)
        cache = getattr(self, "_bounds_cache", None)
        if cache is None or cache[0] != key:
            g = np.radians(np.linspace(0.0, 90.0, n_g))
            self._bounds_cache = cache = (key, g, *self._ray_bounds(g, rpm))
        _, g, I_lo, I_hi = cache
        best = None
        for zoom in range(3):
            if zoom:
                k = int(np.argmin(cand))
                g = np.linspace(g[max(k - 1, 0)], g[min(k + 1, len(g) - 1)], 41)
                I_lo, I_hi = self._ray_bounds(g, rpm)
            I_T = self._ray_torque_current(T, g, I_hi)
            cand = np.maximum(I_T, I_lo)
            cand = np.where(cand <= I_hi * (1 + 1e-12), cand, np.inf)
            if not np.isfinite(cand).any():
                return best
            k = int(np.argmin(cand))
            best = (-cand[k] * math.sin(g[k]), cand[k] * math.cos(g[k]))
        return best

    # -- torque request -------------------------------------------------------------------
    def _em_request(self, T: float, rpm: float) -> Optional[OperatingPoint]:
        Im, Vm = self.Imax, self.Vmax
        if T == 0:
            return self.point(0.0, 0.0, rpm, self.law_label)
        if T > 0:
            I = self._mtpa_for_torque(T)
            if I is None:
                return None
            g, i_d, i_q, _ = self.law(I)
            if float(self.voltage(i_d, i_q, rpm)) <= Vm:
                return self.point(i_d, i_q, rpm, self.law_label)
            x = self._min_current_motoring(T, rpm)
            if x is None:
                return None
            return self.point(x[0], x[1], rpm, "FW")
        # generating: minimum current with T(id, iq) = T and |v| <= Vmax (SLSQP from the mirrored MTPA point)
        I = self._mtpa_for_torque(-T)
        if I is None:
            return None
        g, i_d, i_q, _ = self.law(I)
        i_q = -i_q
        if float(self.voltage(i_d, i_q, rpm)) <= Vm:
            return self.point(i_d, i_q, rpm, self.law_label)
        Tref = abs(T)
        res = minimize(lambda x: x[0] ** 2 + x[1] ** 2, np.array([i_d, i_q]) / Im, method="SLSQP",
                       bounds=[(-1.0, 0.0), (-1.0, 0.0)],
                       constraints=[{"type": "eq", "fun": lambda x: (float(self.torque(x[0] * Im, x[1] * Im)) - T) / Tref},
                                    {"type": "ineq", "fun": lambda x: 1.0 - (float(self.voltage(x[0] * Im, x[1] * Im, rpm)) / Vm) ** 2}],
                       options={"ftol": 1e-14, "maxiter": 400})
        xd, xq = float(res.x[0] * Im), float(res.x[1] * Im)
        if (abs(float(self.torque(xd, xq)) - T) > 1e-6 * Tref or float(self.voltage(xd, xq, rpm)) > Vm * (1 + 1e-7)
                or math.hypot(xd, xq) > Im * (1 + 1e-7)):
            return None
        return self.point(xd, xq, rpm, "FW")

    def torque_request(self, T: float, rpm: float, shaft: bool = True, iterations: int = 6) -> Optional[OperatingPoint]:
        """Operating point delivering torque T (shaft torque by default; EM torque with ``shaft=False``) at
        minimum current; None if not reachable within the limits."""
        if not shaft or rpm <= 0 or self.loss_model is None:
            return self._em_request(T, rpm)
        Tem = T
        op = None
        for _ in range(iterations):
            op = self._em_request(Tem, rpm)
            if op is None:
                return None
            err = op.T_shaft - T
            if abs(err) <= 1e-7 * max(abs(T), 1e-9):
                break
            Tem = Tem - err
        return op


register_machine("pm", PMMachine)


# ---------------------------------------------------------------------------
# Envelope and efficiency map (WP19)
# ---------------------------------------------------------------------------

@dataclass
class Envelope:
    """Torque-speed envelope: the maximum-torque point at each speed (None where no torque is reachable)."""
    rpm: np.ndarray
    points: list
    base_speed_rpm: float
    boundaries: dict                    # region -> speed at which it begins (rpm): "FW", "MTPV" when present
    max_power_W: float
    max_power_rpm: float
    info: dict = field(default_factory=dict)

    def _arr(self, attr):
        return np.array([getattr(p, attr) if p is not None else np.nan for p in self.points], float)

    @property
    def T_shaft(self):
        return self._arr("T_shaft")

    @property
    def T_em(self):
        return self._arr("T_em")

    @property
    def P_shaft(self):
        return self._arr("P_shaft")

    @property
    def I(self):
        return self._arr("I")

    @property
    def V(self):
        return self._arr("V")

    @property
    def efficiency(self):
        return self._arr("efficiency")

    @property
    def gamma_deg(self):
        return self._arr("gamma_deg")

    @property
    def region(self) -> list:
        return [p.region if p is not None else "" for p in self.points]

    def table(self) -> list[dict]:
        return [p.as_dict() if p is not None else {"rpm": float(r)} for r, p in zip(self.rpm, self.points)]


def envelope(m: PMMachine, rpm=None, n: int = 50, rpm_max: float | None = None, refine: bool = True) -> Envelope:
    """Maximum (EM) torque at each speed under the current and voltage limits, with shaft torque, power, losses
    and efficiency at those points; base speed (exact), the speed where MTPV begins and the maximum shaft power
    (refined by bisection / a bounded 1-D search when ``refine``)."""
    import time

    t0 = time.perf_counter()
    if rpm is None:
        if rpm_max is None:
            raise ValueError("Give the speeds or rpm_max.")
        rpm = np.linspace(0.0, rpm_max, n)
    rpm = np.asarray(rpm, float)
    pts = [m.max_torque(float(r)) for r in rpm]
    nb = m.base_speed()
    regions = [p.region if p is not None else "" for p in pts]
    bounds = {}
    if any(r in ("FW", "MTPV") for r in regions):
        bounds["FW" if "FW" in regions else "MTPV"] = nb
    if "MTPV" in regions:
        k = regions.index("MTPV")
        lo, hi = (float(rpm[k - 1]) if k > 0 else 0.0), float(rpm[k])
        if refine and k > 0:
            for _ in range(14):
                mid = 0.5 * (lo + hi)
                op = m.max_torque(mid)
                if op is not None and op.region == "MTPV":
                    hi = mid
                else:
                    lo = mid
        bounds["MTPV"] = hi
    P = np.array([p.P_shaft if p is not None else -np.inf for p in pts])
    k = int(np.argmax(P))
    Pmax, nP = float(P[k]), float(rpm[k])
    if refine and 0 < k < len(rpm) - 1:
        f = lambda r: -(m.max_torque(r).P_shaft if m.max_torque(r) is not None else -np.inf)
        r = minimize_scalar(f, bounds=(float(rpm[k - 1]), float(rpm[k + 1])), method="bounded",
                            options={"xatol": 0.5})
        if -r.fun > Pmax:
            Pmax, nP = float(-r.fun), float(r.x)
    return Envelope(rpm, pts, nb, bounds, Pmax, nP, {"time_s": time.perf_counter() - t0})


@dataclass
class EfficiencyMap:
    """Efficiency over the shaft torque-speed plane at minimum current (nan outside the envelope)."""
    rpm: np.ndarray                  # (n_s,)
    torque: np.ndarray               # (n_T,) shaft torque requests (N m)
    efficiency: np.ndarray           # (n_T, n_s)
    losses: dict                     # name -> (n_T, n_s) W
    I: np.ndarray                    # (n_T, n_s) A peak
    region: np.ndarray               # (n_T, n_s) str
    T_max: np.ndarray                # (n_s,) envelope shaft torque
    info: dict = field(default_factory=dict)

    def peak(self) -> tuple[float, float, float]:
        """(efficiency, rpm, torque) of the best point on the map."""
        e = np.where(np.isfinite(self.efficiency), self.efficiency, -1.0)
        a, b = np.unravel_index(int(np.argmax(e)), e.shape)
        return float(e[a, b]), float(self.rpm[b]), float(self.torque[a])


def efficiency_map(m: PMMachine, rpm=None, torque=None, n_speed: int = 30, n_torque: int = 30,
                   rpm_max: float | None = None) -> EfficiencyMap:
    """Efficiency at minimum current (MTPA, or flux weakening on the voltage limit) for shaft-torque requests over
    a speed grid (default n_speed speeds up to rpm_max, excluding standstill) and a torque grid (default n_torque
    levels up to the envelope's largest shaft torque); points above the envelope at a speed are nan."""
    import time

    t0 = time.perf_counter()
    if rpm is None:
        if rpm_max is None:
            raise ValueError("Give the speeds or rpm_max.")
        rpm = np.linspace(rpm_max / n_speed, rpm_max, n_speed)
    rpm = np.asarray(rpm, float)
    env = [m.max_torque(float(r)) for r in rpm]
    Tmax = np.array([p.T_shaft if p is not None else 0.0 for p in env])
    if torque is None:
        top = float(np.max(Tmax))
        torque = np.linspace(top / n_torque, top, n_torque)
    torque = np.asarray(torque, float)
    shape = (len(torque), len(rpm))
    eff = np.full(shape, np.nan)
    Iarr = np.full(shape, np.nan)
    reg = np.full(shape, "", dtype=object)
    names = ("copper", "stator_teeth", "stator_yoke", "rotor_iron", "mechanical", "total")
    loss = {k: np.full(shape, np.nan) for k in names}
    n_fail = 0
    for b, r in enumerate(rpm):
        for a, T in enumerate(torque):
            if T > Tmax[b] * (1 + 1e-9):
                continue
            op = m.torque_request(float(T), float(r))
            if op is None:
                n_fail += 1
                continue
            eff[a, b] = op.efficiency
            Iarr[a, b] = op.I
            reg[a, b] = op.region
            for k in names:
                loss[k][a, b] = op.losses[k]
    return EfficiencyMap(rpm, torque, eff, loss, Iarr, reg, Tmax,
                         {"time_s": time.perf_counter() - t0, "unsolved_inside_envelope": n_fail})
