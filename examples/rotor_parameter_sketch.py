"""S4 review artifact (WP05): dimensioned rotor parameter-definition sketch.

Draws one pole of each reference rotor (Ref-I bar, Ref-V single V) from the
real geometry code, with the input parameters and the MEC regions marked.

    python examples/rotor_parameter_sketch.py  [output.png]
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
COL = {"pole_cap": "#9ecae1", "bridge": "#fb6a4a", "q_rib": "#a1d99b", "rotor_yoke": "#d9d9d9",
       "center_post": "#fdae6b"}
LBL = {"pole_cap": "pole cap", "bridge": "bridge (x2)", "q_rib": "q-axis rib", "rotor_yoke": "rotor yoke",
       "center_post": "center post"}


def dim(ax, p, q, text, off=(0, 0), color="k", fs=8):
    p, q = np.asarray(p), np.asarray(q)
    ax.annotate("", p, q, arrowprops=dict(arrowstyle="<->", lw=0.8, color=color, shrinkA=0, shrinkB=0))
    m = (p + q) / 2 + off
    ax.text(*m, text, fontsize=fs, ha="center", va="center", color=color,
            bbox=dict(fc="white", ec="none", alpha=0.8, pad=0.5))


def draw(ax, d: MotorDesign, title: str, zoom):
    der = derived(d)
    g = der.rotor
    r, c = g.inputs, g.corners
    for name, polys in g.iron_polygons.items():
        for i, p in enumerate(polys):
            ax.add_patch(Polygon(p, fc=COL[name], ec="0.5", lw=0.4, label=LBL[name] if i == 0 else None))
    for p in g.pockets:
        ax.add_patch(Polygon(p, fc="white", ec="k", lw=0.8))
    for i, m in enumerate(g.magnets):
        ax.add_patch(Polygon(m.polygon, fc="#756bb1", ec="k", lw=0.8, label="magnet" if i == 0 else None))
        ctr = m.polygon.mean(axis=0)
        ax.annotate("", ctr + 0.35 * r.lm * np.array(m.direction), ctr - 0.35 * r.lm * np.array(m.direction),
                    arrowprops=dict(arrowstyle="->", color="w", lw=1.2))
    t = np.linspace(-r.psi, r.psi, 200)
    for R in (r.Rr, r.Rsh):
        ax.plot(R * np.sin(t), R * np.cos(t), "k", lw=1)
    for s in (-1, 1):                                           # q-axes
        ax.plot([0, s * 1.05 * r.Rr * math.sin(r.psi)], [0, 1.05 * r.Rr * math.cos(r.psi)], "k-.", lw=0.6)
    ax.plot([0, 0], [0, 1.05 * r.Rr], "k-.", lw=0.6)
    ax.text(0, 1.06 * r.Rr, "d-axis", ha="center", fontsize=8)
    ax.text(1.06 * r.Rr * math.sin(r.psi), 1.06 * r.Rr * math.cos(r.psi), "q-axis", fontsize=8)

    IT, IB, OT, OB = map(np.array, (c.IT, c.IB, c.OT, c.OB))
    th = r.theta
    u, n = np.array([math.cos(th), math.sin(th)]), np.array([-math.sin(th), math.cos(th)])
    # lm across the outer end, wm along the outer face
    dim(ax, OB + u * 1.2, OT + u * 1.2, "lm", off=u * 1.2)
    if r.topology == "V":
        dim(ax, IT + n * 1.2, OT + n * 1.2, "wm (slot)", off=n * 1.0)
    else:
        dim(ax, _m(OT) + n * 1.2, OT + n * 1.2, "wm (slot)", off=n * 1.0)
    # dm: radial from OT to the surface
    e = OT / np.linalg.norm(OT)
    dim(ax, OT, e * r.Rr, "dm", off=np.array([e[1], -e[0]]) * 1.6, color="#08519c")
    # tb: radial at mid-bridge
    pm = (g.phi_OT + g.phi_OB) / 2
    e2 = np.array([math.sin(pm), math.cos(pm)])
    dim(ax, e2 * (r.Rr - r.tb), e2 * r.Rr + e2 * 0.0, "tb", off=np.array([e2[1], -e2[0]]) * 1.5 + e2 * 1.2,
        color="#a50f15")
    if r.topology == "V":
        if r.tc > 0:
            dim(ax, (-r.tc / 2, IT[1] + 0.8), (r.tc / 2, IT[1] + 0.8), "tc", off=np.array([0, 1.0]))
        # alpha between the long axes
        L = 0.75 * r.wm
        ax.plot([-L * u[0], 0, L * u[0]], [IT[1] - 2.5 + L * u[1], IT[1] - 2.5, IT[1] - 2.5 + L * u[1]],
                color="#54278f", lw=0.8, ls="--")
        ax.text(0, IB[1] - 2.0, f"alpha = {r.alpha_deg:g} deg", ha="center", fontsize=8, color="#54278f")
    for name, P in zip(("IT", "IB", "OT", "OB"), (IT, IB, OT, OB)):
        if r.topology == "I" and name in ("IT", "IB"):
            continue
        ax.plot(*P, "k.", ms=3)
        ax.text(*(P + np.array([0.3, -0.9 if name.endswith("B") else 0.3])), name, fontsize=7)
    ax.text(0, r.Rsh * 1.02 + 0.6, f"Dsh = {2 * r.Rsh:g}", ha="center", fontsize=8)
    ax.set_title(title, fontsize=10)
    ax.set_aspect("equal")
    ax.set_xlim(*zoom[0]); ax.set_ylim(*zoom[1])
    ax.legend(loc="lower right", fontsize=7, framealpha=0.9)
    ax.set_xlabel("x (mm)"); ax.set_ylabel("y (mm)")


def _m(p):
    return np.array([-p[0], p[1]])


def main(out: Path):
    ri = MotorDesign.load(ROOT / "benchmarks" / "ref_i_oilpump.ipm.json")
    rv = MotorDesign.load(ROOT / "benchmarks" / "ref_v_prius2004.ipm.json")
    data = rv.model_dump()
    data["rotor"]["magnet_fill"] = 0.6
    rv6 = MotorDesign.model_validate(data)
    fig, axs = plt.subplots(1, 3, figsize=(21, 7.5))
    draw(axs[0], ri, "Bar (I) rotor - Ref-I, one pole (magnet fill 1)", ((-13, 13), (4, 23.5)))
    draw(axs[1], rv, "Single-V rotor - Ref-V (Prius 2004, estimated), magnet fill 1", ((-33, 33), (50, 82)))
    draw(axs[2], rv6, "Same V rotor, magnet fill 0.6: magnet centred, slot and barriers unchanged",
         ((-33, 33), (50, 82)))
    fig.suptitle("S4 rotor parameter definitions (WP05, D27, D30): dm to the magnet slot's outer top corner OT; "
                 "pocket ends rise radially from OT and OB to the bridge circle r = Rr - tb; "
                 "magnet width = magnet fill x wm, centred in the slot", fontsize=10)
    fig.tight_layout()
    fig.savefig(out, dpi=150)
    print("wrote", out)


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "S4_rotor_parameters.png")
