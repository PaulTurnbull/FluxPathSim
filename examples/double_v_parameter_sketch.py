"""S6 review artifact (WP34): dimensioned double-V rotor parameter sketch.

Draws one pole of the made-up Ref-W double-V rotor from the real geometry code, with every input and the MEC
regions marked, beside a variant using the advanced inputs (inner-layer bridge tb2 and fill kmf2, outer magnets
touching). Each layer follows the single-V definitions of S4 (D27); see docs/S4_rotor_parameters.png.

    python examples/double_v_parameter_sketch.py  [output.png]
"""

import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.patches import Polygon

from fluxpathsim.model import MotorDesign, derived

ROOT = Path(__file__).resolve().parents[1]
COL = {"pole_cap": "#9ecae1", "bridge": "#fb6a4a", "bridge_inner": "#fb6a4a", "q_rib": "#a1d99b",
       "rotor_yoke": "#d9d9d9", "center_post": "#fdae6b", "center_post_inner": "#fdae6b", "channel": "#c7e9c0"}
LBL = {"pole_cap": "pole cap (outer)", "bridge": "bridges (x2 per layer)", "q_rib": "q-axis rib",
       "rotor_yoke": "rotor yoke", "center_post": "center posts", "channel": "channel between layers"}
OUTER, INNER = "#08519c", "#a63603"


K = [1.0]          # label offset scale (smaller in the zoom panels)


def dim(ax, p, q, text, off=(0, 0), color="k", fs=8):
    p, q = np.asarray(p, float), np.asarray(q, float)
    ax.annotate("", p, q, arrowprops=dict(arrowstyle="<->", lw=0.8, color=color, shrinkA=0, shrinkB=0),
                annotation_clip=True)
    m = (p + q) / 2 + K[0] * np.asarray(off, float)
    ax.text(*m, text, fontsize=fs / K[0] ** 0.3, ha="center", va="center", color=color, clip_on=True,
            bbox=dict(fc="white", ec="none", alpha=0.85, pad=0.5))


def layer_dims(ax, r, c, color, tag, tb_label, side=1):
    """Dimension one layer (S4 style) on the right (side 1) or left (side -1) half."""
    s = np.array([side, 1.0])
    IT, IB, OT, OB = (np.array(p) * s for p in (c.IT, c.IB, c.OT, c.OB))
    th = r.theta
    u = np.array([math.cos(th), math.sin(th)]) * s
    n = np.array([-math.sin(th) * side, math.cos(th)])
    dim(ax, OB + u * 1.0, OT + u * 1.0, f"lm{tag}", off=u * 1.3, color=color)
    dim(ax, IT + n * 0.9, OT + n * 0.9, f"wm{tag}", off=n * 0.9, color=color)
    e = OT / np.linalg.norm(OT)
    dim(ax, OT, e * r.Rr, f"dm{tag}", off=np.array([e[1], -e[0]]) * 1.8 * side, color=color)
    pm = (math.atan2(c.OT[0], c.OT[1]) + math.atan2(c.OB[0], c.OB[1])) / 2
    e2 = np.array([math.sin(pm) * side, math.cos(pm)])
    dim(ax, e2 * (r.Rr - r.tb), e2 * r.Rr, tb_label, off=e2 * 1.6, color=color)
    for name, P in zip(("IT", "IB", "OT", "OB"), (IT, IB, OT, OB)):
        ax.plot(*P, ".", color=color, ms=3)
        ax.text(*(P + K[0] * np.array([0.3 * side - (0.9 if side < 0 else 0), -0.9 if name.endswith("B") else 0.3])),
                name + tag, fontsize=6.5 / K[0] ** 0.3, color=color, clip_on=True)


