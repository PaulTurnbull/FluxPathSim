"""Results object and design checks (WP20, D31, D64).

:class:`Results` holds everything one run produces, as a machine-independent core plus a machine-specific block
(D31):

* core — operating points (envelope or fixed (I, gamma) points), the rated point, envelope, optional efficiency
  map, losses (inside each point), no-load back-EMF, field quantities (peak B per MEC region key, mapped onto the
  full machine for drawing), design flags and input issues, timings;
* machine block — :class:`PMParameters` for the PM machine (psi_m, apparent / incremental Ld, Lq at the rated point,
  saliency, Rs, characteristic current, end-winding leakage); other machine types add their own block.

Design checks (spec §4; flags, not errors), :func:`design_checks`:

* ``saturation`` — stator tooth or yoke peak B above 1.9 T at the rated point. The rated point is the corner point:
  MTPA at Imax at base speed (D64).
* ``bridge`` — a bridge (or centre post) below 1.8 T at no load: not saturating, leakage risk.
* ``demagnetization`` — the lowest lumped magnet flux density at id = -Imax, iq = 0 (worst-case d-axis current) at the
  design magnet temperature, over the averaging positions, below the knee (Hk = 0.9 HcJ(T), D17). A lumped magnet
  branch averages over the magnet; edges and corners demagnetize first, so the margin is reported with the flag.
* ``characteristic_current`` (info) — psi_m / Ld against Imax: below Imax the machine has an MTPV region and in
  principle unlimited speed at constant power; above, a limited constant-power range.
* ``back_emf`` — no-load line-line back-EMF peak at maximum speed above the DC bus (uncontrolled generation risk).
* ``rotor_speed`` (D133) — rotor surface speed pi Dr n / 60 at maximum speed, a rule of thumb until a stress model
  exists: above 100 m/s, fillets in the magnet slots and a structural FEA are recommended (fatigue); above 120 m/s,
  risk of structural failure and a structural FEA is required. Surface magnets: the same limits, worded for the
  sleeve and magnet retention.
* ``magnet_eddy`` (info, surface magnets, WP36) — the excluded magnet eddy-current loss matters more for SPM.
* ``reluctance_torque`` (warning; information for surface magnets, whose saliency is low by design, WP36) —
  reluctance torque below 5 % of the MTPA torque at Imax: the q axis is saturated,
  the torque hardly changes with current angle, so the MTPA angle is poorly defined (the MTPA line can wander) and
  sits near id = 0, the edge of the flux maps (they cover id <= 0). Paul, WP25: a small tooth-coil motor with a large shaft.
* geometry and winding conflicts — the input :func:`fluxpathsim.model.check` issues (carried as ``issues``).
* loss notes — e.g. iron B above the steel's loss table at the rated point.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal, Optional

import numpy as np

SATURATION_LIMIT_T = 1.9
RELUCTANCE_SHARE_MIN = 0.05       # reluctance torque share at Imax below which the MTPA angle is flagged
BRIDGE_MIN_T = 1.8
ROTOR_SPEED_FATIGUE_MPS = 100.0   # rotor surface speed at maximum rpm above which fatigue is a concern (D133)
ROTOR_SPEED_FAILURE_MPS = 120.0   # ... above which structural failure is a risk (D133)

__all__ = ["Flag", "PMParameters", "BackEMF", "Results", "design_checks", "pm_parameters", "SATURATION_LIMIT_T",
           "BRIDGE_MIN_T", "ROTOR_SPEED_FATIGUE_MPS", "ROTOR_SPEED_FAILURE_MPS", "rotor_surface_speed_mps"]


@dataclass(frozen=True)
class Flag:
    level: Literal["warning", "info"]
    code: str
    message: str
    value: Optional[float] = None
    limit: Optional[float] = None


@dataclass
class PMParameters:
    """Machine-specific block of a PM machine (D31), at the rated point unless stated."""
    psi_m_Wb: float                 # lambda_d(0, 0)
    psi_d0_Wb: float                # lambda_d(0, iq_rated): magnet flux linkage under q load (D59)
    Ld_app_H: float                 # apparent, D56 / D59
    Lq_app_H: float
    Ldd_H: float                    # incremental
    Lqq_H: float
    Ldq_H: float
    Ld_small_H: float               # apparent Ld at small current (5 % Imax on the d-axis)
    Rs_ohm: float
    L_end_H: float
    rated_id_A: float
    rated_iq_A: float

    @property
    def saliency(self) -> float:
        return self.Lq_app_H / self.Ld_app_H

    @property
    def characteristic_current_A(self) -> float:
        """psi_m / Ld with the small-current Ld."""
        return self.psi_m_Wb / self.Ld_small_H

    def as_dict(self) -> dict:
        d = {k: getattr(self, k) for k in self.__dataclass_fields__}
        d["saliency"] = self.saliency
        d["characteristic_current_A"] = self.characteristic_current_A
        return d


@dataclass
class BackEMF:
    rpm: float
    E1_LL_rms_V: float              # fundamental
    E_LL_rms_V: float               # full waveform
    E_LL_peak_V: float              # full waveform peak
    harmonics: dict                 # odd order -> amplitude / fundamental (phase flux linkage)
    psi_1_Wb: float


@dataclass
class Results:
    """Everything one run produces (core + machine-specific block, D31)."""
    design_name: str
    machine_type: str
    mode: str                                   # "envelope" | "id0" | "fixed" (operating.control)
    points: list                                # OperatingPoint per speed (None where unreachable)
    rated: object                               # OperatingPoint at the corner (MTPA at Imax, base speed)
    envelope: object                            # performance.Envelope or None (fixed mode)
    efficiency_map: object                      # performance.EfficiencyMap or None
    back_emf: BackEMF
    machine: PMParameters
    flags: list
    issues: list                                # model.check() issues (warnings; errors stop a run)
    field_B_noload: dict                        # region key -> peak |B| (T), full machine (drawing hook, D32)
    field_B_rated: dict
    flux_map: object
    timings: dict = field(default_factory=dict)
    info: dict = field(default_factory=dict)

    # -- core scalars -----------------------------------------------------------------
    @property
    def base_speed_rpm(self) -> float:
        return self.envelope.base_speed_rpm if self.envelope is not None else float("nan")

    @property
    def typical(self):
        """Typical traction operating point (Paul, after WP24, D78): the MTPA torque at Imax/3, at 1/3 of the maximum
        speed, at minimum current (the efficiency-map rule). Kept in ``info`` (no change to the frozen fields);
        None if not reachable or in fixed mode."""
        return (self.info or {}).get("typical_point")

    @property
    def masses(self):
        """Active-part masses (:class:`fluxpathsim.mass.Masses`; Paul, D103 / D104). Kept in ``info`` (frozen fields
        unchanged); None for results made before D104."""
        return (self.info or {}).get("masses")

    @property
    def max_power_W(self) -> float:
        if self.envelope is not None:
            return self.envelope.max_power_W
        return max((p.P_shaft for p in self.points if p is not None), default=float("nan"))

    def summary(self) -> dict:
        """Headline scalars (SI units; for tables and the report)."""
        r = self.rated
        out = {"design": self.design_name, "machine_type": self.machine_type, "mode": self.mode,
               "rated_rpm": r.rpm, "rated_T_shaft_Nm": r.T_shaft, "rated_T_em_Nm": r.T_em, "rated_P_W": r.P_shaft,
               "rated_I_A": r.I, "rated_gamma_deg": r.gamma_deg, "rated_V_LL_rms": r.V_LL_rms,
               "rated_power_factor": r.power_factor, "rated_efficiency": r.efficiency,
               "base_speed_rpm": self.base_speed_rpm, "max_power_W": self.max_power_W,
               "back_emf_rpm": self.back_emf.rpm, "back_emf_E1_LL_rms_V": self.back_emf.E1_LL_rms_V,
               "back_emf_E_LL_rms_V": self.back_emf.E_LL_rms_V}
        t = self.typical
        if t is not None:
            out.update({"typical_rpm": t.rpm, "typical_T_shaft_Nm": t.T_shaft, "typical_P_W": t.P_shaft,
                        "typical_I_A": t.I, "typical_V_LL_rms": t.V_LL_rms, "typical_power_factor": t.power_factor,
                        "typical_efficiency": t.efficiency})
            out.update({f"typical_loss_{k}_W": v for k, v in t.losses.items()})
        if self.efficiency_map is not None:
            e, n, T = self.efficiency_map.peak()
            out.update({"peak_efficiency": e, "peak_efficiency_rpm": n, "peak_efficiency_T_Nm": T})
        out.update({f"pm_{k}": v for k, v in self.machine.as_dict().items()})
        if self.masses is not None:
            out.update({f"mass_{k}": v for k, v in self.masses.as_dict().items()})
        out.update({f"rated_loss_{k}_W": v for k, v in r.losses.items()})
        return out

    def points_table(self) -> list[dict]:
        return [p.as_dict() for p in self.points if p is not None]

    @property
    def warnings(self) -> list:
        return [f for f in self.flags if f.level == "warning"]


#: (current, speed) fractions of Imax and the maximum speed defining the typical operating point (D78)
TYPICAL_FRACTIONS = (1 / 3, 1 / 3)


def typical_point(m, speed_max_rpm: float, fractions=TYPICAL_FRACTIONS):
    """Typical traction operating point (D78): the MTPA EM torque at ``fractions[0]`` x Imax, delivered at
    ``fractions[1]`` x the maximum speed at minimum current (MTPA, or flux weakening if the voltage limit applies
    there). Most traction duty cycles cluster near this point and efficiency is usually optimised around it."""
    fi, fn = fractions
    n = fn * float(speed_max_rpm)
    if not (n > 0 and fi > 0):
        return None
    T = m.law(fi * m.Imax)[3]                     # the control law's torque (MTPA, or id = 0: D127)
    try:
        return m.torque_request(T, n, shaft=False)
    except Exception:
        return None


def pm_parameters(m, rated, L_end_H: float = float("nan")) -> PMParameters:
    fm = m.fm
    Ld, Lq = fm.apparent_inductances(rated.i_d, rated.i_q)
    inc = fm.incremental_inductances(rated.i_d, rated.i_q)
    Ld_small = fm.apparent_inductances(-0.05 * m.Imax, 0.0)[0]
    return PMParameters(fm.psi_m, float(fm.psi_d0(rated.i_q)), float(Ld), float(Lq), float(inc["Ldd"]),
                        float(inc["Lqq"]), float(inc["Ldq"]), float(Ld_small), m.Rs, float(L_end_H), rated.i_d,
                        rated.i_q)


def rotor_surface_speed_mps(design) -> float:
    """Rotor surface (tip) speed at the maximum speed, m/s: pi Dr n_max / 60, Dr the rotor outer diameter (over the
    sleeve for surface magnets)."""
    from fluxpathsim.model import derived
    return math.pi * derived(design).Dr_mm * 1e-3 * design.operating.speed_max_rpm / 60.0


def _rotor_speed_flag(design) -> Optional[Flag]:
    """Rule-of-thumb structural check on the rotor surface speed (D133; no stress model yet)."""
    v = rotor_surface_speed_mps(design)
    if not (v > ROTOR_SPEED_FATIGUE_MPS):
        return None
    nmax = design.operating.speed_max_rpm
    spm = getattr(design.rotor, "topology", "") == "SPM"
    head = f"Rotor surface speed {v:.0f} m/s at {nmax:.0f} rpm"
    if v > ROTOR_SPEED_FAILURE_MPS:
        what = ("the sleeve and magnet retention are at risk of structural failure" if spm
                else "the rotor is at risk of structural failure")
        return Flag("warning", "rotor_speed",
                    f"{head} exceeds {ROTOR_SPEED_FAILURE_MPS:g} m/s: {what}. A structural FEA of the rotor is "
                    "required (stresses are not checked by this program).", v, ROTOR_SPEED_FAILURE_MPS)
    if spm:
        advice = ("design the sleeve and magnet retention for it; a structural FEA is recommended to avoid "
                  "fatigue failure")
    else:
        advice = ("fillets in the magnet slots and a structural FEA are recommended to avoid rotor fatigue failure "
                  "(bridges and centre posts carry the highest stresses)")
    return Flag("warning", "rotor_speed",
                f"{head} exceeds {ROTOR_SPEED_FATIGUE_MPS:g} m/s: {advice}. Stresses are not checked by this "
                "program.", v, ROTOR_SPEED_FATIGUE_MPS)


def design_checks(design, m, rated, noload, demag_B: dict, back_emf: BackEMF, machine: PMParameters) -> list[Flag]:
    """Spec §4 design checks (see the module docstring)."""
    from fluxpathsim.model import derived

    flags: list[Flag] = []
    # saturation at the rated point
    if m.loss_model is not None:
        Bt, By = (float(x) for x in m.loss_model.stator_B(rated.i_d, rated.i_q))
        for name, B in (("tooth", Bt), ("yoke", By)):
            if B > SATURATION_LIMIT_T:
                flags.append(Flag("warning", "saturation",
                                  f"Stator {name} peak B {B:.2f} T at the rated point (MTPA at Imax, base speed) exceeds "
                                  f"{SATURATION_LIMIT_T} T: over-saturated.", B, SATURATION_LIMIT_T))
    # bridges at no load
    for name, B in sorted(noload.bridge_B.items()):
        if B < BRIDGE_MIN_T:
            flags.append(Flag("warning", "bridge",
                              f"Bridge {name} at {B:.2f} T at no load, below {BRIDGE_MIN_T} T: not saturating, magnet "
                              "leakage may be underestimated.", B, BRIDGE_MIN_T))
    # demagnetization at -Imax
    der = derived(design)
    if demag_B and der.B_knee_T is not None:
        Bmin = min(demag_B.values())
        if Bmin < der.B_knee_T:
            flags.append(Flag("warning", "demagnetization",
                              f"Lowest magnet flux density {Bmin:+.2f} T at id = -Imax "
                              f"({design.operating.Imax_A / math.sqrt(2):.4g} A rms), "
                              f"{design.materials.Tm_C:g} degC is below the knee ({der.B_knee_T:+.2f} T): "
                              "demagnetization risk.", Bmin, der.B_knee_T))
        elif Bmin - der.B_knee_T < 0.1:
            flags.append(Flag("info", "demagnetization",
                              f"Lowest lumped magnet B {Bmin:+.2f} T at id = -Imax is within 0.1 T of the knee "
                              f"({der.B_knee_T:+.2f} T); magnet edges see more field than the lumped average.",
                              Bmin, der.B_knee_T))
    # characteristic current
    Ich = machine.characteristic_current_A
    Im = design.operating.Imax_A
    if Ich < Im:
        msg = (f"Characteristic current psi_m / Ld = {Ich / math.sqrt(2):.0f} A rms is below Imax "
               f"({Im / math.sqrt(2):.4g} A rms): MTPV region; in principle "
               "unlimited speed at constant power.")
    else:
        msg = (f"Characteristic current psi_m / Ld = {Ich / math.sqrt(2):.0f} A rms is above Imax "
               f"({Im / math.sqrt(2):.4g} A rms): limited constant-power "
               "speed range.")
    flags.append(Flag("info", "characteristic_current", msg, Ich, Im))
    # back-EMF at maximum speed vs DC bus
    nmax = design.operating.speed_max_rpm
    Epk = back_emf.E_LL_peak_V * nmax / back_emf.rpm if back_emf.rpm > 0 else float("nan")
    if Epk > design.operating.Vdc_V:
        flags.append(Flag("warning", "back_emf",
                          f"No-load line-line back-EMF peak at {nmax:g} rpm is {Epk:.0f} V, above the {design.operating.Vdc_V:g} V "
                          "bus: uncontrolled generation if the inverter trips at speed.", Epk, design.operating.Vdc_V))
    # rotor surface speed at maximum speed (structural rule of thumb, D133)
    f_speed = _rotor_speed_flag(design)
    if f_speed is not None:
        flags.append(f_speed)
    # reluctance torque at Imax (MTPA well defined?)
    id_m, iq_m = rated.i_d, rated.i_q             # the MTPA point; under control "id0" the rated point is id = 0 (D127)
    if getattr(m, "control_law", "mtpa") != "mtpa":
        _, id_m, iq_m, _ = m.mtpa(m.Imax)
    T_mtpa = float(m.torque(id_m, iq_m))
    spm = getattr(design.rotor, "topology", "") == "SPM"
    if T_mtpa > 0 and spm:                       # WP36: low saliency is by design, so information only
        share = 1.0 - float(m.torque(0.0, m.Imax)) / T_mtpa
        g = math.degrees(math.atan2(-id_m, iq_m))
        flags.append(Flag("info", "reluctance_torque",
                          f"Surface magnets: the reluctance torque at Imax is {100 * max(share, 0.0):.1f} % of the MTPA "
                          f"torque (Ld and Lq nearly equal by design), so the MTPA angle ({g:.1f} deg) stays near "
                          "id = 0; the flux maps reach id = +0.1 Imax to cover it.", share, None))
    if T_mtpa > 0 and not spm:
        share = 1.0 - float(m.torque(0.0, m.Imax)) / T_mtpa
        if share < RELUCTANCE_SHARE_MIN:
            g = math.degrees(math.atan2(-id_m, iq_m))
            yoke = ""
            pk = getattr(m.fm, "peak_B", {}) or {}
            if "rotor yoke" in pk:
                from scipy.interpolate import RegularGridInterpolator
                Bry = float(RegularGridInterpolator((m.fm.id_A, m.fm.iq_A), pk["rotor yoke"])([id_m, iq_m])[0])
                yoke = f" (rotor yoke peak B {Bry:.2f} T)"
            flags.append(Flag("warning", "reluctance_torque",
                              f"Reluctance torque at Imax is only {100 * max(share, 0.0):.1f} % of the MTPA torque: the "
                              f"q axis is saturated{yoke}. Torque hardly changes with current angle, so the MTPA angle "
                              f"({g:.1f} deg) is poorly defined and the MTPA line can wander; it lies near id = 0, the "
                              "edge of the flux maps (id <= 0). Widen the q-axis path (rotor yoke, q-axis rib) or "
                              "lower Imax.", share, RELUCTANCE_SHARE_MIN))
    # surface magnets: magnet eddy-current loss (excluded) matters more (WP36)
    if spm:
        flags.append(Flag("info", "magnet_eddy",
                          "Surface magnets face the air gap directly, so the slot and winding harmonics induce eddy "
                          "currents in them: the magnet eddy-current loss, not modelled, can be a large share of the "
                          "losses at high speed (more so for tooth-coil windings and solid, unsegmented magnets), and "
                          "it heats the magnets. Efficiency at high speed reads high.", None, None))
    # loss notes at the rated point
    for note in rated.notes:
        flags.append(Flag("info", "loss_model", note))
    # bar (hairpin) windings: AC copper loss at maximum speed (WP32, D112)
    wres = derived(design).winding
    if wres is not None and wres.ac is not None:
        fmax = m.p * design.operating.speed_max_rpm / 60.0
        k = float(wres.ac_factor(fmax))
        r = float(wres.Rs_at(fmax)) / wres.Rs_ohm
        flags.append(Flag("info", "ac_copper",
                          f"Bar winding: in-slot AC resistance factor {k:.2f} at {fmax:.0f} Hz (maximum speed), so the "
                          f"phase resistance is {r:.2f} x Rs there (end turns at DC). Copper loss and voltage drop use "
                          f"it at every speed. Thinner bars (more hairpin layers) lower it.", k, None))
    return flags
