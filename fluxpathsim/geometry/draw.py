"""Cross-section drawing to scale (WP06).

Turns the stator and rotor geometry into a flat list of :class:`Patch`
objects (one polygon each, with a stable key) and draws them with Matplotlib:
one pole, the modelled sector (D4) or the full motor.

Three colourings:

* ``"material"`` (default): steel, slot air, winding, magnets by polarity.
* ``"regions"``: each MEC region type in its own colour (legend; direct labels
  in the one-pole view).
* flux density: pass ``B`` = {key: tesla}. Keys are matched most-specific first:
  ``"stator.tooth_body[3]"``, then ``"stator.tooth_body"``; rotor keys carry pole
  and piece, ``"rotor.bridge[2][1]"``, then ``"rotor.bridge[2]"``, then
  ``"rotor.bridge"``. Iron without a value is drawn neutral. This is the hook
  the nonlinear MEC (WP14) uses to colour each branch by its peak B.

Angles follow the geometry modules: measured from +y towards +x; stator tooth 0
and rotor pole 0 (a north pole) are on +y at rotor angle 0.

Matplotlib is imported lazily so the core engine does not need it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from fluxpathsim.geometry.stator import rotate

# Categorical slots in fixed order (dataviz reference palette, validated light mode).
REGION_COLORS = {
    "tooth_tip": "#2a78d6", "tooth_body": "#eb6834", "yoke": "#1baf7a", "pole_cap": "#eda100",
    "bridge": "#e87ba4", "q_rib": "#008300", "rotor_yoke": "#6250d6", "center_post": "#e34948",
    # double V (WP34): the inner layer's bridges and post share the outer layer's hues; the channel gets its own
    "channel": "#00a6b4", "bridge_inner": "#e87ba4", "center_post_inner": "#e34948",
}
REGION_LABELS = {
    "tooth_tip": "tooth tip", "tooth_body": "tooth body", "yoke": "stator yoke", "pole_cap": "pole cap",
    "bridge": "bridge", "q_rib": "q-axis rib", "rotor_yoke": "rotor yoke", "center_post": "center post",
    "channel": "channel between layers", "bridge_inner": "bridge", "center_post_inner": "center post",
}
MATERIAL_COLORS = {"stator_iron": "#b9bec6", "rotor_iron": "#cdd1d6", "air": "#fcfcfb", "copper": "#f2b48c",
                   "magnet_N": "#e34948", "magnet_S": "#2a78d6", "magnet": "#52514e", "shaft": "#e6e4df", "edge": "#52514e",
                   "no_value": "#e6e4df"}
B_CMAP = "Oranges"           # sequential: one hue, light -> dark
B_RANGE_T = (0.0, 2.2)


@dataclass(frozen=True)
class Patch:
    part: str                # "stator" | "rotor"
    region: str              # tooth_tip, tooth_body, yoke, slot, winding, pole_cap, bridge, ..., magnet, pocket
    index: tuple             # stator: (slot or tooth,), rotor: (pole, piece)
    kind: str                # "iron" | "air" | "copper" | "magnet"
    polygon: np.ndarray
    polarity: int = 0        # magnets: +1 north pole, -1 south pole
    direction: tuple = ()    # magnets: unit magnetization vector (global frame)

    @property
    def key(self) -> str:
        return f"{self.part}.{self.region}" + "".join(f"[{i}]" for i in self.index)

    def lookup_keys(self) -> list[str]:
        """Keys from most to least specific (for B lookup)."""
        base = f"{self.part}.{self.region}"
        return [base + "".join(f"[{i}]" for i in self.index[:n]) for n in range(len(self.index), -1, -1)]


def motor_patches(stator, rotor, rotor_angle_deg: float = 0.0, bars=None) -> list[Patch]:
    """All drawable polygons of the motor. ``stator`` / ``rotor`` are the WP04 / WP05 geometry objects
    (either may be None). ``bars`` (a bar winding's BarStack, D108): each bar is its own winding patch, keyed
    ``stator.winding[slot][layer]`` (layer 0 nearest the opening), instead of one winding region per slot."""
    out: list[Patch] = []
    if stator is not None:
        for k in range(stator.inputs.Q):
            out += [Patch("stator", "tooth_tip", (k,), "iron", stator.tooth_tip_polygon(k)),
                    Patch("stator", "tooth_body", (k,), "iron", stator.tooth_body_polygon(k)),
                    Patch("stator", "yoke", (k,), "iron", stator.yoke_polygon(k)),
                    Patch("stator", "slot", (k,), "air", stator.slot_polygon(k))]
            if bars is not None:
                out += [Patch("stator", "winding", (k, i), "copper", poly)
                        for i, poly in enumerate(stator.bar_polygons(k, bars))]
            else:
                out.append(Patch("stator", "winding", (k,), "copper", stator.winding_polygon(k)))
    if rotor is not None:
        th = math.radians(rotor_angle_deg)
        R = lambda p: rotate(p, th)
        for k in range(rotor.inputs.poles):
            for name, polys in rotor.region_polygons(k).items():
                out += [Patch("rotor", name, (k, i), "iron", R(p)) for i, p in enumerate(polys)]
            out += [Patch("rotor", "pocket", (k, i), "air", R(p)) for i, p in enumerate(rotor.pocket_polygons(k))]
            out += [Patch("rotor", "sleeve", (k,), "air", R(p)) for p in rotor.sleeve_polygons(k)]     # SPM (WP36)
            mags, dirs = rotor.magnet_polygons(k), rotor.magnetization(k)
            for i, (p, v) in enumerate(zip(mags, dirs)):
                v = tuple(R(np.array([v]))[0])
                out.append(Patch("rotor", "magnet", (k, i), "magnet", R(p), 1 if k % 2 == 0 else -1, v))
    return out


def _window(view: str, stator, rotor, sector) -> tuple[float, float] | None:
    """Angular window (phi0, phi1) in rad for the view, or None for the full motor."""
    if view == "full":
        return None
    poles = rotor.inputs.poles if rotor is not None else None
    if poles is None:
        raise ValueError("The one-pole and sector views need a valid rotor.")
    pitch = 2 * math.pi / poles
    n = 1 if view == "pole" else (sector.poles if sector is not None else 1)
    if view not in ("pole", "sector"):
        raise ValueError(f"Unknown view '{view}' (use 'pole', 'sector' or 'full').")
    return (-pitch / 2, -pitch / 2 + n * pitch)


def _face(p: Patch, color_by: str, B: dict | None, cmap, norm) -> str:
    C = MATERIAL_COLORS
    if p.kind == "air":
        return C["air"]
    if p.kind == "magnet":
        if color_by == "regions" and B is None:     # region colours own the hues; arrows give polarity
            return C["magnet"]
        return C["magnet_N"] if p.polarity > 0 else C["magnet_S"]
    if p.kind == "copper":
        return C["copper"] if color_by == "material" and B is None else C["air"]
    if B is not None:
        for k in p.lookup_keys():
            if k in B and B[k] is not None and np.isfinite(B[k]):
                return cmap(norm(abs(B[k])))
        return C["no_value"]
    if color_by == "regions":
        return REGION_COLORS.get(p.region, C["no_value"])
    return C["stator_iron"] if p.part == "stator" else C["rotor_iron"]


def draw_cross_section(design, view: str = "pole", ax=None, color_by: str = "material", B: dict | None = None,
                       B_range=B_RANGE_T, rotor_angle_deg: float = 0.0, legend: bool = True, labels: bool = True,
                       arrows: bool = True, title: str | None = None, window: tuple | None = None):
    """Draw a :class:`~fluxpathsim.model.MotorDesign` to scale. Returns the Matplotlib axes.

    view: "pole" | "sector" (modelled sector, D4) | "full". color_by: "material" | "regions".
    B: optional {key: tesla} to colour iron by flux density (see module docstring).
    window: optional (phi0, phi1) in rad (stator frame) overriding the view's angular window.
    """
    import matplotlib.pyplot as plt
    from matplotlib import colors as mcolors
    from matplotlib.collections import PolyCollection
    from matplotlib.patches import Patch as LegendPatch
    from matplotlib.patches import Wedge

    from fluxpathsim.model import derived

    if color_by not in ("material", "regions"):
        raise ValueError("color_by must be 'material' or 'regions'.")
    der = derived(design)
    st, ro = der.stator, der.rotor
    if st is None and ro is None:
        raise ValueError("Nothing to draw: both stator and rotor geometry are invalid (see check()).")
    patches = motor_patches(st, ro, rotor_angle_deg, bars=getattr(der.winding, "bars", None))
    win = _window(view, st, ro, der.sector) if window is None else tuple(window)

    if ax is None:
        _, ax = plt.subplots(figsize=(7, 7) if view == "full" else (8, 6))
    cmap = plt.get_cmap(B_CMAP)
    norm = mcolors.Normalize(*B_range)
    R_out = st.inputs.Ro if st is not None else ro.inputs.Rr
    R_in = ro.inputs.Rsh if ro is not None else st.inputs.Ri

    # Draw order: iron, then slot / pocket air, then winding and magnets on top.
    order = {"iron": 0, "air": 1, "copper": 2, "magnet": 3}
    patches.sort(key=lambda p: order[p.kind])
    faces = [_face(p, color_by, B, cmap, norm) for p in patches]
    lw = 0.25 if view == "full" else 0.5
    coll = PolyCollection([p.polygon for p in patches], facecolors=faces, edgecolors=MATERIAL_COLORS["edge"],
                          linewidths=lw)
    ax.add_collection(coll)
    shaft = plt.Circle((0, 0), R_in, fc=MATERIAL_COLORS["shaft"], ec=MATERIAL_COLORS["edge"], lw=lw)
    ax.add_patch(shaft)

    if win is not None:
        t1, t2 = 90 - math.degrees(win[1]), 90 - math.degrees(win[0])     # Matplotlib angles: from +x, CCW
        clip = Wedge((0, 0), R_out * 1.0005, t1, t2, transform=ax.transData)
        coll.set_clip_path(clip)
        shaft.set_clip_path(clip)
        for ph in win:                                                   # window edges
            ax.plot([R_in * math.sin(ph), R_out * math.sin(ph)], [R_in * math.cos(ph), R_out * math.cos(ph)],
                    color=MATERIAL_COLORS["edge"], lw=0.6, ls="-.")
        phis = np.linspace(win[0], win[1], 200)
        xs = np.concatenate([R_out * np.sin(phis), R_in * np.sin(phis)])
        ys = np.concatenate([R_out * np.cos(phis), R_in * np.cos(phis)])
        pad = 0.03 * R_out
        ax.set_xlim(xs.min() - pad, xs.max() + pad)
        ax.set_ylim(ys.min() - pad, ys.max() + pad)
    else:
        ax.set_xlim(-1.03 * R_out, 1.03 * R_out)
        ax.set_ylim(-1.03 * R_out, 1.03 * R_out)

    if arrows and view != "full" and ro is not None:
        lm = ro.inputs.lm
        for p in patches:
            if p.kind == "magnet" and _in_window(p.polygon.mean(axis=0), win):
                c, v = p.polygon.mean(axis=0), np.array(p.direction)
                ax.annotate("", c + 0.35 * lm * v, c - 0.35 * lm * v,
                            arrowprops=dict(arrowstyle="->", color="white", lw=1.2))

    if labels and color_by == "regions" and view == "pole" and B is None:
        # Direct labels only where they fit: regions at least ~6 % of the window's height in both
        # directions; thin regions (tips, bridges, posts) rely on the legend.
        span = min(np.ptp(ax.get_xlim()), np.ptp(ax.get_ylim()))
        done, placed = set(), []
        for p in patches:
            if p.kind != "iron" or p.region in done:
                continue
            c = p.polygon.mean(axis=0)
            if not _in_window(c, win, shrink=0.15) or min(np.ptp(p.polygon, axis=0)) < 0.06 * span:
                continue
            if any(np.hypot(*(c - q)) < 0.1 * span for q in placed):     # keep labels apart
                continue
            done.add(p.region)
            placed.append(c)
            ax.text(*c, REGION_LABELS.get(p.region, p.region), fontsize=7, ha="center", va="center",
                    color="#0b0b0b", bbox=dict(fc="white", ec="none", alpha=0.75, pad=0.6))

    if legend:
        if B is not None:
            sm = plt.cm.ScalarMappable(norm=norm, cmap=cmap)
            ax.figure.colorbar(sm, ax=ax, fraction=0.04, pad=0.02, label="B (T)")
            handles = [LegendPatch(fc=MATERIAL_COLORS["no_value"], ec=MATERIAL_COLORS["edge"], label="no value")]
        elif color_by == "regions":
            present = [r for r in REGION_COLORS if any(p.region == r for p in patches)]
            seen: set = set()
            present = [r for r in present if not (REGION_LABELS[r] in seen or seen.add(REGION_LABELS[r]))]
            handles = [LegendPatch(fc=REGION_COLORS[r], ec=MATERIAL_COLORS["edge"], label=REGION_LABELS[r])
                       for r in present]
        else:
            handles = [LegendPatch(fc=MATERIAL_COLORS[k], ec=MATERIAL_COLORS["edge"], label=lbl) for k, lbl in
                       (("stator_iron", "stator steel"), ("rotor_iron", "rotor steel"), ("copper", "winding"),
                        ("air", "air"))]
        if ro is not None and ro.magnets and color_by == "regions" and B is None:
            handles.append(LegendPatch(fc=MATERIAL_COLORS["magnet"], ec=MATERIAL_COLORS["edge"],
                                       label="magnet (arrow = magnetization)"))
        elif ro is not None and ro.magnets:
            handles += [LegendPatch(fc=MATERIAL_COLORS["magnet_N"], ec=MATERIAL_COLORS["edge"], label="magnet (N)"),
                        LegendPatch(fc=MATERIAL_COLORS["magnet_S"], ec=MATERIAL_COLORS["edge"], label="magnet (S)")]
        if B is not None:       # colour bar sits on the right: legend goes under the plot
            ax.legend(handles=handles, loc="upper center", bbox_to_anchor=(0.5, -0.13), ncol=len(handles),
                      fontsize=8, frameon=False)
        else:
            ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(1.01, 1.0), fontsize=8, frameon=False)

    ax.set_aspect("equal")
    ax.set_xlabel("x (mm)")
    ax.set_ylabel("y (mm)")
    ax.set_title(title if title is not None else design.name, fontsize=10)
    return ax


def _in_window(pt, win, shrink: float = 0.0) -> bool:
    if win is None:
        return True
    ph = math.atan2(pt[0], pt[1])
    w = (win[1] - win[0]) * shrink
    return win[0] + w <= ph <= win[1] - w