def draw(ax, d: MotorDesign, title: str, zoom, legend=True, notes=True):
    K[0] = 1.0 if notes else 0.4
    g = derived(d).rotor
    r, ri = g.inputs.outer(), g.inputs.inner
    for name, polys in g.iron_polygons.items():
        for i, p in enumerate(polys):
            lab = LBL.get(name) if i == 0 else None
            ax.add_patch(Polygon(p, fc=COL[name], ec="0.5", lw=0.4, label=lab))
    for p in g.pockets:
        ax.add_patch(Polygon(p, fc="white", ec="k", lw=0.8))
    for i, m in enumerate(g.magnets):
        ax.add_patch(Polygon(m.polygon, fc="#756bb1", ec="k", lw=0.8, label="magnets" if i == 0 else None))
        ctr = m.polygon.mean(axis=0)
        ax.annotate("", ctr + 0.35 * m.lm * np.array(m.direction), ctr - 0.35 * m.lm * np.array(m.direction),
                    arrowprops=dict(arrowstyle="->", color="w", lw=1.2))
    t = np.linspace(-r.psi, r.psi, 200)
    for R in (r.Rr, r.Rsh):
        ax.plot(R * np.sin(t), R * np.cos(t), "k", lw=1)
    for sgn in (-1, 1):
        ax.plot([0, sgn * 1.05 * r.Rr * math.sin(r.psi)], [0, 1.05 * r.Rr * math.cos(r.psi)], "k-.", lw=0.6)
    ax.plot([0, 0], [0, 1.05 * r.Rr], "k-.", lw=0.6)
    ax.text(0, 0.995 * r.Rr, "d-axis", ha="right", va="top", fontsize=8, clip_on=True)
    ax.text(1.0 * r.Rr * math.sin(r.psi), 1.0 * r.Rr * math.cos(r.psi), "q-axis ", ha="right", fontsize=8,
            clip_on=True)

    c1, c2 = g.corners, g.inner_corners
    tb2 = "tb2" if ri.tb != r.tb else "tb"
    layer_dims(ax, r, c1, OUTER, "1", "tb", side=-1)
    layer_dims(ax, ri, c2, INNER, "2", tb2, side=1)
    for rr, cc, col, tag in ((r, c1, OUTER, "1"), (ri, c2, INNER, "2")):
        if rr.tc > 0:
            dim(ax, (-rr.tc / 2, cc.IT[1] + 0.7), (rr.tc / 2, cc.IT[1] + 0.7), f"tc{tag}", off=(0, 0.9), color=col)
        u = np.array([math.cos(rr.theta), math.sin(rr.theta)])
        L = 0.45 * rr.wm
        y0 = cc.IB[1] - 1.8
        ax.plot([-L * u[0], 0, L * u[0]], [y0 + L * u[1], y0, y0 + L * u[1]], color=col, lw=0.8, ls="--")
        ax.text(0, y0 - 1.3, f"alpha{tag} = {rr.alpha_deg:g} deg", ha="center", fontsize=8, color=col, clip_on=True)
    if not notes:
        ax.set_title(title, fontsize=10); ax.set_aspect("equal")
        ax.set_xlim(*zoom[0]); ax.set_ylim(*zoom[1]); ax.set_xlabel("x (mm)"); ax.set_ylabel("y (mm)")
        return
    # channel thickness: the thinnest point, and the mouth at the surface between the bridge spans
    ax.text(0.62 * (c1.OB[0] + c2.OT[0]) / 2 + 1.0, (c1.OB[1] + c2.OT[1]) / 2 - 2.5,
            f"channel >= 0.3 mm everywhere\n(here thinnest {g.channel_min_mm:.2f} mm)", fontsize=7, color="#006d2c",
            ha="left")
    f2 = "kmf2" if ri.fill != r.fill else "kmf"
    ax.text(0.98, 0.02, f"magnet fill: outer kmf = {r.fill:g}, inner {f2} = {ri.fill:g}\n"
                        f"Dsh = {2 * r.Rsh:g} mm (shaft, below)",
            transform=ax.transAxes, ha="right", va="bottom", fontsize=7.5,
            bbox=dict(fc="white", ec="0.7", pad=2))
    ax.set_title(title, fontsize=10)
    ax.set_aspect("equal")
    ax.set_xlim(*zoom[0]); ax.set_ylim(*zoom[1])
    if legend:
        ax.legend(loc="lower left", fontsize=7, framealpha=0.9)
    ax.set_xlabel("x (mm)"); ax.set_ylabel("y (mm)")


def main(out: Path):
    rw = MotorDesign.load(ROOT / "benchmarks" / "ref_w_doublev.ipm.json")
    data = rw.model_dump()
    data["rotor"].update(tb2_mm=1.6, magnet_fill2=0.7, tc_mm=0.0)
    var = MotorDesign.model_validate(data)
    fig, axs = plt.subplots(2, 2, figsize=(18, 13.5), gridspec_kw=dict(height_ratios=[1.25, 1]))
    zoom = ((-31, 31), (42, 77))
    draw(axs[0, 0], rw, "Double-V rotor - Ref-W (made-up, on the Ref-H stator), one pole\n"
                        "outer layer 1 (blue, labels on the left), inner layer 2 (brown, labels on the right)", zoom)
    draw(axs[0, 1], var, "Same rotor with the advanced inputs\n"
                         "inner bridge tb2 = 1.6 mm, inner fill kmf2 = 0.7; outer post tc1 = 0 (magnets touch)", zoom)
    draw(axs[1, 0], rw, "Zoom: outer layer's end (left half) - lm1, dm1 to OT1, its bridge tb", ((-19, -6), (64, 76)),
         notes=False)
    draw(axs[1, 1], rw, "Zoom: inner layer's end (right half) - lm2, dm2 to OT2, its bridge tb (tb2 if entered)\n"
                        "the channel (green) reaches the surface between the two layers' bridges", ((12, 30), (59, 76)), notes=False)
    fig.suptitle("S6 double-V parameter definitions (WP34; each layer as S4 / D27): dm1, dm2 = depth of each layer's "
                 "outer top corner OT below the rotor surface; each pocket rises radially from OT and OB to its own "
                 "bridge r = Rr - tb;\nthe inner layer reaches the surface outside the outer layer's bridges; tb and "
                 "the fill are shared unless tb2 / kmf2 are entered (Q6, D93); the outer layer alone is the single V "
                 "of lm1, wm1, alpha1, dm1, tc1", fontsize=10)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    fig.savefig(out, dpi=150)
    print("wrote", out)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "S6_double_v_parameters.png")
