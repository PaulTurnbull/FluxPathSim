"""P5 error-source study, step 2: which MEC branch group drives the cross-saturation FEMM found at the Prius q_1
point (id = 0, iq = Imax on the MTPA grid). Each group's permeance is scaled (saturable: area x k; linear:
reluctance / k) or its saturation removed (mu_r 10,000), and the position-averaged lambda_d at q_1, lambda_q at
q_1 and psi_m are compared with FEMM (mtpa_compare.md, end-winding term included on both sides).

    python examples/mec_sensitivity_q1.py [OUT.md]                       (Prius, FEMM values below)
    python examples/mec_sensitivity_q1.py OUT.md DESIGN IQ_A LD_Q1 LQ_Q1 PSI_M   (any design; FEMM values in mWb)
"""

import math
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fluxpathsim import api                                   # noqa: E402
from fluxpathsim.fluxmap import averaging_positions           # noqa: E402
from fluxpathsim.mec import builder, machine                  # noqa: E402

MU0 = 4e-7 * math.pi
IQ = 198.930198                                           # A peak (q_1 of the WP07 mtpa stage)
FEMM = {"lambda_d_q1": 138.5, "lambda_q_q1": 433.6, "psi_m": 182.3}     # mWb, docs: femm_runs mtpa_compare.md
GROUPS = {
    "q-axis rib": r"^r\.rib",
    "rotor yoke": r"^r\.ryoke",
    "pole cap, tangential": r"^r\.cap_t",
    "pole cap, radial": r"^r\.cap_r",
    "bridges": r"^r\.bridge",
    "barrier leakage (air)": r"^r\.barrier",
    "air gap over the pole cap": r"^gap\d+_A",
    "air gap over the q-axis rib": r"^gap\d+_QT",
    "slot leakage": r"^(open|slot)\d",
    "stator tooth tips": r"^tip\d",
    "stator tooth bodies": r"^body\d",
    "stator yoke": r"^yoke\d",
}


def modifier(pattern, k=None, linear=False):
    rx = re.compile(pattern)

    def mod(net):
        for b in net.branches:
            if not rx.search(b.name):
                continue
            if linear and b.bh is not None:
                b.R = b.length_m / (MU0 * 1e4 * b.area_m2)
                b.bh = None
            elif k is not None:
                if b.bh is not None:
                    b.area_m2 *= k
                if b.kind == "reluctance":
                    b.R /= k
                else:
                    b.Phi *= k
        return net
    return mod


def run(sp, rp, positions, mod=None, iq=None):
    iq = IQ if iq is None else iq
    orig = builder.assemble

    def patched(*a, **kw):
        net = orig(*a, **kw)
        return mod(net) if mod else net
    builder.assemble = patched
    try:
        ld = np.mean([builder.flux_linkage(sp, rp, th, 0.0, iq).lambda_d for th in positions])
        lq = np.mean([builder.flux_linkage(sp, rp, th, 0.0, iq).lambda_q for th in positions])
        pm = np.mean([builder.flux_linkage(sp, rp, th, 0.0, 0.0).lambda_d for th in positions])
    finally:
        builder.assemble = orig
    return {"lambda_d_q1": ld * 1e3, "lambda_q_q1": lq * 1e3, "psi_m": pm * 1e3}


def main(out=None, design=None, iq=None, femm=None):
    global FEMM
    FEMM = femm or FEMM
    d = api.load(design or ROOT / "benchmarks" / "ref_v_prius2004.ipm.json")
    sp, rp = machine.machine_parts(d, saturable=True)
    pos = averaging_positions(sp, 5)
    base = run(sp, rp, pos, iq=iq)
    rows = [("baseline", "-", base)]
    rows.append(("rotor yoke + q-axis rib", "no saturation", run(sp, rp, pos, modifier(r"^r\.(ryoke|rib)", linear=True), iq)))
    rows.append(("all rotor iron", "no saturation", run(sp, rp, pos, modifier(r"^r\.(ryoke|rib|cap)", linear=True), iq)))
    for name, pat in GROUPS.items():
        for label, kw in (("x 2", {"k": 2.0}), ("x 0.5", {"k": 0.5}), ("no saturation", {"linear": True})):
            if ("air" in name or "leakage" in name) and label == "no saturation":
                continue
            rows.append((name, label, run(sp, rp, pos, modifier(pat, **kw), iq)))
    L = [f"# MEC sensitivity at the {d.name} q_1 point (id = 0, iq = Imax), position-averaged (5 positions)", "",
         f"FEMM: lambda_d(q_1) {FEMM['lambda_d_q1']} mWb, lambda_q(q_1) {FEMM['lambda_q_q1']} mWb, "
         f"psi_m {FEMM['psi_m']} mWb (end-winding term included on both sides).", "",
         "Permeance of one branch group scaled (saturable branches: area x k, so saturation flux scales too) or its "
         "B-H curve replaced by mu_r = 10,000.", "",
         "| Group | Change | lambda_d q_1 (mWb) | vs FEMM | lambda_q q_1 (mWb) | vs FEMM | psi_m (mWb) | vs FEMM |",
         "|---|---|---|---|---|---|---|---|"]
    for name, label, r in rows:
        cells = []
        for q in ("lambda_d_q1", "lambda_q_q1", "psi_m"):
            cells += [f"{r[q]:.1f}", f"{(r[q] / FEMM[q] - 1) * 100:+.1f} %"]
        L.append(f"| {name} | {label} | " + " | ".join(cells) + " |")
    text = "\n".join(L) + "\n"
    if out:
        Path(out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    a = sys.argv[1:]
    if len(a) >= 6:
        main(a[0], a[1], float(a[2]), {"lambda_d_q1": float(a[3]), "lambda_q_q1": float(a[4]), "psi_m": float(a[5])})
    else:
        main(a[0] if a else None)
