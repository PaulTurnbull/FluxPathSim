"""Side-by-side picture: FEMM |B| over one pole (left) and the MEC's branch |B| on the same scale (right), at one
solved point (P5 error-source study).

    python examples/femm_mec_bmap.py DESIGN ANS_FILE ID_A IQ_A POSITION [N_POSITIONS] [OUT.png]
"""

import math
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt                                   # noqa: E402
import numpy as np                                                # noqa: E402
from matplotlib.collections import LineCollection                 # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "examples"))

from femm_field_compare import mec_snapshot                       # noqa: E402
from benchmarks.femm import fields as FF                          # noqa: E402
from benchmarks.femm.model import build_model                     # noqa: E402
from fluxpathsim import api                                           # noqa: E402
from fluxpathsim.fluxmap import averaging_positions                   # noqa: E402
from fluxpathsim.geometry.draw import motor_patches                   # noqa: E402
from fluxpathsim.mec import machine                                   # noqa: E402
from fluxpathsim.mec.plot import draw_window                          # noqa: E402
from fluxpathsim.model import derived                                 # noqa: E402


def main(argv):
    design, ans, i_d, i_q, k = argv[0], argv[1], float(argv[2]), float(argv[3]), int(argv[4])
    n = int(argv[5]) if len(argv) > 5 else 5
    out = Path(argv[6]) if len(argv) > 6 else Path(ans).with_suffix(".png")
    d = api.load(design)
    kst = d.materials.kst
    sp, rp = machine.machine_parts(d, saturable=True)
    th = float(averaging_positions(sp, n)[k])
    snap = mec_snapshot(d, sp, rp, th, i_d, i_q, k, n)
    m = build_model(d)
    F = FF.Field(FF.read_ans(ans), th, 0.5 * (m.r_age_in + m.r_age_out))
    der = derived(d)
    patches = motor_patches(der.stator, der.rotor, math.degrees(th))
    lo, hi = draw_window(sp, th)
    # one pole centred on the window's first pole: angles in the drawing frame (from +y, clockwise)
    # centre both panels on the pole the MEC draws (its magnet branches)
    c = np.mean([(np.array(b.a) + np.array(b.b)) / 2 for b in snap.branches if b.key.startswith("rotor.magnet")],
                axis=0)
    a0 = math.atan2(c[0], c[1])
    mags = [p for p in patches if p.kind == "magnet"]
    a_mag = [math.atan2(*np.mean(p.polygon, axis=0)) for p in mags]
    d_pole = min(range(len(mags)), key=lambda i: abs((a_mag[i] - a0 + math.pi) % (2 * math.pi) - math.pi))
    pole = mags[d_pole].index[0]
    cp = np.mean([np.mean(p.polygon, axis=0) for p in mags if p.index[0] == pole], axis=0)
    a0 = math.atan2(cp[0], cp[1])                                 # that pole's d-axis
    half = math.pi / (2 * sp.p) * 1.15
    R = der.stator.Ro_mm if hasattr(der.stator, "Ro_mm") else max(np.hypot(*F.xy.T))
    pts = F.centroid
    ang = np.arctan2(pts[:, 0], pts[:, 1])
    dang = (ang - a0 + math.pi) % (2 * math.pi) - math.pi
    keep = (np.abs(dang) < half) & (np.hypot(pts[:, 0], pts[:, 1]) > 0.38 * R)
    vmax = 2.4
    fig, axs = plt.subplots(1, 2, figsize=(14, 7.5), layout="constrained")
    Bi = np.hypot(*F.B.T) / kst
    tri = F.T.triangles[keep]
    for ax, title in zip(axs, ("FEMM |B| (iron: B / kst)", "MEC branch |B| (width ~ |flux|)")):
        ax.set_aspect("equal")
        ax.set_title(title)
        ax.axis("off")
    tp = axs[0].tripcolor(F.xy[:, 0], F.xy[:, 1], tri, facecolors=Bi[keep], cmap="viridis", vmin=0, vmax=vmax,
                          shading="flat")
    segs, col, wid = [], [], []
    fmax = max(abs(b.flux_Wb) for b in snap.branches if math.isfinite(b.flux_Wb)) or 1
    for b in snap.branches:
        if b.kind == "gap" or not math.isfinite(b.B_T):
            continue
        mid = (np.array(b.a) + np.array(b.b)) / 2
        da = (math.atan2(mid[0], mid[1]) - a0 + math.pi) % (2 * math.pi) - math.pi
        if abs(da) > half:
            continue
        segs.append([b.a, b.b])
        col.append(abs(b.B_T))
        wid.append(0.6 + 5 * abs(b.flux_Wb) / fmax)
    lc = LineCollection(segs, array=np.array(col), cmap="viridis", norm=plt.Normalize(0, vmax), linewidths=wid)
    axs[1].add_collection(lc)
    for ax in axs:
        xy = F.xy[np.unique(tri)]
        ax.set_xlim(xy[:, 0].min(), xy[:, 0].max())
        ax.set_ylim(xy[:, 1].min(), xy[:, 1].max())
        # d-axis line
        ax.plot([0, 1.02 * R * math.sin(a0)], [0, 1.02 * R * math.cos(a0)], "w--", lw=0.8)
    # FEMM mesh edges of the materials' outlines, for orientation on the MEC panel
    axs[1].tripcolor(F.xy[:, 0], F.xy[:, 1], tri, facecolors=np.where(Bi[keep] >= 0, 0.0, 0.0), cmap="Greys",
                     vmin=0, vmax=8, shading="flat", alpha=0.25)
    fig.colorbar(tp, ax=axs, shrink=0.7, label="|B| (T)")
    fig.suptitle(f"{d.name}: id {i_d:.4g} A, iq {i_q:.4g} A peak, rotor position {k + 1} of {n} "
                 f"(theta_r {math.degrees(th):.2f} deg); dashed: d-axis")
    fig.savefig(out, dpi=130)
    print(out)


if __name__ == "__main__":
    main(sys.argv[1:])
