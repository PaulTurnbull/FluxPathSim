"""Loss models (WP17, D60).

All losses are for the whole machine, in W, and accept array arguments (broadcast).

* **Copper:** P_cu = 3/2 R(f) (id^2 + iq^2) with id, iq peak values (D12) and Rs at the winding temperature from
  the snapped wire (WP08, D26; or the Rs override). Round wire: R = Rs (strand AC loss excluded and flagged).
  Bar (hairpin) windings (WP32, D112): R(f) = Rs (1 + L / (L + l_end) (k_ac(f) - 1)) at f = p n / 60 per point,
  k_ac from Dowell per bar layer (``WindingResult.Rs_at``), so copper loss rises with speed.
* **Stator iron:** Bertotti with variable coefficients (D14) at the electrical frequency f = p n / 60, peak B per
  region from the flux map (max over the sector's branches and the averaging positions, interpolated in
  (id, iq)): tooth-body B on the tooth mass, yoke B on the yoke mass, times the harmonic build-up factor
  (default 1.5, spec §2.6) for PWM and slotting harmonics.
* **Rotor iron:** the rotor field is steady in the rotor frame apart from harmonics, so the fundamental does
  not apply. Each rotor iron branch's |B| half-range over the averaging positions (stored with the flux map)
  is taken as a sinusoidal ripple amplitude at f_r = max(6 f, Q n / 60) (dq ripple / slot passing, whichever
  is higher); the loss density is averaged over a region's branches weighted by branch volume and applied to
  the region's iron mass from the geometry. Approximate: the MEC's Carter-averaged air gap shows almost no
  rotor ripple at no load (no pole-face loss from slot openings), and its piecewise-linear gap permeances
  overstate ripple under load. To be checked against FEMM in P5. The harmonic factor is not applied.
* **Mechanical (friction and windage):** P = k (n / 1000 rpm)^2 (spec §2.6). Default k from the rotor size,
  k = C Dr (L + 0.6 tau_p) v_1000^2 (v_1000 = rotor surface speed at 1000 rpm), with C = 9.5 W s^2 / m^4
  fitted to the measured Prius rotor loss of about 470 W at 6000 rpm (ORNL/TM-2004/185 Fig. 15; Ref-V
  then reads 13.1 W / krpm^2). A rough rule for oil-cooled or enclosed motors; override with
  ``overrides.mech_loss_W_per_krpm2``.
* **Excluded (flagged):** magnet eddy-current loss; AC copper loss (skin and proximity) for round wire only.
  Paul (CP7): permeance
  harmonics drive eddy currents in mono-block magnets, a loss comparable to the rotor iron loss at high speed
  that also weakens the magnets' effective strength (FUTURE.md).
* **Flag:** iron B above the steel's loss table (log-log extrapolation of the hysteresis coefficient).

Design inputs (D63, Paul at CP7): ``materials.iron_harmonic_factor`` (default 1.5) and
``overrides.mech_loss_W_per_krpm2`` (empty: the size-scaled default); :class:`LossSettings` can override both for
a run.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

import numpy as np
from scipy.interpolate import RegularGridInterpolator

from fluxpathsim import materials

C_FW = 9.5                       # W s^2 / m^4, mechanical-loss constant fitted to the Prius (see module docstring)
EXCLUDED = ("magnet eddy-current loss", "AC copper loss (skin and proximity effect)")
EXCLUDED_BAR = ("magnet eddy-current loss",)     # bar windings model AC copper loss (WP32)
SPM_EDDY = "magnet eddy-current loss (larger for surface magnets: they face the slot harmonics)"   # WP36

# flux-map rotor group -> rotor geometry iron region
ROTOR_REGIONS = {"rotor pole cap": "pole_cap", "rotor bridge": ("bridge", "bridge_inner"), "rotor q-axis rib": "q_rib",
                 "rotor yoke": "rotor_yoke", "rotor center post": ("center_post", "center_post_inner"),
                 "rotor channel (double V)": "channel"}      # tuples: the double V's inner-layer webs (WP35)

__all__ = ["C_FW", "EXCLUDED", "EXCLUDED_BAR", "LossSettings", "Losses", "LossModel", "mech_coefficient"]


@dataclass(frozen=True)
class LossSettings:
    """Run-time overrides of the loss inputs. None takes the design's value (D63): ``materials.iron_harmonic_factor``
    and ``overrides.mech_loss_W_per_krpm2`` (empty there: the size-scaled default)."""
    harmonic_factor: Optional[float] = None       # stator iron build-up factor (spec §2.6)
    k_mech_W_per_krpm2: Optional[float] = None    # friction and windage coefficient
    rotor_iron: bool = True                       # rotor ripple loss (approximate)

    def validate(self) -> None:
        if self.harmonic_factor is not None and not self.harmonic_factor >= 1.0:
            raise ValueError("harmonic_factor must be >= 1.")
        if self.k_mech_W_per_krpm2 is not None and self.k_mech_W_per_krpm2 < 0:
            raise ValueError("k_mech_W_per_krpm2 must be >= 0.")


def mech_coefficient(design) -> float:
    """Default friction-and-windage coefficient k (W per (1000 rpm)^2) from the rotor size."""
    from fluxpathsim.model import derived

    der = derived(design)
    Dr = der.Dr_mm * 1e-3
    L = design.stator.L_mm * 1e-3
    tau_p = math.pi * Dr / design.winding.poles
    v1000 = math.pi * Dr * 1000.0 / 60.0
    return C_FW * Dr * (L + 0.6 * tau_p) * v1000 ** 2


@dataclass
class Losses:
    """Losses at one or more operating points (W; arrays broadcast like the inputs)."""
    copper: np.ndarray
    stator_teeth: np.ndarray
    stator_yoke: np.ndarray
    rotor_iron: np.ndarray
    mechanical: np.ndarray
    f_Hz: np.ndarray
    B_teeth_T: np.ndarray
    B_yoke_T: np.ndarray
    notes: tuple = ()
    excluded: tuple = EXCLUDED

    @property
    def stator_iron(self):
        return self.stator_teeth + self.stator_yoke

    @property
    def iron(self):
        return self.stator_teeth + self.stator_yoke + self.rotor_iron

    @property
    def total(self):
        return self.copper + self.iron + self.mechanical

    def as_dict(self) -> dict:
        f = lambda x: float(x) if np.ndim(x) == 0 else np.asarray(x)
        return {"copper_W": f(self.copper), "stator_teeth_W": f(self.stator_teeth), "stator_yoke_W": f(self.stator_yoke),
                "rotor_iron_W": f(self.rotor_iron), "mechanical_W": f(self.mechanical), "total_W": f(self.total)}


class LossModel:
    """Losses of one design on its flux map."""

    def __init__(self, design, fm, settings: LossSettings | None = None):
        from fluxpathsim.model import derived

        self.settings = settings or LossSettings()
        self.settings.validate()
        der = derived(design)
        if der.stator is None or der.rotor is None or der.winding is None:
            raise ValueError("Losses need a valid stator, rotor and winding (see model.check()).")
        self.design, self.fm = design, fm
        self.p = design.winding.poles // 2
        self.Q = design.stator.Q
        self.Rs = der.winding.Rs_ohm
        self._winding = der.winding
        self.ac_copper = der.winding.ac is not None          # bar winding: AC copper loss modelled (WP32)
        self.excluded = EXCLUDED_BAR if self.ac_copper else EXCLUDED
        if getattr(design.rotor, "topology", "") == "SPM":           # WP36: magnets face the gap harmonics
            self.excluded = tuple(SPM_EDDY if x == "magnet eddy-current loss" else x for x in self.excluded)
        self.steel = materials.library().steel(design.materials.steel)
        kst, rho = design.materials.kst, self.steel.density_kg_m3
        m = der.stator.iron_mass_kg(rho, kst)
        self.mass_teeth, self.mass_yoke = m["teeth"], m["yoke"]
        L = design.stator.L_mm
        areas = der.rotor.iron_areas
        _area = lambda r: sum(areas.get(x, 0.0) for x in (r if isinstance(r, tuple) else (r,)))
        self.rotor_mass = {g: der.rotor.inputs.poles * _area(r) * L * kst * rho * 1e-9
                           for g, r in ROTOR_REGIONS.items()}
        st = self.settings
        self.harmonic_factor = (st.harmonic_factor if st.harmonic_factor is not None
                                else design.materials.iron_harmonic_factor)
        k_design = design.overrides.mech_loss_W_per_krpm2
        self.k_mech = (st.k_mech_W_per_krpm2 if st.k_mech_W_per_krpm2 is not None
                       else k_design if k_design is not None else mech_coefficient(design))
        self.k_mech_source = ("setting" if st.k_mech_W_per_krpm2 is not None
                              else "override" if k_design is not None else "default")
        self.B_table_max = float(max(self.steel.loss_table["B_T"]))
        grid = (fm.id_A, fm.iq_A)
        self._B_teeth = RegularGridInterpolator(grid, fm.peak_B["stator tooth body"], bounds_error=False, fill_value=None)
        self._B_yoke = RegularGridInterpolator(grid, fm.peak_B["stator yoke"], bounds_error=False, fill_value=None)
        n_q = len(fm.iq_A) // 2 + 1
        half = (fm.id_A, fm.iq_A[-n_q:])
        self._ripple = {}
        for g, arr in fm.ripple_B.items():
            w = fm.ripple_w[g]
            if g in self.rotor_mass and self.rotor_mass[g] > 0 and w.sum() > 0:
                self._ripple[g] = (RegularGridInterpolator(half, arr, bounds_error=False, fill_value=None), w / w.sum())

    # -- components ---------------------------------------------------------------------
    def f_electrical(self, rpm):
        return self.p * np.asarray(rpm, float) / 60.0

    def resistance(self, rpm=0.0):
        """Phase resistance at the speed (rpm): Rs for round wire, with the bars' AC factor for hairpins."""
        if not self.ac_copper:
            return self.Rs
        return self._winding.Rs_at(self.f_electrical(rpm))

    def copper(self, i_d, i_q, rpm=0.0):
        i_d, i_q = np.asarray(i_d, float), np.asarray(i_q, float)
        return 1.5 * self.resistance(rpm) * (i_d ** 2 + i_q ** 2)

    def mechanical(self, rpm):
        return self.k_mech * (np.asarray(rpm, float) / 1000.0) ** 2

    def _pts(self, i_d, i_q):
        i_d, i_q = np.broadcast_arrays(np.asarray(i_d, float), np.asarray(i_q, float))
        return i_d, i_q, np.stack([i_d.ravel(), i_q.ravel()], axis=-1)

    def stator_B(self, i_d, i_q):
        """(tooth-body peak B, yoke peak B) in T at the operating points."""
        i_d, i_q, pts = self._pts(i_d, i_q)
        return self._B_teeth(pts).reshape(i_d.shape), self._B_yoke(pts).reshape(i_d.shape)

    def iron(self, i_d, i_q, rpm) -> dict:
        i_d, i_q, pts = self._pts(i_d, i_q)
        shape = np.broadcast_shapes(i_d.shape, np.shape(rpm))
        f = np.broadcast_to(self.f_electrical(rpm), shape)
        Bt, By = self.stator_B(i_d, i_q)
        Bt, By = np.broadcast_to(Bt, shape), np.broadcast_to(By, shape)
        kh = self.harmonic_factor
        teeth = kh * self.mass_teeth * self.steel.loss_density(f, Bt)
        yoke = kh * self.mass_yoke * self.steel.loss_density(f, By)
        rotor = np.zeros(shape)
        if self.settings.rotor_iron and self._ripple:
            fr = np.maximum(6.0 * f, self.Q * np.broadcast_to(np.asarray(rpm, float), shape) / 60.0)
            pts_h = np.stack([i_d.ravel(), np.abs(i_q).ravel()], axis=-1)
            for g, (interp, w) in self._ripple.items():
                dB = np.maximum(interp(pts_h).reshape(i_d.shape + (len(w),)), 0.0)
                dB = np.broadcast_to(dB, shape + (len(w),))
                pd = self.steel.loss_density(fr[..., None], dB)
                rotor = rotor + self.rotor_mass[g] * np.sum(pd * w, axis=-1)
        return {"stator_teeth": teeth, "stator_yoke": yoke, "rotor_iron": rotor, "f_Hz": f, "B_teeth": Bt, "B_yoke": By}

    def evaluate(self, i_d, i_q, rpm) -> Losses:
        """All losses at operating points (id, iq peak A; rpm)."""
        fe = self.iron(i_d, i_q, rpm)
        shape = fe["f_Hz"].shape
        notes = []
        Bmax = max(float(np.max(fe["B_teeth"])), float(np.max(fe["B_yoke"])))
        if Bmax > self.B_table_max:
            notes.append(f"Stator iron B up to {Bmax:.2f} T, above the {self.steel.name} loss table "
                         f"({self.B_table_max:.2f} T): iron loss extrapolated.")
        return Losses(np.broadcast_to(self.copper(i_d, i_q, rpm), shape).copy(), fe["stator_teeth"], fe["stator_yoke"],
                      fe["rotor_iron"], np.broadcast_to(self.mechanical(rpm), shape).copy(), fe["f_Hz"],
                      fe["B_teeth"], fe["B_yoke"], tuple(notes), self.excluded)
