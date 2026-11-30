"""Input data model (Pydantic v2) and derived quantities.

Classes: ``Stator``, ``BarRotor`` / ``VRotor`` / ``DoubleVRotor`` / ``SurfaceRotor`` (discriminated by ``topology``),
``Winding``, ``Materials``, ``OperatingSpec``, ``Overrides``, ``MotorDesign``.
Units are carried in field names (``_mm``, ``_A``...). Every numeric input
carries GUI metadata (symbol, unit, label, typical range).

Validation is split in two levels:

* **Field level** (Pydantic): types, positivity, enumerations. A design that
  violates these cannot be constructed.
* **Design level** (:func:`check`): cross-field consistency (e.g. bore smaller
  than outer diameter, winding feasible). Returns a list of :class:`Issue`
  instead of raising, so the GUI can hold and display an inconsistent design.

Also: :func:`derived` (derived quantities, spec §3.2), JSON save/load
(``.ipm.json``) and :func:`summary` (text report).

Built in WP02. Material-dependent defaults (wt, hy from an analytic no-load
estimate, spec issue S3) and magnet Br / Hc at temperature added in WP03.
Rotor geometry (pockets, bridges, MEC regions; S4) from WP05; winding
factors, Rs and end turns are WP08.
"""

from __future__ import annotations

import copy
import json
import math
from dataclasses import dataclass, asdict
from fractions import Fraction
from pathlib import Path
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, ConfigDict, Field

from fluxpathsim.geometry.rotor import (RotorGeometry, RotorInputs, build_rotor, check_rotor, double_v_inputs,
                                   rotor_inputs, spm_inputs)
from fluxpathsim.geometry.stator import (StatorGeometry, build_stator, carter_exact, check_stator,
                                     stator_inputs)
from fluxpathsim.winding import WindingInputs, WindingResult, analyse, winding_issues

FORMAT_VERSION = 1
FILE_SUFFIX = ".ipm.json"


# ---------------------------------------------------------------------------
# Field helper carrying GUI metadata
# ---------------------------------------------------------------------------

def _f(default=..., *, symbol: str, unit: str, label: str,
       typical: tuple[float, float] | None = None, tip: str = "", **constraints):
    """Pydantic Field with metadata used by the GUI and reports."""
    extra = {"symbol": symbol, "unit": unit, "label": label, "typical": typical,
             "tooltip": tip or label}
    return Field(default, description=label, json_schema_extra=extra, **constraints)


class _Base(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)


# ---------------------------------------------------------------------------
# Input groups
# ---------------------------------------------------------------------------

class Stator(_Base):
    """Stator geometry. v1 slot shape: parallel teeth, trapezoidal flat-bottom slot (D5)."""

    Dso_mm: float = _f(symbol="Dso", unit="mm", label="Stator outer diameter", gt=0)
    Dsi_mm: float = _f(symbol="Dsi", unit="mm", label="Stator bore diameter", gt=0)
    L_mm: float = _f(symbol="L", unit="mm", label="Stack length", gt=0)
    Q: int = _f(symbol="Q", unit="-", label="Number of slots", ge=3)
    g_mm: float = _f(symbol="g", unit="mm", label="Air-gap length", typical=(0.3, 1.0), gt=0)
    wt_mm: Optional[float] = _f(None, symbol="wt", unit="mm", label="Tooth width",
                                tip="Parallel tooth width. Empty = default from B_tooth ~ 1.6 T at no load (WP03).",
                                gt=0)
    hy_mm: Optional[float] = _f(None, symbol="hy", unit="mm", label="Stator yoke height",
                                tip="Empty = default from B_yoke ~ 1.4 T at no load (WP03).", gt=0)
    bso_mm: float = _f(2.5, symbol="bso", unit="mm", label="Slot opening", typical=(1.5, 4.0), gt=0)
    hto_mm: float = _f(1.0, symbol="hto", unit="mm", label="Tooth-tip height", typical=(0.5, 2.0), gt=0)
    # WP31 (D108): bar (hairpin) slots. Defaults reproduce v1 (round wire in the D5 slot).
    slot_type: Literal["round_wire", "bar"] = _f("round_wire", symbol="slot", unit="-", label="Slot and conductor",
                                                 tip="Round wire in a trapezoidal slot with parallel teeth, or "
                                                     "rectangular bars (hairpins) in a parallel-sided slot.")
    bs_mm: Optional[float] = _f(None, symbol="bs", unit="mm", label="Slot width (bar slots)",
                                tip="Width of the parallel-sided slot; the teeth taper outwards. Empty = from the "
                                    "default tooth width (B_tooth ~ 1.6 T at no load) at the top of the slot.",
                                gt=0)
    liner_mm: float = _f(0.25, symbol="tl", unit="mm", label="Slot liner thickness (bar slots)",
                         typical=(0.15, 0.4), ge=0)


class BarRotor(_Base):
    """Single flat ("I" / bar) magnet per pole."""

    topology: Literal["I"] = "I"
    lm_mm: float = _f(symbol="lm", unit="mm", label="Magnet thickness", gt=0)
    wm_mm: float = _f(symbol="wm", unit="mm", label="Magnet slot width",
                      tip="Width of the rectangular magnet slot (the magnet's slot in the pocket). "
                          "Magnet width = fill fraction x wm.", gt=0)
    magnet_fill: float = _f(1.0, symbol="kmf", unit="-", label="Magnet fill fraction",
                            tip="Magnet width / magnet slot width, magnet centred in the slot. 1 = slot full "
                                "(IPM); 0 = empty slots (synchronous reluctance). The slot (barrier) is unchanged.",
                            typical=(0.5, 1.0), ge=0, le=1)
    dm_mm: float = _f(symbol="dm", unit="mm", label="Magnet depth below rotor surface",
                      tip="Radial distance from the rotor surface to the magnet's outer top corner "
                          "(end of the face towards the air gap).",
                      gt=0)
    tb_mm: float = _f(symbol="tb", unit="mm", label="Tangential bridge thickness",
                      tip="Uniform iron thickness between the end air pocket and the rotor surface.",
                      typical=(0.5, 1.5), gt=0)
    Dsh_mm: Optional[float] = _f(None, symbol="Dsh", unit="mm", label="Shaft diameter",
                                 tip="Empty = 0.3 x rotor diameter.", gt=0)


class VRotor(_Base):
    """Single V of two magnets per pole. Parameter definitions: S4 sketch, decision D27 (WP05)."""

    topology: Literal["V"] = "V"
    lm_mm: float = _f(symbol="lm", unit="mm", label="Magnet thickness", gt=0)
    wm_mm: float = _f(symbol="wm", unit="mm", label="Magnet slot width (per piece)",
                      tip="Width of each rectangular magnet slot. Magnet width = fill fraction x wm.", gt=0)
    magnet_fill: float = _f(1.0, symbol="kmf", unit="-", label="Magnet fill fraction",
                            tip="Magnet width / magnet slot width, magnet centred in the slot. 1 = slot full "
                                "(IPM); 0 = empty slots (synchronous reluctance). The slot (barrier) is unchanged.",
                            typical=(0.5, 1.0), ge=0, le=1)
    alpha_deg: float = _f(symbol="alpha", unit="deg", label="V angle (between magnets)",
                          tip="Angle between the two magnets' long axes, opening towards the air gap. "
                              "180 = flat (bar).",
                          typical=(110, 160), gt=60, le=180)
    dm_mm: float = _f(symbol="dm", unit="mm", label="Magnet depth below rotor surface",
                      tip="Radial distance from rotor surface to the outer top corner of the magnet.",
                      gt=0)
    tb_mm: float = _f(symbol="tb", unit="mm", label="Tangential bridge thickness",
                      typical=(0.5, 1.5), gt=0)
    tc_mm: float = _f(0.0, symbol="tc", unit="mm", label="Center post width",
                      tip="Iron post on the d-axis; the magnets' inner top corners sit at +-tc/2. "
                          "0 = no post (magnets touch).", ge=0)
    Dsh_mm: Optional[float] = _f(None, symbol="Dsh", unit="mm", label="Shaft diameter",
                                 tip="Empty = 0.3 x rotor diameter.", gt=0)


