"""Dimensioned sketch of the bar (hairpin) slot inputs (WP31, D108): docs/S5_bar_slot_parameters.png.

One slot of a 48-slot stator, 2 hairpin layers (4 bars per slot), with bs, bso, hto, the 30 degree wedge, hy, the
slot liner, the bar width / height / enamel and the narrowest and widest tooth width.

    python examples/bar_slot_sketch.py [out.png]
"""

import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
from matplotlib.patches import Rectangle  # noqa: E402

from fluxpathsim import api  # noqa: E402
from fluxpathsim.geometry.stator import arc, rotate  # noqa: E402
from fluxpathsim.model import derived  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
INK, INK2, STEEL, CU, AIR, LINER, ACC = "#0b0b0b", "#52514e", "#c9ccd3", "#e9a46f", "#ffffff", "#7a8fb8", "#d0342c"


def dim(ax, p0, p1, text, off=(0, 0), side="right", fs=8.5):
    """Dimension line between p0 and p1 with arrows and a label offset by ``off``."""
    ax.annotate("", p1, p0, arrowprops=dict(arrowstyle="<->", lw=0.8, color=ACC, shrinkA=0, shrinkB=0))
    m = ((p0[0] + p1[0]) / 2 + off[0], (p0[1] + p1[1]) / 2 + off[1])
    ax.text(*m, text, color=ACC, fontsize=fs, ha="left" if side == "right" else "right", va="center")


