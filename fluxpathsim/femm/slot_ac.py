"""FEMM time-harmonic single-slot model of a bar (hairpin) winding (WP32 T3 check, D112).

One stator slot of the design with its bars, unrolled (the bore arc drawn straight): the real slot outline (opening,
30 degree wedge, parallel body), linear iron around it (teeth to half a slot pitch each side, a yoke below the slot
bottom), the air gap and a rotor iron plate. The outer edge is A = 0. Each bar is its own series circuit carrying
the current of its phase in the slot pattern held by the most slots (1 A peak, phase from the layout), so FEMM's
resistive loss per bar at frequency f divided by the loss at a low reference frequency gives the per-bar AC factor
R_ac / R_dc that WP32's Dowell model predicts (:meth:`fluxpathsim.winding.BarACModel.layer_factors`).

The model is a description only (polygons, labels, circuits); ``benchmarks/femm/slot_ac.py`` draws it through pyfemm,
solves the frequency list and writes the comparison. Units mm; y = 0 is the bore, y grows into the stator.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

MU_IRON = 5000.0               # linear, non-conducting (laminated) iron: the 1-D slot-field assumption of Dowell
F_REF_HZ = 1.0                 # "DC" reference frequency (skin depth >> bar size)


@dataclass(frozen=True)
class Label:
    x: float
    y: float
    material: str
    circuit: str = ""
    meshsize: float = 0.0       # 0 = automatic


@dataclass(frozen=True)
class SlotACModel:
    name: str
    depth_mm: float                       # FEMM problem depth (stack length)
    slot_outline: tuple                   # closed polygon of the slot air (incl. opening), (x, y) pairs
    box: tuple                            # (x_min, x_max, y_min, y_max) of the outer A = 0 boundary
    bore_y: float                         # 0
    rotor_y: float                        # -g
    bars: tuple                           # per bar position (0 = nearest the opening): (x0, y0, x1, y1)
    currents: tuple                       # complex current per bar position (A peak)
    labels: tuple
    conductivity_MS_m: float
    slot_width_mm: float
    bar_width_mm: float
    bar_height_mm: float
    rho_ohm_m: float
    f_max_Hz: float                       # electrical frequency at the design's maximum speed
    pattern_share: float                  # share of the slots having this phase pattern
    materials: dict = field(default_factory=dict)

    @property
    def n_bars(self) -> int:
        return len(self.bars)

    def circuit(self, i: int) -> str:
        return f"Bar{i + 1}"

    def ac_model(self):
        """WP32's Dowell model for this slot's pattern alone (bottom-first currents)."""
        from fluxpathsim.winding import BarACModel
        I = np.array(self.currents, complex)[::-1][None, :]
        return BarACModel(self.bar_height_mm, self.bar_width_mm, self.slot_width_mm, self.rho_ohm_m, I,
                          np.array([1.0]))

    def analytic(self, f_Hz) -> np.ndarray:
        """Analytic per-bar factors in **position order** (0 = nearest the opening), shape f.shape + (n_bars,)."""
        return self.ac_model().layer_factors(np.asarray(f_Hz, float))[..., ::-1]

    def frequencies(self, n: int = 9, f_top: float | None = None) -> list[float]:
        """Default sweep: the reference, then n points up to max(2 kHz, 1.2 f_max) (plan: 0-2 kHz)."""
        top = f_top if f_top is not None else max(2000.0, 1.2 * self.f_max_Hz)
        return [F_REF_HZ] + [float(x) for x in np.linspace(top / n, top, n)]


def slot_ac_model(design) -> SlotACModel:
    """The single-slot model of a bar design (ValueError for round wire or an invalid design)."""
    from fluxpathsim.model import derived

    der = derived(design)
    w = der.winding
    if der.stator is None or w is None or w.bars is None or w.ac is None:
        raise ValueError("The single-slot AC model needs a valid bar (hairpin) design.")
    s = design.stator
    sp = der.stator.slot
    Ri = s.Dsi_mm / 2
    h = sp.opening_width / 2
    (xw, yw), (xb, yb) = sp.wedge_corner, sp.bottom_corner
    yt = sp.y_tip
    sh = lambda y: y - Ri
    right = [(h, 0.0), (h, sh(yt)), (xw, sh(yw)), (xb, sh(yb))]
    outline = tuple(right + [(-x, y) for x, y in reversed(right)])
    tau = 2 * math.pi * (Ri + (yt + yb) / 2 - Ri) / s.Q            # slot pitch at mid slot
    X = max(tau / 2, xb + 1.0)
    bs = 2 * xb
    y_top = sh(yb) + max(2 * bs, 5.0)                              # yoke below the slot bottom
    g = s.g_mm
    T = max(2 * bs, 5.0)
    b = w.bars
    acm = w.ac
    k = int(np.argmax(acm.weights))
    I_bottom_first = acm.currents[k]
    I_pos = tuple(complex(c) for c in I_bottom_first[::-1])        # position order (0 = nearest the opening)
    bars = []
    for i in range(b.n_bars):
        yc = sh(yb) - b.centre_depth_mm(i)
        bars.append((-b.width_mm / 2, yc - b.height_mm / 2, b.width_mm / 2, yc + b.height_mm / 2))
    rho = acm.rho_ohm_m
    fmax = design.winding.poles / 2 * design.operating.speed_max_rpm / 60
    top = max(2000.0, 1.2 * fmax)
    delta_min = math.sqrt(rho / (math.pi * top * 4e-7 * math.pi)) * 1e3
    mesh_bar = min(b.width_mm, b.height_mm, delta_min) / 6
    labels = [Label(0.0, (sh(yb) + y_top) / 2, "Iron"),
              Label(0.0, (sh(yt)) / 2 if sh(yt) > 0 else 0.25 * sh(yw), "Air", meshsize=mesh_bar * 2),
              Label(0.0, -g / 2, "Air"),
              Label(0.0, -g - T / 2, "Iron")]
    labels += [Label(0.0, (y0 + y1) / 2, "Copper", f"Bar{i + 1}", mesh_bar) for i, (_, y0, _, y1) in enumerate(bars)]
    return SlotACModel(
        name=design.name, depth_mm=s.L_mm, slot_outline=outline, box=(-X, X, -g - T, y_top), bore_y=0.0,
        rotor_y=-g, bars=tuple(bars), currents=I_pos, labels=tuple(labels), conductivity_MS_m=1e-6 / rho,
        slot_width_mm=acm.slot_width_mm, bar_width_mm=b.width_mm, bar_height_mm=b.height_mm, rho_ohm_m=rho,
        f_max_Hz=fmax, pattern_share=float(acm.weights[k] / acm.weights.sum()),
        materials={"Air": 1.0, "Iron": MU_IRON, "Copper": 1.0})