class DoubleVRotor(_Base):
    """Two V layers per pole (WP34). Each layer follows the single-V definitions (S4, D27); the outer layer uses the
    single V's field names, the inner layer the same names with 2. Bridge thickness and magnet fill are shared
    unless tb2 / fill2 are entered (Q6, D93). Sketch: docs/S6_double_v_parameters.png."""

    topology: Literal["VV"] = "VV"
    lm_mm: float = _f(symbol="lm1", unit="mm", label="Magnet thickness, outer layer", gt=0)
    wm_mm: float = _f(symbol="wm1", unit="mm", label="Magnet slot width per piece, outer layer",
                      tip="Width of each rectangular magnet slot of the outer V. Magnet width = fill fraction x wm1.",
                      gt=0)
    magnet_fill: float = _f(1.0, symbol="kmf", unit="-", label="Magnet fill fraction",
                            tip="Magnet width / magnet slot width, magnet centred in the slot; both layers unless "
                                "the inner layer's fill is entered. 1 = slot full (IPM); 0 = empty slots.",
                            typical=(0.5, 1.0), ge=0, le=1)
    alpha_deg: float = _f(symbol="alpha1", unit="deg", label="V angle, outer layer",
                          tip="Angle between the outer V's two magnet long axes, opening towards the air gap. "
                              "180 = flat.", typical=(110, 170), gt=60, le=180)
    dm_mm: float = _f(symbol="dm1", unit="mm", label="Magnet depth below rotor surface, outer layer",
                      tip="Radial distance from the rotor surface to the outer top corner of the outer layer's "
                          "magnet slot.", gt=0)
    tb_mm: float = _f(symbol="tb", unit="mm", label="Tangential bridge thickness",
                      tip="Uniform iron thickness between each end air pocket and the rotor surface; both layers "
                          "unless the inner layer's is entered.", typical=(0.5, 1.5), gt=0)
    tc_mm: float = _f(0.0, symbol="tc1", unit="mm", label="Center post width, outer layer",
                      tip="Iron post on the d-axis between the outer V's magnets. 0 = no post (magnets touch).",
                      ge=0)
    lm2_mm: float = _f(symbol="lm2", unit="mm", label="Magnet thickness, inner layer", gt=0)
    wm2_mm: float = _f(symbol="wm2", unit="mm", label="Magnet slot width per piece, inner layer",
                       tip="Width of each rectangular magnet slot of the inner V.", gt=0)
    alpha2_deg: float = _f(symbol="alpha2", unit="deg", label="V angle, inner layer",
                           tip="Angle between the inner V's two magnet long axes, opening towards the air gap.",
                           typical=(90, 150), gt=60, le=180)
    dm2_mm: float = _f(symbol="dm2", unit="mm", label="Magnet depth below rotor surface, inner layer",
                       tip="Radial distance from the rotor surface to the outer top corner of the inner layer's "
                           "magnet slot (its end nearest the surface, outside the outer layer's bridges).", gt=0)
    tc2_mm: float = _f(0.0, symbol="tc2", unit="mm", label="Center post width, inner layer",
                       tip="Iron post on the d-axis between the inner V's magnets. 0 = no post.", ge=0)
    tb2_mm: Optional[float] = _f(None, symbol="tb2", unit="mm", label="Bridge thickness, inner layer",
                                 tip="Empty = the same as the outer layer (tb).", typical=(0.5, 1.5), gt=0)
    magnet_fill2: Optional[float] = _f(None, symbol="kmf2", unit="-", label="Magnet fill fraction, inner layer",
                                       tip="Empty = the same as the outer layer.", ge=0, le=1)
    Dsh_mm: Optional[float] = _f(None, symbol="Dsh", unit="mm", label="Shaft diameter",
                                 tip="Empty = 0.3 x rotor diameter.", gt=0)


class SurfaceRotor(_Base):
    """Surface-mounted magnets on an inner rotor (WP36). The air gap g is measured to the sleeve surface (or the
    magnet surface without a sleeve), so the rotor outer diameter is Dsi - 2 g as for the interior-magnet rotors."""

    topology: Literal["SPM"] = "SPM"
    lm_mm: float = _f(symbol="hm", unit="mm", label="Magnet thickness (radial)", typical=(2.0, 8.0), gt=0)
    pole_arc: float = _f(0.8, symbol="alpha_p", unit="-", label="Magnet pole-arc fraction",
                         tip="Magnet arc / pole pitch. 1 = neighbouring magnets touch (a closed ring).",
                         typical=(0.65, 0.9), gt=0, le=1)
    magnetization: Literal["radial", "parallel"] = _f("radial", symbol="mag", unit="-", label="Magnetization",
                                                      tip="Radial: along the radius at every point of the arc. "
                                                          "Parallel: along the pole axis (typical of loaf-shaped "
                                                          "and pressed arc magnets).")
    sleeve_mm: float = _f(0.0, symbol="ts", unit="mm", label="Retaining sleeve thickness",
                          tip="Non-magnetic sleeve (glass or carbon fibre, stainless steel) over the magnets; it adds "
                              "to the magnetic gap. 0 = none (bonded magnets).", typical=(0.0, 1.5), ge=0)
    Dsh_mm: Optional[float] = _f(None, symbol="Dsh", unit="mm", label="Shaft diameter",
                                 tip="Empty = 0.3 x rotor diameter.", gt=0)

    @property
    def magnet_fill(self) -> float:
        """Surface magnets fill their arc (read by code shared with the interior-magnet rotors)."""
        return 1.0


Rotor = Annotated[Union[BarRotor, VRotor, DoubleVRotor, SurfaceRotor], Field(discriminator="topology")]


