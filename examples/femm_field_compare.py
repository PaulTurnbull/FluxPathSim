"""P5 error-source study: FEMM's field vs the MEC network at one solved point (benchmarks/femm/fields.py).

    python examples/femm_field_compare.py DESIGN ANS_FILE ID_A IQ_A POSITION [N_POSITIONS] [OUT.md]

ANS_FILE is the FEMM solution of the last point a stage solved (``femm_runs/<design>/model.ans``); ID_A, IQ_A
(A peak) and POSITION (index into the MEC's averaging positions) must be that point's (see ``<stage>.csv``).
Writes a markdown report: stator tooth / yoke fluxes (cuts across the exact iron), magnet fluxes, rotor region
flux densities (FEMM mean over each MEC region's polygon, iron B = B / kst) against the MEC branches.
"""

import collections
import math
import sys
from pathlib import Path

import numpy as np
from matplotlib.path import Path as MP

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.femm import fields as FF                        # noqa: E402
from benchmarks.femm.model import build_model                    # noqa: E402
from fluxpathsim import api                                          # noqa: E402
from fluxpathsim.fluxmap import averaging_positions                  # noqa: E402
from fluxpathsim.geometry.draw import motor_patches                  # noqa: E402
from fluxpathsim.mec import machine                                  # noqa: E402
from fluxpathsim.model import derived                                # noqa: E402


def mec_snapshot(d, sp, rp, th, i_d, i_q, k, n):
    return FF.mec_snapshot(d, sp, rp, th, i_d, i_q, k, n)


def main(argv):
    design_path, ans, i_d, i_q, k = argv[0], argv[1], float(argv[2]), float(argv[3]), int(argv[4])
    n = int(argv[5]) if len(argv) > 5 else 5
    out = Path(argv[6]) if len(argv) > 6 else Path(ans).with_name("field_compare.md")
    d = api.load(design_path)
    kst, L = d.materials.kst, d.stator.L_mm
    sp, rp = machine.machine_parts(d, saturable=True)
    th = float(averaging_positions(sp, n)[k])
    snap = mec_snapshot(d, sp, rp, th, i_d, i_q, k, n)
    m = build_model(d)
    sol = FF.read_ans(ans)
    F = FF.Field(sol, th, 0.5 * (m.r_age_in + m.r_age_out))
    der = derived(d)
    patches = motor_patches(der.stator, der.rotor, math.degrees(th))
    # frame check: FEMM magnet elements inside the MEC's magnets at this rotor angle
    lm = np.array([sol.label_material[i] if 0 <= i < len(sol.label_material) else "" for i in sol.label])
    mag_name = next(lb.material for lb in m.labels if lb.region.startswith("magnet"))
    is_mag = lm == mag_name
    inside = np.zeros(is_mag.sum(), bool)
    for p in patches:
        if p.kind == "magnet":
            inside |= MP(p.polygon).contains_points(F.centroid[is_mag])
    rows = FF.compare_branches(snap, F, kst, L)
    Bmag = np.hypot(*F.B.T)
    L_ = [f"# FEMM field vs MEC network: {d.name}", "",
          f"Point: id {i_d:.4g} A, iq {i_q:.4g} A peak; rotor position {k + 1} of {n} "
          f"(theta_r {math.degrees(th):.3f} deg). FEMM file `{Path(ans).name}`. Frame check: "
          f"{inside.mean() * 100:.1f} % of FEMM magnet elements inside the MEC's magnets.",
          f"MEC (2-D, no end winding): lambda_d {snap.lambda_d * 1e3:.1f} mWb, lambda_q {snap.lambda_q * 1e3:.1f} mWb.",
          "", "## Stator: flux through each tooth and yoke section (cut across the iron)", "",
          "Sign of the FEMM column follows the cut direction, which flips on anti-periodic images; compare magnitudes.",
          "", "| Branch | MEC (mWb) | FEMM (mWb) | MEC |B| (T) | FEMM |B| (T) | |MEC| - |FEMM| |", "|---|---|---|---|---|---|"]
    for r in rows:
        if r["key"].startswith("stator"):
            L_.append(f"| {r['branch']} | {r['phi_mec_mWb']:.3f} | {r['phi_femm_mWb']:.3f} | {r['B_mec_T']:.2f} | "
                      f"{r['B_femm_T']:.2f} | {abs(r['phi_mec_mWb']) - abs(r['phi_femm_mWb']):+.3f} |")
    L_ += ["", "## Magnets: flux along the magnetization (FEMM: mean B.n over the magnet x width x L)", "",
           "| Magnet | FEMM (mWb) | FEMM B.n (T) |", "|---|---|---|"]
    for p in patches:
        if p.kind == "magnet" and p.index[0] < 2:
            ins = MP(p.polygon).contains_points(F.centroid)
            a = F.area[ins]
            bn = float(np.average(F.B[ins] @ np.array(p.direction), weights=a))
            L_.append(f"| pole {p.index[0]} magnet {p.index[1]} | {abs(bn) * a.sum() / d.rotor.lm_mm * L * 1e-6 * 1e3:.3f} | "
                      f"{abs(bn):.3f} |")
    mag = [(b.name, b.flux_Wb * 1e3, abs(b.B_T)) for b in snap.branches if b.key.startswith("rotor.magnet")]
    L_ += ["", "MEC magnet branches: " + ", ".join(f"{nm} {abs(f):.3f} mWb ({bb:.3f} T)" for nm, f, bb in mag)]
    L_ += ["", "## Rotor regions: iron |B| (FEMM over each region polygon, all poles; MEC branches of the key)", "",
           "| Region | FEMM mean (T) | FEMM 90th pct (T) | MEC branches mean (T) | MEC max (T) | MEC branches |",
           "|---|---|---|---|---|---|"]
    regs = collections.defaultdict(list)
    for p in patches:
        if p.part == "rotor" and p.kind == "iron":
            ins = MP(p.polygon).contains_points(F.centroid)
            if ins.any():
                Bi = Bmag[ins] / kst
                regs[p.region].append((np.average(Bi, weights=F.area[ins]), np.percentile(Bi, 90)))
    for reg, v in regs.items():
        v = np.array(v)
        mb = [abs(b.B_T) for b in snap.branches if b.key.startswith(f"rotor.{reg}[0]") and math.isfinite(b.B_T)]
        L_.append(f"| {reg} | {v[:, 0].mean():.2f} | {v[:, 1].mean():.2f} | " +
                  (f"{np.mean(mb):.2f} | {np.max(mb):.2f} | {len(mb)} |" if mb else "- | - | 0 |"))
    L_ += ["", "## Rotor branches: flux through a cut at the branch midpoint (approximate in the rotor)", "",
           "Cuts follow the network drawing, which is schematic in the rotor (two yoke branches share one cut);"
           " use the pole-cap tangential rows and the region table above.", "",
           "| Branch | key | MEC (mWb) | FEMM (mWb) | MEC |B| | FEMM |B| |", "|---|---|---|---|---|---|"]
    for r in rows:
        if r["key"].startswith("rotor"):
            L_.append(f"| {r['branch']} | {r['key']} | {r['phi_mec_mWb']:.3f} | {r['phi_femm_mWb']:.3f} | "
                      f"{r['B_mec_T']:.2f} | {r['B_femm_T']:.2f} |")
    out.write_text("\n".join(L_) + "\n", encoding="utf-8")
    print(out.read_text(encoding="utf-8"))
    return out


if __name__ == "__main__":
    main(sys.argv[1:])
