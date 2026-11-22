"""P5 (CP11 lead): candidate fixes for the MEC's high apparent Ld / Lq, scored against FEMM.

Fix 1 (physical): no air-gap permeance over the rotor surface above the end barriers (the bridge spans). The iron
there is the bridge, saturated by the magnet, over the barrier air; the v1 network ties that surface half to the cap
edge and half to the q-axis rib, as if it were well-backed iron.

Correction factors (documented, user-adjustable; applied on top of fix 1), each scanned and scored:

* ``k_gap``   all air-gap window permeances (an effective-gap / fringing factor);
* ``k_rib``   the air-gap permeance over the q-axis rib only;
* ``k_slot``  slot and slot-opening leakage permeances;
* ``k_arm``   armature-reaction factor on the flux map: lambda_d' = lambda_d(0, iq) + k_arm (lambda_d - lambda_d(0, iq)),
              lambda_q' = lambda_q(0, iq) + k_arm (lambda_q - lambda_q(0, iq)) ... applied as
              lambda_q' = k_arm lambda_q (no magnet flux on the q axis); psi_m unchanged.

Score: RMS of the 13 spec §7.2 checks (psi_m; Ld, Lq, T at 25-100 % Imax) together with the mean envelope |lambda|
error (the voltage the inverter has to supply, which sets envelope torque and power). Calibration check as in the
harness: fit a factor on one motor, test on the other(s).

    python examples/ld_fixes.py FEMM_RUNS_DIR [OUT.md]

Fix 1 is the default network since D89; this script builds the v1 network (``bridge_span_gap=True``) and applies fix 1
with ``ld_sensitivity.with_bridge_span`` so that both columns reproduce.
"""

import dataclasses
import importlib.util
import math
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fluxpathsim import api                                   # noqa: E402
from fluxpathsim.mec import builder, machine                  # noqa: E402
from benchmarks.femm import reader                        # noqa: E402

_spec = importlib.util.spec_from_file_location("ld_sensitivity", Path(__file__).with_name("ld_sensitivity.py"))
LS = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(LS)

MOTORS = [  # key, design file, FEMM run folder
    ("Prius", "ref_v_prius2004.ipm.json", "ref_v_prius2004"),
    ("Ref-I", "ref_i_oilpump.ipm.json", "ref_i_oilpump"),
]
try:                                   # Paul's private example designs (D132), when present
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from benchmarks.private import LD_FIXES_MOTORS
    MOTORS += list(LD_FIXES_MOTORS)
except ImportError:
    pass
FRACS = LS.FRACS
SPEC = ["psi_m"] + [f"{q}_{f}" for q in ("Ld", "Lq", "T") for f in FRACS]
ACCEPT = {"psi_m": 10, "Ld": 15, "Lq": 15, "T": 10}


def arm_factor(k):
    """Patch for builder.flux_linkage: scale the armature-reaction part of lambda_d and lambda_q by k."""
    orig = builder.flux_linkage

    def fl(sp, rp, th, i_d, i_q, *a, **kw):
        f = orig(sp, rp, th, i_d, i_q, *a, **kw)
        if k == 1.0 or (i_d == 0.0 and i_q == 0.0):
            return f
        f0 = orig(sp, rp, th, 0.0, i_q, *a, **kw) if i_d != 0.0 else f
        ld = f0.lambda_d + k * (f.lambda_d - f0.lambda_d)
        return dataclasses.replace(f, lambda_d=ld, lambda_q=k * f.lambda_q)
    return orig, fl


def evaluate(d, sp, rp, mt, ev, mod=None, k_arm=1.0):
    orig, fl = arm_factor(k_arm)
    builder.flux_linkage = fl
    try:
        return LS.evaluate(d, sp, rp, mt, ev, mod)
    finally:
        builder.flux_linkage = orig


def score(r):
    e = [r[k][2] for k in SPEC if k in r] + ([r["env_lambda"][2]] if "env_lambda" in r else [])
    return float(np.sqrt(np.mean(np.square(e))))


def passes(r):
    n = sum(1 for k in SPEC if k in r and abs(r[k][2]) <= ACCEPT["psi_m" if k == "psi_m" else k.split("_")[0]])
    return n, sum(1 for k in SPEC if k in r)


def load(femm_dir):
    out = []
    for key, f, run in MOTORS:
        p = Path(femm_dir) / run
        if not (p / "mtpa.csv").exists():
            continue
        d = api.load(ROOT / "benchmarks" / f)
        sp, rp = machine.machine_parts(d, saturable=True, bridge_span_gap=True)
        mt = reader.read_csv(p / "mtpa.csv")[1]
        ev = reader.read_csv(p / "envelope.csv")[1] if (p / "envelope.csv").exists() else []
        out.append((key, d, sp, rp, LS.with_bridge_span(d, rp, 0.0), mt, ev))
    return out