class Winding(_Base):
    poles: int = _f(symbol="2p", unit="-", label="Pole count", ge=2)
    Nph: int = _f(symbol="Nph", unit="-", label="Series turns per phase", ge=1)
    layers: Literal[1, 2] = _f(2, symbol="layers", unit="-", label="Coil sides per slot (round wire)",
                               tip="1: single layer (each slot holds one coil side). 2: double layer (two coil sides "
                                   "per slot: top / bottom in a distributed winding; side by side, often of two "
                                   "phases, in a tooth-coil winding).")
    coil_pitch_slots: Optional[int] = _f(None, symbol="y", unit="slots", label="Coil pitch",
                                         tip="Empty = best pitch for Q and 2p.", ge=1)
    a: int = _f(1, symbol="a", unit="-", label="Parallel paths", ge=1)
    kfill: float = _f(0.40, symbol="kfill", unit="-", label="Slot fill factor (copper / slot area)",
                      typical=(0.30, 0.55), gt=0, lt=1)
    # WP31 (D108): bar conductor; used only with stator.slot_type "bar"
    hairpin_layers: Literal[1, 2, 3, 4, 5, 6] = _f(2, symbol="Lh", unit="-", label="Hairpin layers (bar slots)",
                                             tip="Rows of hairpins: each layer puts 2 bars in every slot "
                                                 "(conductors per slot = 2 x layers), whatever their phases.")
    bar_width_mm: Optional[float] = _f(None, symbol="wb", unit="mm", label="Bar width (bar slots)",
                                       tip="Copper width of the bar. Empty = slot width less liner and enamel.", gt=0)
    bar_height_mm: Optional[float] = _f(None, symbol="hb", unit="mm", label="Bar height (bar slots)",
                                        tip="Copper height (radial) of the bar. Empty = the bars fill the slot "
                                            "depth below the wedge, less liner and enamel.", gt=0)
    bar_enamel_mm: float = _f(0.12, symbol="te", unit="mm", label="Bar enamel per side (bar slots)",
                              typical=(0.08, 0.2), ge=0)
    # WP32 (D112): hairpin end turns
    hairpin_leg_ext_mm: Optional[float] = _f(None, symbol="lext", unit="mm",
                                             label="Hairpin straight leg out of the core (bar slots)",
                                             tip="Straight leg length from the core end to the start of the twist, "
                                                 "each end. Empty = 2 x insulated bar width + 2 mm.", ge=0)
    hairpin_weld_mm: float = _f(10.0, symbol="lweld", unit="mm", label="Weld-end allowance per hairpin (bar slots)",
                                typical=(5.0, 20.0), ge=0,
                                tip="Extra conductor length per hairpin at the weld end: the two stripped leg "
                                    "ends and the joint.")


class Materials(_Base):
    """Library names are checked against the materials library by :func:`check`."""

    steel: str = _f(symbol="steel", unit="-", label="Lamination grade")
    kst: float = _f(0.96, symbol="kst", unit="-", label="Stacking factor", typical=(0.92, 0.98),
                    gt=0, le=1)
    magnet: str = _f(symbol="magnet", unit="-", label="Magnet grade")
    Tm_C: float = _f(100.0, symbol="Tm", unit="degC", label="Magnet temperature")
    conductor: Literal["copper", "aluminium"] = _f("copper", symbol="cond", unit="-", label="Conductor")
    Tw_C: float = _f(120.0, symbol="Tw", unit="degC", label="Winding temperature")
    iron_harmonic_factor: float = _f(1.5, symbol="kh_fe", unit="-", label="Iron-loss harmonic build-up factor",
                                     typical=(1.2, 2.0), ge=1,
                                     tip="Multiplies stator iron loss for PWM and slotting harmonics (WP17, D63)")


class OperatingSpec(_Base):
    Vdc_V: float = _f(symbol="Vdc", unit="V", label="DC-bus voltage", gt=0)
    Imax_A: float = _f(symbol="Imax", unit="A peak", label="Max phase current (peak)", gt=0)
    mmax: float = _f(0.95, symbol="mmax", unit="-", label="Max modulation index (of SVPWM linear limit)",
                     gt=0, le=1.1547)
    speed_max_rpm: float = _f(symbol="nmax", unit="rpm", label="Maximum speed", gt=0)
    speed_points: int = _f(50, symbol="Nn", unit="-", label="Speed points on envelope", ge=2,
                           tip="Speeds on the torque-speed curve. The efficiency and loss maps have their own "
                               "resolution (run settings).")
    speeds_rpm: Optional[list[float]] = _f(None, symbol="n_list", unit="rpm",
                                           label="Explicit speed list (overrides range)")
    control: Literal["envelope", "fixed", "id0"] = _f(
        "envelope", symbol="mode", unit="-", label="Control mode",
        tip="envelope: MTPA below base speed, then field weakening and MTPV; id0: id = 0 below base "
            "speed (iq only, the usual surface-magnet controller), field weakening above; fixed: one current and "
            "angle at every speed")
    fixed_I_A: Optional[float] = _f(None, symbol="I", unit="A peak", label="Fixed current (fixed mode)",
                                    ge=0)
    fixed_gamma_deg: Optional[float] = _f(None, symbol="gamma", unit="deg",
                                          label="Fixed current angle from q-axis (fixed mode)")


class Overrides(_Base):
    """Optional overrides of derived quantities (spec §3.2). Used from the WP that derives each one."""

    end_turn_length_mm: Optional[float] = _f(None, symbol="lend", unit="mm",
                                             label="End-turn length per side (WP08)", gt=0)
    Rs_ohm: Optional[float] = _f(None, symbol="Rs", unit="ohm", label="Phase resistance (WP08)", gt=0)
    end_leakage_coeff: Optional[float] = _f(None, symbol="lambda_e", unit="-",
                                            label="End-winding leakage coefficient", gt=0, le=2,
                                            tip="Permeance coefficient of the end-winding leakage L_end. Empty = "
                                                "0.3 for round-wire coils, 0.12 for hairpins (WP32, D112).")
    carter: Optional[float] = _f(None, symbol="kc", unit="-", label="Carter coefficient", ge=1)
    mech_loss_W_per_krpm2: Optional[float] = _f(None, symbol="k_mech", unit="W/krpm^2",
                                                label="Friction and windage coefficient (WP17)", ge=0,
                                                tip="P_mech = k (n / 1000 rpm)^2; empty: size-scaled default (D60, D63)")
    # WP30 part 2 (D104): the wire as wound; empty = chosen from the fill factor (then kfill is a target, else a check)
    wire_awg: Optional[float] = _f(None, symbol="AWG", unit="-", label="Wire size per strand (AWG)", ge=10, le=40,
                                   tip="Whole or half AWG size of one strand, 10-40. Empty: chosen from the fill "
                                       "factor kfill (with the strands, if given).")
    wire_strands: Optional[int] = _f(None, symbol="n_s", unit="-", label="Strands in hand", ge=1, le=200,
                                     tip="Parallel strands forming one conductor (one turn). Empty: chosen from the "
                                         "fill factor kfill (with the wire size, if given).")


class MotorDesign(_Base):
    format_version: int = FORMAT_VERSION
    name: str
    description: str = ""
    source: str = ""
    stator: Stator
    rotor: Rotor
    winding: Winding
    materials: Materials
    operating: OperatingSpec
    overrides: Overrides = Overrides()

    # ---- persistence -------------------------------------------------------
    def to_json(self) -> str:
        return self.model_dump_json(indent=2)

    @classmethod
    def from_json(cls, text: str) -> "MotorDesign":
        return cls.model_validate(migrate(json.loads(text)))

    def save(self, path: str | Path) -> Path:
        path = Path(path)
        if not path.name.endswith(FILE_SUFFIX):
            path = path.with_name(path.name + FILE_SUFFIX)
        path.write_text(self.to_json(), encoding="utf-8")
        return path

    @classmethod
    def load(cls, path: str | Path) -> "MotorDesign":
        return cls.model_validate(migrate(json.loads(Path(path).read_text(encoding="utf-8"))))


# ---------------------------------------------------------------------------
# File-format migration (D31)
# ---------------------------------------------------------------------------

# MIGRATIONS[n] upgrades a design dict from format version n to n + 1. Additive schema changes
# (optional fields whose default reproduces the old behaviour, e.g. magnet_fill, D30) need no entry;
# renames, removals and changed meanings do, together with a FORMAT_VERSION bump.
MIGRATIONS: dict = {}


def migrate(data: dict, target: int | None = None) -> dict:
    """Upgrade a design dict read from a file to the current format version (or ``target``).

    Raises ValueError for files newer than this code or with a missing upgrade step."""
    target = FORMAT_VERSION if target is None else target
    data = copy.deepcopy(data)                  # never modify the caller's dict
    ver = int(data.get("format_version", 1))
    if ver > target:
        raise ValueError(f"File format version {ver} is newer than supported ({target}). "
                         f"Update the program to open this file.")
    while ver < target:
        step = MIGRATIONS.get(ver)
        if step is None:
            raise ValueError(f"No upgrade from file format version {ver} to {ver + 1}.")
        data = step(data)
        ver += 1
        data["format_version"] = ver
    return data