def main(out: Path):
    d = api.load(ROOT / "benchmarks" / "ref_v_prius2004.ipm.json")
    d.stator.slot_type, d.stator.wt_mm = "bar", None
    d.winding.hairpin_layers, d.winding.coil_pitch_slots, d.winding.Nph = 2, 5, 32
    der = derived(d)
    g, w = der.stator, der.winding
    b, s, sp = w.bars, g.inputs, g.slot
    tau = s.tau
    fig, ax = plt.subplots(figsize=(9, 10))
    # one slot pitch of stator iron (between tooth centrelines), slot frame: slot centred on +y
    half = tau / 2
    outer = arc(s.Ro, 3 * half, -half, 90)                      # this slot, the tooth on its right and the next slot
    inner = arc(s.Ri, -half, 3 * half, 90)
    ax.fill(*np.vstack([inner, outer]).T, color=STEEL, zorder=0)
    ax.fill(*sp.outline.T, color=AIR, zorder=1, ec=INK2, lw=0.8)
    ax.fill(*rotate(sp.outline, tau).T, color=AIR, zorder=1, ec=INK2, lw=0.8)
    for th in (-half, half, 3 * half):                          # tooth centrelines
        ax.plot(*np.array([[s.Ri * math.sin(th), s.Ri * math.cos(th)], [s.Ro * math.sin(th), s.Ro * math.cos(th)]]).T,
                ls=(0, (4, 3)), color=INK2, lw=0.6)
    x_b, y_b = sp.bottom_corner
    x_w, y_w = sp.wedge_corner
    # liner (inside the slot walls and bottom, and the top separator)
    t = b.liner_mm
    ax.add_patch(Rectangle((-x_b, y_w), 2 * x_b, y_b - y_w, fc=LINER, ec="none", alpha=0.45, zorder=2))
    ax.add_patch(Rectangle((-x_b + t, y_w + t), 2 * (x_b - t), y_b - y_w - 2 * t, fc=AIR, ec="none", zorder=2))
    for i in range(b.n_bars):
        yc = y_b - b.centre_depth_mm(i)
        e = b.enamel_mm
        ax.add_patch(Rectangle((-b.width_mm / 2 - e, yc - b.height_mm / 2 - e), b.width_mm + 2 * e, b.height_mm + 2 * e,
                               fc="#4a3b2a", ec="none", zorder=3))
        ax.add_patch(Rectangle((-b.width_mm / 2, yc - b.height_mm / 2), b.width_mm, b.height_mm, fc=CU, ec="none",
                               zorder=4))
        ax.text(0, yc, f"bar {i + 1}", ha="center", va="center", fontsize=8, color=INK, zorder=5)
    # hairpin layer brackets
    for k in range(d.winding.hairpin_layers):
        y_top = y_b - b.centre_depth_mm(2 * k) + b.pitch_mm / 2
        y_bot = y_b - b.centre_depth_mm(2 * k + 1) - b.pitch_mm / 2
        xl = -x_b - 0.9
        ax.plot([xl + 0.3, xl, xl, xl + 0.3], [y_top, y_top, y_bot, y_bot], color=INK, lw=0.8)
        ax.text(xl - 0.2, (y_top + y_bot) / 2, f"hairpin\nlayer {k + 1}", ha="right", va="center", fontsize=8.5)
    # dimensions
    ymid = (y_w + y_b) / 2 + 3
    dim(ax, (-x_b, y_b + 0.9), (x_b, y_b + 0.9), f" bs = {2 * x_b:.2f}", off=(x_b + 0.3, 0))
    dim(ax, (-sp.opening_width / 2, s.Ri - 0.6), (sp.opening_width / 2, s.Ri - 0.6),
        f" bso = {sp.opening_width:.2f}", off=(sp.opening_width / 2 + 0.3, 0))
    dim(ax, (-x_b - 1.5, s.Ri + 0.0), (-x_b - 1.5, sp.y_tip), f"hto = {s.hto:.2f} ", off=(-0.3, -0.2), side="left")
    ax.text(x_w + 0.2, (sp.y_tip + y_w) / 2, "30° wedge", fontsize=8, color=INK2, va="center")
    dim(ax, (0, y_b), (0, s.Ro), f" hy = {s.hy:.2f} (at slot centre)", off=(0.3, 0))
    yb1 = y_b - b.centre_depth_mm(b.n_bars - 1)
    dim(ax, (-b.width_mm / 2, yb1 - b.height_mm / 2 - 1.4), (b.width_mm / 2, yb1 - b.height_mm / 2 - 1.4),
        "", off=(0, 0))
    ax.text(b.width_mm / 2 + 0.3, yb1 - b.height_mm / 2 - 1.4,
            f" wb = {b.width_mm:.2f} (bar width)", color=ACC, fontsize=8.5, va="center")
    yb0 = y_b - b.centre_depth_mm(0)
    dim(ax, (x_b + 0.7, yb0 - b.height_mm / 2), (x_b + 0.7, yb0 + b.height_mm / 2), f" hb = {b.height_mm:.2f}",
        off=(0.25, 0))
    ax.text(-x_b - 0.4, y_b + 0.6, f"liner tl = {t:.2f}, enamel te = {b.enamel_mm:.2f} per side ", fontsize=8,
            color="#3b5a9a", ha="right", va="center")
    # tooth widths: narrowest (top of the tooth body) and at the slot bottom, on the right-hand tooth
    tl = g.tooth_side_local
    for (xx, yy), name in ((tl[2], "narrowest"), (tl[3], "at slot bottom")):
        p = rotate(np.array([(-xx, yy), (xx, yy)]), half)     # tooth frame -> slot frame (right-hand tooth)
        ax.plot(*p.T, color=ACC, lw=1.0)
        ax.text(*(p[1] + [0.6, 0]), f" tooth {name}: {2 * xx:.2f}", color=ACC, fontsize=8.5, va="center",
                bbox=dict(fc="white", ec="none", alpha=0.8, pad=0.5))
    ax.set_aspect("equal")
    ax.set_xlim(-x_b - 12, 3 * half * s.Ro + 2)
    ax.set_ylim(s.Ri - 2.5, s.Ro + 1)
    ax.set_xlabel("x (mm)")
    ax.set_ylabel("y (mm)")
    ax.set_title(f"S5: bar (hairpin) slot inputs - {s.Q} slots, {d.winding.hairpin_layers} hairpin layers = "
                 f"{b.n_bars} bars per slot\nbars fill the slot by default (D108); position 1 = nearest the opening",
                 fontsize=10, loc="left")
    fig.tight_layout()
    out.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out, dpi=130)
    print(f"wrote {out}")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "S5_bar_slot_parameters.png")