FACTORS = {
    "k_gap (all gap windows)": ("mod", LS.GROUPS["air gap (all windows)"]),
    "k_rib (gap over the q-axis rib)": ("mod", LS.GROUPS["air gap over the q-axis rib"]),
    "k_slot (slot + opening leakage)": ("mod", LS.GROUPS["all slot leakage"]),
    "k_arm (armature reaction on the flux map)": ("arm", None),
}
GRID = [0.6, 0.7, 0.8, 0.85, 0.9, 0.95, 1.0]


def run_factor(m, kind, pat, k):
    key, d, sp, rp0, rp1, mt, ev = m
    if kind == "mod":
        return evaluate(d, sp, rp1, mt, ev, LS.modifier(pat, k=k) if k != 1.0 else None)
    return evaluate(d, sp, rp1, mt, ev, None, k_arm=k)


def fmt_row(label, r):
    cells = [f"{r[c][2]:+.1f}" if c in r else "-" for c in LS.COLS]
    n, t = passes(r)
    return f"| {label} | " + " | ".join(cells) + f" | {n} / {t} | {score(r):.1f} |"


def head():
    return ("| Case | " + " | ".join(LS.HEAD[:-1]) + " | Pass | Score |\n|---|" + "---|" * (len(LS.HEAD) + 1))


def main(femm_dir, out=None):
    motors = load(femm_dir)
    L = ["# Candidate fixes for the MEC's high Ld / Lq, scored against FEMM", "",
         "MEC error vs FEMM in %, as in the accuracy report (spec §7.2 definitions, FEMM's angles and currents). "
         "env |lambda|: mean error over the 8 envelope points of the flux linkage magnitude (the voltage without R i). "
         "Score: RMS of the 13 spec checks and env |lambda|. Pass: spec checks within acceptance.", ""]
    # fix 1
    L += ["## Fix 1: no gap permeance over the bridge spans", "", head()]
    base = {}
    for m in motors:
        key, d, sp, rp0, rp1, mt, ev = m
        r0 = evaluate(d, sp, rp0, mt, ev)
        r1 = evaluate(d, sp, rp1, mt, ev)
        base[key] = r1
        L += [fmt_row(f"{key}: v1", r0), fmt_row(f"{key}: fix 1", r1)]
    L.append("")
    # factor scans on top of fix 1
    scans = {}
    for fname, (kind, pat) in FACTORS.items():
        scans[fname] = {}
        for m in motors:
            scans[fname][m[0]] = {k: run_factor(m, kind, pat, k) for k in GRID}
    L += ["## Correction factors on top of fix 1: score by motor over the factor", "",
          "| Factor | Motor | " + " | ".join(f"{k:g}" for k in GRID) + " | best |", "|---|---|" + "---|" * (len(GRID) + 1)]
    best = {}
    for fname, by in scans.items():
        for key, rs in by.items():
            sc = [score(rs[k]) for k in GRID]
            kb = GRID[int(np.argmin(sc))]
            best[(fname, key)] = kb
            L.append(f"| {fname} | {key} | " + " | ".join(f"{s:.1f}" for s in sc) + f" | {kb:g} |")
    L.append("")
    # one factor for all motors, and leave-one-out
    L += ["## One factor for every motor (min. summed score) and leave-one-out", "",
          "| Factor | Global best | Score by motor at the global best (fix 1 alone) | Leave-one-out: fitted on the "
          "others -> score on the motor left out (fix 1 alone) |", "|---|---|---|---|"]
    keys = [m[0] for m in motors]
    for fname, by in scans.items():
        tot = [sum(score(by[k][g]) for k in keys) for g in GRID]
        gb = GRID[int(np.argmin(tot))]
        s_at = ", ".join(f"{k} {score(by[k][gb]):.1f} ({score(by[k][1.0]):.1f})" for k in keys)
        loo = []
        for k in keys:
            others = [o for o in keys if o != k]
            t = [sum(score(by[o][g]) for o in others) for g in GRID]
            g = GRID[int(np.argmin(t))]
            loo.append(f"{k}: k {g:g} -> {score(by[k][g]):.1f} ({score(by[k][1.0]):.1f})")
        L.append(f"| {fname} | {gb:g} | {s_at} | {'; '.join(loo)} |")
    L.append("")
    # detail at the global best of each factor
    L += ["## Detail at each factor's global best (on top of fix 1)", "", head()]
    for fname, by in scans.items():
        tot = [sum(score(by[k][g]) for k in keys) for g in GRID]
        gb = GRID[int(np.argmin(tot))]
        for k in keys:
            L.append(fmt_row(f"{k}: {fname.split()[0]} = {gb:g}", by[k][gb]))
    text = "\n".join(L) + "\n"
    if out:
        Path(out).write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