# ---------------------------------------------------------------------------
# Derived quantities
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Sector:
    """Smallest repeating sector of the machine (D4)."""

    t: int                 # machine periodicity gcd(Q, p)
    slots: int             # slots in the modelled sector
    poles: int             # poles in the modelled sector
    antiperiodic: bool     # True: boundary condition is anti-periodic


@dataclass(frozen=True)
class Derived:
    Dr_mm: float                 # rotor outer diameter
    Dsh_mm: float                # shaft diameter (input or 0.3 Dr)
    slot_pitch_mm: float         # at the bore
    pole_pitch_mm: float         # at the bore
    q: Fraction                  # slots per pole per phase
    winding_type: str            # "distributed" (q >= 1) or "concentrated" (q < 1)
    coil_pitch_slots: int        # input or default
    sector: Sector
    slot_depth_total_mm: float   # (Dso - Dsi)/2 - hy   (tooth tip + body)
    slot_body_depth_mm: float    # slot_depth_total - hto  (spec §3.2)
    slot_width_top_mm: float     # top of the winding region (wedge corners), WP04
    slot_width_bottom_mm: float  # flat slot bottom
    slot_area_mm2: float         # winding region (above the tooth-tip wedge), WP04
    copper_area_per_slot_mm2: float
    carter: float                # exact (conformal-mapping) Carter coefficient, WP04 (D22)
    g_eff_mm: float              # gap the Carter coefficient is for: g, or g + sleeve + hm / mu_r (surface magnets)
    wt_mm: Optional[float]       # input, or default (S3); None if no default can be computed
    hy_mm: Optional[float]
    wt_source: str               # "input" | "default" | "unavailable"
    hy_source: str
    Br_T: Optional[float]        # magnet remanence at Tm (None if grade unknown)
    Hc_kA_m: Optional[float]     # coercivity of the linear recoil line at Tm
    B_knee_T: Optional[float]    # knee flux density at Tm (> 0: knee in 2nd quadrant)
    noload: Optional["NoLoadEstimate"]  # analytic no-load estimate used for the defaults
    slot_area_total_mm2: float = float("nan")   # all slot air incl. opening and wedge
    bs_mm: Optional[float] = None               # bar slots: slot width (input or default, D108)
    bs_source: str = ""
    stator: Optional["StatorGeometry"] = None   # full stator geometry (WP04); None if invalid
    rotor: Optional["RotorGeometry"] = None     # full rotor geometry (WP05); None if invalid
    winding: Optional["WindingResult"] = None   # layout, wire, Rs, end turns (WP08); None if invalid

    def as_dict(self) -> dict:
        d = asdict(self)
        d["q"] = str(self.q)
        return d


@dataclass(frozen=True)
class NoLoadEstimate:
    """Analytic no-load air-gap flux estimate (spec issue S3, decision D13).

    Magnet (Br, mu_r) in series with a Carter-corrected air gap over one pole,
    Phi_m = Br Am / (1 + mu_r kc g Am / (lm Ag)), less the leakage (D51, CP5; was a fixed
    factor 0.85, D13): the saturated bridges and center post, B_sat (2 tb + tc) L kst with
    B_sat = 2.0 T, and an allowance of 5 % of Phi_m for the end barriers:
    Phi = 0.95 Phi_m - Phi_bridges (floored at 0.3 Phi_m). Against the nonlinear MEC the gap
    flux is 4 % high for Ref-V and 8 % high for Ref-I (the fixed 0.85 gave 10 % and 20 %).
    Tooth flux peak uses Bg_avg / alpha_i, with alpha_i the magnet span over
    the pole pitch (clamped 0.5-1). Used only to propose wt and hy; the MEC
    reports the real flux densities.
    """

    phi_pole_Wb: float
    Bg_avg_T: float
    Bg_peak_T: float
    alpha_i: float
    wt_mm: float
    hy_mm: float


NOLOAD_BARRIER_LEAKAGE = 0.05   # end-barrier leakage allowance, fraction of the magnet flux (S3, D51)
NOLOAD_B_BRIDGE_T = 2.0         # saturated bridge / post flux density for the estimate (as D40)
B_TOOTH_TARGET_T = 1.6     # spec §3.1 default rule for wt
B_YOKE_TARGET_T = 1.4      # spec §3.1 default rule for hy


def spm_gap_mm(d: MotorDesign, mu_r: float, carter: float) -> tuple[float, float]:
    """Surface magnets (WP36): (effective gap for the Carter coefficient, g + sleeve + hm / mu_r; the magnetic length
    of the air-gap branch between a tooth and the magnet surface, kc (g + sleeve + hm / mu_r) - hm / mu_r). The
    magnet's own reluctance hm / mu_r is a branch of the rotor network, so only the slotting share of it is added
    to the gap."""
    r, g = d.rotor, d.stator.g_mm
    g_eff = g + r.sleeve_mm + r.lm_mm / mu_r
    return g_eff, carter * g_eff - r.lm_mm / mu_r


def noload_estimate(d: MotorDesign, Br_T: float, mu_r: float, carter: float) -> NoLoadEstimate:
    s, r, w, kst = d.stator, d.rotor, d.winding, d.materials.kst
    L = s.L_mm * 1e-3
    Dr = s.Dsi_mm - 2 * s.g_mm
    if r.topology == "SPM":                 # WP36: magnet arc in series with the gap (carter for g + ts + hm/mu_r)
        Rm = Dr / 2 - r.sleeve_mm
        th = r.pole_arc * math.pi / w.poles
        Am = 2 * th * (Rm - r.lm_mm / 2) * L * 1e-3
        Ag = math.pi * (s.Dsi_mm - s.g_mm) / w.poles * 1e-3 * L
        g_gap = spm_gap_mm(d, mu_r, carter)[1]
        phi_m = Br_T * Am / (1 + mu_r * g_gap * Am / (r.lm_mm * Ag))
        phi = (1 - NOLOAD_BARRIER_LEAKAGE) * phi_m          # inter-pole leakage allowance; no bridges
        Bg = phi / Ag
        alpha_i = min(1.0, max(0.5, r.pole_arc))
        return _noload_sizes(d, phi, Bg, alpha_i)
    f = r.magnet_fill                       # magnet centred in its slot (D30)
    if r.topology == "VV":                  # rough (WP34): the two layers in series, the inner layer's face and span
        f2 = f if r.magnet_fill2 is None else r.magnet_fill2
        Am = 2 * f2 * r.wm2_mm * L * 1e-3
        span = (1 + f2) * r.wm2_mm * math.sin(math.radians(r.alpha2_deg) / 2) + r.tc2_mm
        lm_eff = r.lm2_mm + (r.lm_mm if f > 0 else 0.0)
    elif r.topology == "V":
        Am = 2 * f * r.wm_mm * L * 1e-3
        span = (1 + f) * r.wm_mm * math.sin(math.radians(r.alpha_deg) / 2) + r.tc_mm
    else:
        Am = f * r.wm_mm * L * 1e-3
        span = f * r.wm_mm
    Ag = math.pi * (s.Dsi_mm - s.g_mm) / w.poles * 1e-3 * L
    if r.topology != "VV":
        lm_eff = r.lm_mm
    phi_m = Br_T * Am / (1 + mu_r * carter * s.g_mm * Am / (lm_eff * Ag))
    t_sat = (2 * r.tb_mm + getattr(r, "tc_mm", 0.0)) * 1e-3          # bridges (+ post) per pole
    if r.topology == "VV":                                            # + the inner layer's bridges and post
        t_sat += (2 * (r.tb2_mm or r.tb_mm) + r.tc2_mm) * 1e-3
    phi_b = NOLOAD_B_BRIDGE_T * t_sat * L * kst
    phi = max((1 - NOLOAD_BARRIER_LEAKAGE) * phi_m - phi_b, 0.3 * phi_m)
    Bg = phi / Ag
    alpha_i = min(1.0, max(0.5, span / (math.pi * Dr / w.poles)))
    return _noload_sizes(d, phi, Bg, alpha_i)


def _noload_sizes(d: MotorDesign, phi: float, Bg: float, alpha_i: float) -> NoLoadEstimate:
    """Default tooth width and yoke height from the no-load flux per pole (S3)."""
    s, kst = d.stator, d.materials.kst
    L = s.L_mm * 1e-3
    Bpk = Bg / alpha_i
    tau_s = math.pi * s.Dsi_mm / s.Q
    wt = Bpk * tau_s / (B_TOOTH_TARGET_T * kst)
    hy = phi / (2 * B_YOKE_TARGET_T * L * kst) * 1e3
    return NoLoadEstimate(phi_pole_Wb=phi, Bg_avg_T=Bg, Bg_peak_T=Bpk, alpha_i=alpha_i,
                          wt_mm=round(wt, 2), hy_mm=round(hy, 2))


def _magnet_state(d: MotorDesign):
    from fluxpathsim import materials
    lib = materials.library()
    if not lib.has_magnet(d.materials.magnet):
        return None
    return lib.magnet(d.materials.magnet).at(d.materials.Tm_C)


def machine_sector(Q: int, poles: int) -> Sector:
    """Smallest repeating sector: t = gcd(Q, p); half-sector with anti-periodic
    boundary when Q/t is even (Bianchi & Bolognani)."""
    p = poles // 2
    t = math.gcd(Q, p)
    if (Q // t) % 2 == 0:
        return Sector(t=t, slots=Q // (2 * t), poles=p // t, antiperiodic=True)
    return Sector(t=t, slots=Q // t, poles=2 * p // t, antiperiodic=False)


def layout_layers(d: "MotorDesign") -> tuple[int, int]:
    """(layers for the default pitch, layers for the layout): round wire (w.layers, w.layers); bar windings
    (1, hairpin layers) - every hairpin layer is a double-layer pattern (D108), and the default pitch is full pitch
    so each slot holds one phase, as in production hairpin stators (D110)."""
    if d.stator.slot_type == "bar":
        return 1, d.winding.hairpin_layers
    return d.winding.layers, d.winding.layers


def default_coil_pitch(Q: int, poles: int, layers: int) -> int:
    """Default coil pitch in slots.

    Single layer: full pitch. Double layer: about 5/6 pitch when the pole
    pitch is 5 slots or more, otherwise the nearest pitch not exceeding the
    pole pitch (1 for concentrated windings).
    """
    tau = Q / poles
    if layers == 1:
        return max(1, round(tau))
    if tau >= 5:
        return max(1, round(5 * tau / 6))
    return max(1, math.floor(tau))


def carter_coefficient(slot_pitch: float, bso: float, g: float) -> float:
    """Classical Carter coefficient approximation, gamma = (bso/g)^2 / (5 + bso/g).

    Kept for comparison; ``derived()`` uses the exact form
    :func:`fluxpathsim.geometry.stator.carter_exact` from WP04 (D22)."""
    ratio = bso / g
    gamma = ratio ** 2 / (5 + ratio)
    return slot_pitch / (slot_pitch - gamma * g)


def derived(d: MotorDesign) -> Derived:
    s, w = d.stator, d.winding
    Dr = s.Dsi_mm - 2 * s.g_mm
    Dsh = d.rotor.Dsh_mm if d.rotor.Dsh_mm is not None else 0.3 * Dr
    tau_s = math.pi * s.Dsi_mm / s.Q
    q = Fraction(s.Q, 3 * w.poles)
    y = w.coil_pitch_slots or default_coil_pitch(s.Q, w.poles, layout_layers(d)[0])

    # Magnet at temperature (also needed for the surface-magnet gap, WP36).
    mag = _magnet_state(d)
    spm = d.rotor.topology == "SPM"
    g_eff = spm_gap_mm(d, mag.mu_r if mag is not None else 1.05, 1.0)[0] if spm else s.g_mm
    kc = d.overrides.carter or carter_exact(tau_s, s.bso_mm, g_eff)

    # Default tooth / yoke (S3).
    no_magnet = d.rotor.magnet_fill == 0     # synchronous reluctance: S3 default rule has no flux to size for
    est = noload_estimate(d, mag.Br_T, mag.mu_r, kc) if mag is not None and not no_magnet else None
    hy, wt = s.hy_mm, s.wt_mm
    wt_src = "input" if wt is not None else ("default" if est else "unavailable")
    hy_src = "input" if hy is not None else ("default" if est else "unavailable")
    if est is not None:
        wt = est.wt_mm if wt is None else wt
        hy = est.hy_mm if hy is None else hy

    # Slot geometry (parallel teeth, flat bottom, 30 degree wedge; D5, WP04).
    depth_tot = body = w_top = w_bot = area = area_tot = float("nan")
    geo = None
    if hy is not None:
        depth_tot = (s.Dso_mm - s.Dsi_mm) / 2 - hy
        body = depth_tot - s.hto_mm
    bar = s.slot_type == "bar"
    bs, bs_src = None, ""
    if bar:                                   # parallel-sided slot (D108); wt becomes the narrowest tooth width
        bs, bs_src = s.bs_mm, "input"
        if bs is None and est is not None and hy is not None:
            a_ = math.pi / s.Q                # slot width of the D5 slot with the default wt, at the tip level
            bs = round(2 * ((s.Dsi_mm / 2 + s.hto_mm) * math.tan(a_) - est.wt_mm / (2 * math.cos(a_))), 2)
            bs_src = "default"
        wt, wt_src = (wt if wt is not None else 0.0), "from slot width"
    if hy is not None and wt is not None and (not bar or bs is not None):
        si = stator_inputs(s.Dso_mm, s.Dsi_mm, s.L_mm, s.Q, wt, hy, s.bso_mm, s.hto_mm, bs if bar else None)
        if not any(i.level == "error" for i in check_stator(si)):
            geo = build_stator(si)
            if bar:
                wt = geo.wt_min_mm
            sp = geo.slot
            w_top, w_bot = sp.width_wedge_top, sp.width_bottom
            area, area_tot = sp.area_winding, sp.area_total
            if d.overrides.carter is None:
                kc = geo.carter(g_eff)                # effective opening (open slots)

    wres = None
    if geo is not None and wt is not None:
        wi = winding_inputs(d, geo, wt)
        if wi is not None:
            try:
                wres = analyse(wi, l_end_override_mm=d.overrides.end_turn_length_mm,
                               Rs_override_ohm=d.overrides.Rs_ohm, wire_size=d.overrides.wire_awg,
                               wire_strands=d.overrides.wire_strands,
                               lambda_end_override=d.overrides.end_leakage_coeff)
            except ValueError:
                wres = None

    ri = rotor_geometry_inputs(d, Dr, Dsh)
    geo_r = None if any(i.level == "error" for i in check_rotor(ri)) else build_rotor(ri)

    return Derived(
        Dr_mm=Dr, Dsh_mm=Dsh, slot_pitch_mm=tau_s, pole_pitch_mm=math.pi * s.Dsi_mm / w.poles,
        q=q, winding_type="distributed" if q >= 1 else "concentrated", coil_pitch_slots=y,
        sector=machine_sector(s.Q, w.poles),
        slot_depth_total_mm=depth_tot, slot_body_depth_mm=body,
        slot_width_top_mm=w_top, slot_width_bottom_mm=w_bot, slot_area_mm2=area,
        copper_area_per_slot_mm2=(area * w.kfill if not (bar and wres is not None)
                                  else wres.wire.area_cu_mm2 * wres.conductors_per_slot),
        carter=kc, g_eff_mm=g_eff, wt_mm=None if (bar and geo is None) else wt, hy_mm=hy,
        wt_source=wt_src, hy_source=hy_src,
        Br_T=mag.Br_T if mag else None, Hc_kA_m=mag.Hc_A_per_m / 1e3 if mag else None,
        B_knee_T=mag.B_knee_T if mag else None, noload=est,
        slot_area_total_mm2=area_tot, stator=geo, rotor=geo_r, winding=wres, bs_mm=bs, bs_source=bs_src,
    )


def winding_inputs(d: MotorDesign, geo: "StatorGeometry", wt: float) -> Optional[WindingInputs]:
    """Winding-analysis inputs from the design and its stator geometry (None if the conductor is unknown)."""
    from fluxpathsim import materials
    w, s = d.winding, d.stator
    lib = materials.library()
    try:
        rho = lib.conductor(d.materials.conductor).resistivity(d.materials.Tw_C)
    except KeyError:
        return None
    sp = geo.slot
    y_w, y_b = sp.wedge_corner[1], sp.y_bottom
    y_m = (y_w + y_b) / 2
    return WindingInputs(
        Q=s.Q, poles=w.poles, layers=layout_layers(d)[1],
        pitch=w.coil_pitch_slots or default_coil_pitch(s.Q, w.poles, layout_layers(d)[0]), Nph=w.Nph, a=w.a,
        kfill=w.kfill, L_mm=s.L_mm, winding_area_mm2=sp.area_winding, winding_depth_mm=y_b - y_w,
        r_mid_mm=y_m, slot_width_mid_mm=2 * float(geo.inputs.half_width(y_m)), wt_mm=wt,
        resistivity_ohm_m=rho, Imax_A=d.operating.Imax_A, bar=s.slot_type == "bar",
        slot_width_mm=float(geo.inputs.bs) if geo.inputs.bs is not None else float("nan"),
        bar_width_mm=w.bar_width_mm, bar_height_mm=w.bar_height_mm, bar_enamel_mm=w.bar_enamel_mm,
        liner_mm=s.liner_mm, hairpin_leg_ext_mm=w.hairpin_leg_ext_mm, hairpin_weld_mm=w.hairpin_weld_mm)


def rotor_geometry_inputs(d: MotorDesign, Dr: float, Dsh: float) -> RotorInputs:
    r = d.rotor
    if r.topology == "SPM":
        return spm_inputs(Dr, Dsh, d.stator.L_mm, d.winding.poles, r.lm_mm, r.pole_arc, r.sleeve_mm, r.magnetization)
    if r.topology == "VV":
        return double_v_inputs(Dr, Dsh, d.stator.L_mm, d.winding.poles,
                               dict(lm=r.lm_mm, wm=r.wm_mm, alpha_deg=r.alpha_deg, dm=r.dm_mm, tc=r.tc_mm),
                               dict(lm=r.lm2_mm, wm=r.wm2_mm, alpha_deg=r.alpha2_deg, dm=r.dm2_mm, tc=r.tc2_mm),
                               tb=r.tb_mm, fill=r.magnet_fill, tb2=r.tb2_mm, fill2=r.magnet_fill2)
    if r.topology == "V":
        return rotor_inputs("V", Dr, Dsh, d.stator.L_mm, d.winding.poles, r.lm_mm, r.wm_mm, r.dm_mm, r.tb_mm,
                            r.alpha_deg, r.tc_mm, r.magnet_fill)
    return rotor_inputs("I", Dr, Dsh, d.stator.L_mm, d.winding.poles, r.lm_mm, r.wm_mm, r.dm_mm, r.tb_mm,
                        fill=r.magnet_fill)


# ---------------------------------------------------------------------------
# Design-level checks
# ---------------------------------------------------------------------------

from fluxpathsim._issues import Issue  # noqa: E402  (re-exported; shared with geometry)


def _bar_room_issue(d: MotorDesign, der: Derived) -> Issue:
    """Why the bars do not fit (bar slots with no room left for a bar): the slot is too narrow or too shallow for the
    liner, the enamel and the hairpin layers. Names the binding dimension and the inputs that can fix it, so the
    window can point at them (Paul, 2026-11-21: which dimension still needs adjusting is not always obvious)."""
    s, w = d.stator, d.winding
    sp = der.stator.slot
    t, e, n = s.liner_mm, w.bar_enamel_mm, 2 * w.hairpin_layers
    bs = float(der.stator.inputs.bs) if der.stator.inputs.bs is not None else float("nan")
    depth = sp.y_bottom - sp.wedge_corner[1]
    if w.bar_width_mm is None and bs - 2 * t - 2 * e <= 0:
        return Issue("error", "stator.bs_mm",
                     f"The slot ({bs:.2f} mm wide) leaves no room for a bar after the liner ({t:g} mm) and the enamel "
                     f"({e:g} mm) on each side; widen the slot or thin the liner or enamel.",
                     related=("stator.liner_mm", "winding.bar_enamel_mm", "stator.Dsi_mm"), part="winding")
    if w.bar_height_mm is None and (depth - 2 * t) / n - 2 * e <= 0:
        return Issue("error", "stator.hy_mm",
                     f"The slot is only {max(depth, 0):.2f} mm deep below the wedge: no room for {n} bars "
                     f"({w.hairpin_layers} hairpin layers) with liner and enamel. Deepen the slot (larger outer "
                     "diameter, thinner yoke or tooth tip) or use fewer hairpin layers.",
                     related=("stator.Dso_mm", "stator.hto_mm", "winding.hairpin_layers", "stator.Dsi_mm"),
                     part="winding")
    return Issue("error", "winding.bar_enamel_mm", "The slot liner and bar enamel leave no room for the bars.",
                 related=("stator.liner_mm", "winding.bar_width_mm", "winding.bar_height_mm", "stator.bs_mm"),
                 part="winding")


def check(d: MotorDesign) -> list[Issue]:
    """Cross-field consistency checks: basic (WP02), stator geometry (WP04),
    rotor geometry (WP05: pocket/shaft overlap, bridge, post and q-rib limits)."""
    out: list[Issue] = []
    E = lambda f, m, rel=(), part="": out.append(Issue("error", f, m, related=rel, part=part))
    W = lambda f, m: out.append(Issue("warning", f, m))
    s, w, r, op = d.stator, d.winding, d.rotor, d.operating

    if s.Dsi_mm >= s.Dso_mm:
        E("stator.Dsi_mm", "Bore diameter must be smaller than outer diameter.")
    if s.Q % 3:
        E("stator.Q", "Number of slots must be a multiple of 3 for a 3-phase winding.")
    if w.poles % 2:
        E("winding.poles", "Pole count must be even.")
    if not out:
        t = math.gcd(s.Q, w.poles // 2)
        if (s.Q // t) % 3:
            E("winding.poles", f"{s.Q} slots / {w.poles} poles cannot carry a balanced 3-phase winding.")
        bar = s.slot_type == "bar"
        if w.layers == 1 and not bar and s.Q % 6:
            E("winding.layers", "Single-layer winding needs a slot count divisible by 6.")
        if Fraction(s.Q, 3 * w.poles) < Fraction(1, 4):
            W("stator.Q", "Fewer than 1/4 slot per pole per phase: unusual combination.")
        if not out and not (w.coil_pitch_slots is not None and w.coil_pitch_slots > s.Q // 2):
            y = w.coil_pitch_slots or default_coil_pitch(s.Q, w.poles, layout_layers(d)[0])
            out.extend(winding_issues(s.Q, w.poles, layout_layers(d)[1], y, w.Nph, w.a, bar=bar))  # (WP08)
    from fluxpathsim import materials
    lib = materials.library()
    if not lib.has_steel(d.materials.steel):
        E("materials.steel", f"Unknown lamination grade '{d.materials.steel}'. "
          f"Library grades: {', '.join(lib.steel_names())}.")
    if not lib.has_magnet(d.materials.magnet):
        E("materials.magnet", f"Unknown magnet grade '{d.materials.magnet}'. "
          f"Library grades: {', '.join(lib.magnet_names())}.")
    else:
        mg = lib.magnet(d.materials.magnet)
        if d.materials.Tm_C > mg.Tmax_C:
            W("materials.Tm_C", f"Magnet temperature {d.materials.Tm_C:g} degC exceeds the "
              f"{mg.name} maximum working temperature ({mg.Tmax_C:g} degC).")
    if out and any(i.level == "error" for i in out):
        return out

    der = derived(d)
    if r.magnet_fill == 0:
        for f, v in (("stator.wt_mm", s.wt_mm), ("stator.hy_mm", s.hy_mm)):
            if v is None:
                E(f, "Enter a value: the default rule sizes teeth and yoke from magnet flux, and this design has "
                     "no magnets (magnet fill fraction 0).", ("rotor.magnet_fill",), "stator")
    if s.slot_type == "bar":                                # bar slots (D108)
        if der.bs_mm is None:
            E("stator.bs_mm", "Enter the slot width: its default needs the magnet flux and the yoke height.",
              ("stator.hy_mm",), "stator")
        if der.stator is not None and der.winding is None and not any(i.field.startswith("winding") for i in out):
            out.append(_bar_room_issue(d, der))
    if s.slot_type == "bar" and der.bs_mm is not None and der.hy_mm is not None:
        out.extend(check_stator(stator_inputs(s.Dso_mm, s.Dsi_mm, s.L_mm, s.Q, 0.0, der.hy_mm, s.bso_mm,
                                              s.hto_mm, der.bs_mm)))
    elif s.slot_type != "bar" and der.wt_mm is not None and der.hy_mm is not None:  # stator geometry checks (WP04)
        out.extend(check_stator(stator_inputs(s.Dso_mm, s.Dsi_mm, s.L_mm, s.Q, der.wt_mm, der.hy_mm,
                                              s.bso_mm, s.hto_mm)))
    if s.g_mm >= s.Dsi_mm / 20:
        W("stator.g_mm", "Air gap is unusually large compared with the bore.")
    out.extend(check_rotor(rotor_geometry_inputs(d, der.Dr_mm, der.Dsh_mm)))    # rotor geometry (WP05)
    if der.rotor is not None and lib.has_steel(d.materials.steel):     # thin webs vs lamination (D121)
        from fluxpathsim.geometry.rotor import stamping_issues
        out.extend(stamping_issues(der.rotor, lib.steel(d.materials.steel).thickness_mm))
    if der.winding is not None:
        out.extend(der.winding.issues)                                           # wire warnings (WP08)
    if w.coil_pitch_slots is not None and w.coil_pitch_slots > s.Q // 2:
        E("winding.coil_pitch_slots", f"Coil pitch larger than half the slots (at most {s.Q // 2} for {s.Q} slots).")
    g = d.overrides.wire_awg
    if g is not None and abs(2 * g - round(2 * g)) > 1e-9:
        E("overrides.wire_awg", "Wire size must be a whole or half AWG size (e.g. 17 or 17.5).")
    if w.layers == 1 and s.slot_type != "bar" and w.coil_pitch_slots not in (None, s.Q // w.poles):
        W("winding.coil_pitch_slots", "Single-layer windings are normally full pitch.")
    if s.slot_type == "bar" and w.coil_pitch_slots is not None and w.coil_pitch_slots <= s.Q // 2:
        from fluxpathsim.winding import build_layout                 # two phases in a slot (D110)
        C = build_layout(s.Q, w.poles, w.hairpin_layers, w.coil_pitch_slots, bar=True).C
        shared = int(((abs(C).sum(axis=2) > 0).sum(axis=0) > 1).sum())
        if shared:
            W("winding.coil_pitch_slots", f"Coil pitch {w.coil_pitch_slots} puts two phases in {shared} of {s.Q} "
              "slots (a short-pitched or 'staggered' hairpin winding): a smoother MMF, but bars of different "
              "phases sit side by side at large voltage differences. Production hairpin stators normally use full "
              "pitch, one phase per slot.")
    if op.control == "fixed" and (op.fixed_I_A is None or op.fixed_gamma_deg is None):
        E("operating.control", "Fixed control mode needs a current and a current angle.")
    if op.fixed_I_A is not None and op.fixed_I_A > op.Imax_A:
        W("operating.fixed_I_A", "Fixed current exceeds the maximum current.")
    return out


# ---------------------------------------------------------------------------
# Metadata access and text summary
# ---------------------------------------------------------------------------

INPUT_GROUPS = {"stator": Stator, "winding": Winding, "materials": Materials,
                "operating": OperatingSpec, "overrides": Overrides}
ROTOR_CLASSES = {"I": BarRotor, "V": VRotor, "VV": DoubleVRotor, "SPM": SurfaceRotor}


def field_info(model_cls: type[BaseModel]) -> dict[str, dict]:
    """GUI metadata for each field of an input group."""
    out = {}
    for name, fi in model_cls.model_fields.items():
        extra = fi.json_schema_extra if isinstance(fi.json_schema_extra, dict) else {}
        if "symbol" in extra:
            out[name] = {**extra, "required": fi.is_required(), "default": None if fi.is_required() else fi.default}
    return out


def _fmt(x: Optional[float]) -> str:
    return "-" if x is None else f"{x:.2f}"


def summary(d: MotorDesign) -> str:
    """Human-readable summary of inputs and derived quantities."""
    der = derived(d)
    lines = [f"Design: {d.name}", f"  {d.description}" if d.description else "", ""]

    def group(title, obj, cls):
        lines.append(title)
        meta = field_info(cls)
        for k, m in meta.items():
            v = getattr(obj, k)
            if v is None:
                v = "(default)"
            lines.append(f"  {m['label']:<45} {m['symbol']:>7} = {v} {m['unit'] if m['unit'] != '-' else ''}")
        lines.append("")

    group("Stator", d.stator, Stator)
    group(f"Rotor ({d.rotor.topology})", d.rotor, ROTOR_CLASSES[d.rotor.topology])
    group("Winding", d.winding, Winding)
    group("Materials", d.materials, Materials)
    group("Operating", d.operating, OperatingSpec)

    sec = der.sector
    lines += [
        "Derived",
        f"  Rotor diameter Dr                 = {der.Dr_mm:.2f} mm",
        f"  Shaft diameter                    = {der.Dsh_mm:.2f} mm",
        f"  Slot pitch / pole pitch (bore)    = {der.slot_pitch_mm:.3f} / {der.pole_pitch_mm:.3f} mm",
        f"  Slots per pole per phase q        = {der.q} ({der.winding_type})",
        f"  Coil pitch                        = {der.coil_pitch_slots} slots",
        f"  Modelled sector                   = {sec.slots} slots, {sec.poles} pole(s), "
        f"{'anti-periodic' if sec.antiperiodic else 'periodic'} (t = {sec.t})",
        f"  Slot depth total / body           = {der.slot_depth_total_mm:.2f} / {der.slot_body_depth_mm:.2f} mm",
        f"  Slot width top / bottom           = {der.slot_width_top_mm:.2f} / {der.slot_width_bottom_mm:.2f} mm",
        f"  Slot area winding / total         = {der.slot_area_mm2:.1f} / {der.slot_area_total_mm2:.1f} mm2",
        f"  Copper area per slot              = {der.copper_area_per_slot_mm2:.1f} mm2",
        f"  Carter coefficient                = {der.carter:.4f}",
        f"  Tooth width wt / yoke height hy   = {_fmt(der.wt_mm)} ({der.wt_source}) / "
        f"{_fmt(der.hy_mm)} ({der.hy_source}) mm",
    ]
    if der.stator is not None:
        g = der.stator
        lines += [
            "  Stator MEC regions (length x width, per tooth / slot pitch):",
            f"    tooth tip  {g.tooth_tip.length_mm:6.2f} x {g.tooth_tip.width_mm:6.2f} mm  (equivalent width)",
            f"    tooth body {g.tooth_body.length_mm:6.2f} x {g.tooth_body.width_mm:6.2f} mm",
            f"    yoke       {g.yoke.length_mm:6.2f} x {g.yoke.width_mm:6.2f} mm  (equivalent; thinnest "
            f"{g.yoke_min_mm:.2f} mm at slot corners)",
            f"    wedge height {g.slot.h_wedge:.2f} mm, opening {g.slot.opening_width:.2f} mm",
        ]
    if der.rotor is not None:
        g = der.rotor
        lines += [f"  Rotor MEC regions ({g.topology}; length x width per branch, x count per pole):"]
        wn = max(22, max(len(reg.name) + 1 for reg in g.regions.values()))
        for k, reg in g.regions.items():
            lines.append(f"    {reg.name:<{wn}}{reg.length_mm:7.2f} x {reg.width_mm:6.2f} mm  x{g.counts[k]}")
        if g.spm is not None:                               # surface magnets (WP36)
            sm = g.spm
            lines += [
                f"    magnet arc {math.degrees(2 * sm.theta_m):.2f} deg mechanical ({sm.magnetization}), radii "
                f"{sm.Rbi:.2f} - {sm.Rm:.2f} mm, sleeve {sm.sleeve:.2f} mm; gap between magnets {sm.interpole_mm:.2f} "
                f"mm; back iron {sm.back_iron_mm:.2f} mm",
                f"    magnet {g.magnet_area_mm2:.1f} mm2/pole; magnetic gap g + ts + hm/mu_r (for the Carter coefficient) "
                f"{der.g_eff_mm:.3f} mm",
            ]
    if der.rotor is not None and der.rotor.spm is None:
        g = der.rotor
        lines += [
            f"    magnet fill {g.inputs.fill:.2f} (magnet {g.magnet_face_mm:.2f} mm of {g.slot_width_mm:.2f} mm slot "
            f"per pole)",
            f"    bridge span {math.degrees(g.phi_OB - g.phi_OT):.2f} deg{' (outer layer)' if g.inner_corners is not None else ''}, q-rib min {g.rib_min_mm:.2f} mm, "
            f"rotor yoke min {g.yoke_min_mm:.2f} mm",
            f"    magnet {g.magnet_area_mm2:.1f} mm2/pole, pocket air {g.air_area_mm2:.1f} mm2/pole",
        ]
        if g.inner_corners is not None:                     # double V (WP34)
            lines.append(f"    inner layer: bridge span {math.degrees(g.phi_OB2 - g.phi_OT2):.2f} deg; channel between "
                         f"layers thinnest {g.channel_min_mm:.2f} mm, at the surface "
                         f"{math.degrees(g.phi_OT2 - g.phi_OB):.2f} deg")
    if der.winding is not None:
        r = der.winding
        lay = r.layout
        wire = r.wire.label if r.wire else "none fits"
        lines += [
            f"  Winding: {lay.layers} layer(s) ({lay.arrangement}), pitch {lay.pitch}, {lay.coils_per_phase} coils/phase "
            f"x {r.turns_per_coil} turns, {r.conductors_per_slot} conductors/slot",
            f"    kw1 {r.kw1:.4f} (kp {r.kp1:.4f}, kd {r.kd1:.4f}); repeats every {r.period_slots} slots"
            f"{' (anti-periodic)' if r.antiperiodic else ''}",
            f"    wire {wire}: {r.wire.area_cu_mm2 if r.wire else float('nan'):.3f} mm2 Cu per conductor "
            f"(target {r.target_area_mm2:.3f}), fill {r.fill_achieved:.3f} of kfill {r.inputs.kfill:.2f}, "
            f"insulated {r.fill_gross:.2f}",
            f"    end turn {r.l_end_mm:.1f} mm/end ({r.l_end_source}), MLT {r.mlt_mm:.1f} mm, "
            f"Rs {r.Rs_ohm * 1e3:.2f} mOhm at {d.materials.Tw_C:g} degC ({r.Rs_source}), "
            f"L_end {r.L_end_H * 1e6:.1f} uH, J {r.J_rms_A_mm2:.1f} A/mm2 rms at Imax",
        ]
        if r.ends is not None:                                   # hairpin end turns and AC factor (WP32)
            e = r.ends
            fmax = d.winding.poles / 2 * d.operating.speed_max_rpm / 60
            lines += [
                f"    hairpin ends: crown {e.crown_mean_mm:.1f} / weld {e.weld_mean_mm:.1f} mm per hairpin "
                f"(leg {e.l_ext_mm:.1f} mm straight, {e.l_ext_source}; twist {min(e.alpha_deg):.1f}-"
                f"{max(e.alpha_deg):.1f} deg), height {e.height_crown_mm:.1f} / {e.height_weld_mm:.1f} mm; "
                f"lambda_e {r.lambda_end:g}",
                f"    AC factor (Dowell, in slot) {float(r.ac_factor(fmax)):.2f} at {fmax:.0f} Hz (max speed): "
                f"Rs x {float(r.Rs_at(fmax)) / r.Rs_ohm:.2f}",
            ]
    if der.Br_T is not None:
        lines += [
            f"  Magnet at Tm: Br / Hc / B_knee    = {der.Br_T:.3f} T / {der.Hc_kA_m:.0f} kA/m / "
            f"{der.B_knee_T:+.2f} T",
        ]
    if der.noload is not None:
        n = der.noload
        lines += [
            f"  No-load estimate (S3): flux/pole  = {n.phi_pole_Wb * 1e3:.3f} mWb, Bg avg / peak "
            f"{n.Bg_avg_T:.2f} / {n.Bg_peak_T:.2f} T (alpha_i {n.alpha_i:.2f})",
            f"  Default wt / hy (Bt 1.6, By 1.4)  = {n.wt_mm:.2f} / {n.hy_mm:.2f} mm",
        ]
    issues = check(d)
    lines += ["", "Checks: " + ("none" if not issues else "")]
    lines += [f"  [{i.level}] {i.field}: {i.message}" for i in issues]
    return "\n".join(l for l in lines if l is not None)
