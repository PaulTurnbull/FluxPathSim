"""P5 error-source study (CP11 lead): why the MEC's apparent Ld (and Lq) come out 10-22 % above FEMM.

For each design with FEMM mtpa (and envelope) results, one MEC branch group at a time is scaled (saturable branches:
area x k; linear reluctances: R / k; flux sources: Phi x k) or made non-saturating (mu_r 10,000), and the spec §7.2
metrics are recomputed at FEMM's own rotor angles and currents with the harness (benchmarks/femm/reader.py), so the
numbers are directly comparable with femm_runs/accuracy/accuracy_report.md. Envelope points are summarised by the error
in |lambda| (the flux linkage the inverter has to drive, i.e. the voltage error without the R i term).

    python examples/ld_sensitivity.py FEMM_RUNS_DIR [OUT.md]

Since D89 the default network is fix 1; this study builds the v1 network (``bridge_span_gap=True``) and applies fix 1
itself with :func:`with_bridge_span`, so its tables reproduce as made.
"""

import math
import re
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fluxpathsim import api                                   # noqa: E402
from fluxpathsim.mec import builder, machine                  # noqa: E402
from benchmarks.femm import reader                        # noqa: E402

MU0 = 4e-7 * math.pi
DESIGNS = {"ref_i_oilpump": "ref_i_oilpump.ipm.json", "ref_v_prius2004": "ref_v_prius2004.ipm.json"}
FRACS = ("0.25", "0.5", "0.75", "1")

GROUPS = {
    "air gap (all windows)": r"^gap\d+_",
    "air gap over the pole cap": r"^gap\d+_A",
    "air gap over the q-axis rib": r"^gap\d+_QT",
    "slot leakage (slot body)": r"^slot\d",
    "slot-opening / tooth-tip leakage": r"^open\d",
    "all slot leakage": r"^(open|slot)\d",
    "magnet permeance (Br flux kept)": r"^r\.magnet",
    "barrier leakage (air)": r"^r\.barrier",
    "bridges": r"^r\.bridge",
    "q-axis rib": r"^r\.rib",
    "pole cap, tangential": r"^r\.cap_t",
    "pole cap, radial": r"^r\.cap_r",
    "rotor yoke": r"^r\.ryoke",
    "stator tooth tips": r"^tip\d",
    "stator tooth bodies": r"^body\d",
    "stator yoke": r"^yoke\d",
}
IRON = r"^(tip|body|yoke)\d|^r\.(cap|rib|ryoke)"


def modifier(pattern, k=None, linear=False):
    rx = re.compile(pattern)

    def mod(net):
        for b in net.branches:
            if not rx.search(b.name):
                continue
            if linear and b.bh is not None and b.kind == "reluctance":
                b.R = b.length_m / (MU0 * 1e4 * b.area_m2)
                b.bh = None
            elif k is not None:
                if b.bh is not None:
                    b.area_m2 *= k
                if b.kind == "reluctance":
                    b.R /= k
                    if b.name.startswith("r.magnet"):
                        b.Fs /= k           # magnets: permeance x k with the remanent (Norton) flux kept
                else:
                    b.Phi *= k
        return net
    return mod


def compose(*mods):
    def mod(net):
        for m in mods:
            net = m(net)
        return net
    return mod


def evaluate(design, sp, rp, mtpa_rows, env_rows, mod=None):
    orig = builder.assemble

    def patched(*a, **kw):
        net = orig(*a, **kw)
        return mod(net) if mod else net
    builder.assemble = patched
    try:
        cmp = reader.compare_points(design, mtpa_rows, (sp, rp))
        env = reader.compare_points(design, env_rows, (sp, rp)) if env_rows else None
    finally:
        builder.assemble = orig
    out = {}
    for key, (f, m) in cmp["metrics"].items():
        out[key] = (f, m, 100 * (m - f) / f)
    if env:
        errs = []
        for v in env["points"].values():
            lf = math.hypot(v["lambda_d_femm"], v["lambda_q_femm"])
            lm = math.hypot(v["lambda_d_mec"], v["lambda_q_mec"])
            errs.append(100 * (lm / lf - 1))
        out["env_lambda"] = (None, None, float(np.mean(errs)))
        out["env_T"] = (None, None, float(np.mean([v["torque_err_pct"] for v in env["points"].values()])))
    return out


def score(r):
    """RMS of the Ld / Lq / T errors over the four currents plus psi_m: one number to rank fixes."""
    keys = [f"{q}_{f}" for q in ("Ld", "Lq", "T") for f in FRACS] + ["psi_m"]
    return float(np.sqrt(np.mean([r[k][2] ** 2 for k in keys if k in r])))


COLS = ["psi_m"] + [f"Ld_{f}" for f in FRACS] + [f"Lq_{f}" for f in ("0.25", "1")] + [f"T_{f}" for f in ("0.25", "1")] \
    + ["env_lambda", "env_T"]
HEAD = ["psi_m", "Ld 25", "Ld 50", "Ld 75", "Ld 100", "Lq 25", "Lq 100", "T 25", "T 100", "env abs(lambda)", "env T", "RMS"]


def row(label, change, r):
    cells = [f"{r[c][2]:+.1f}" if c in r else "-" for c in COLS]
    return f"| {label} | {change} | " + " | ".join(cells) + f" | {score(r):.1f} |"


def study(name, femm_dir, cases):
    d = api.load(ROOT / "benchmarks" / DESIGNS[name])
    sp, rp = machine.machine_parts(d, saturable=True, bridge_span_gap=True)
    _, mtpa = reader.read_csv(Path(femm_dir) / name / "mtpa.csv")
    envp = Path(femm_dir) / name / "envelope.csv"
    env = reader.read_csv(envp)[1] if envp.exists() else []
    res = []
    for label, change, mod in cases:
        res.append((label, change, evaluate(d, sp, rp, mtpa, env, mod)))
    return d, res


def standard_cases():
    cases = [("baseline", "-", None),
             ("all iron", "no saturation", modifier(IRON, linear=True))]
    for g, pat in GROUPS.items():
        for change, kw in (("x 0.8", {"k": 0.8}), ("x 0.5", {"k": 0.5})):
            cases.append((g, change, modifier(pat, **kw)))
    return cases


def table(title, d, res, note=""):
    L = [f"## {title}: {d.name}", ""]
    if note:
        L += [note, ""]
    L += ["MEC error vs FEMM in % (psi_m, apparent Ld / Lq and MTPA torque at 25-100 % Imax, spec §7.2 definitions; "
          "env: mean over the 8 envelope points of the |lambda| and torque errors at FEMM's currents). RMS: over the 13 "
          "spec checks psi_m, Ld, Lq, T.", "",
          "| Group | Change | " + " | ".join(HEAD) + " |", "|---|---|" + "---|" * len(HEAD)]
    L += [row(*x) for x in res]
    return "\n".join(L) + "\n"


def main(femm_dir, out=None):
    from fluxpathsim.mec import rotor_networks as RN
    parts = ["# MEC sensitivity of apparent Ld / Lq to each branch group (Ref-I and Prius, FEMM batch 2026-11-16)", "",
             "Generated by `examples/ld_sensitivity.py`; reading in `docs/ld_sensitivity_report.md`.", ""]
    for name in DESIGNS:
        d, res = study(name, femm_dir, standard_cases())
        parts.append(table("v1 network, one group at a time", d, res))
    for name in DESIGNS:
        d = api.load(ROOT / "benchmarks" / DESIGNS[name])
        sp, rp = machine.machine_parts(d, saturable=True, bridge_span_gap=True)
        _, mt = reader.read_csv(Path(femm_dir) / name / "mtpa.csv")
        _, ev = reader.read_csv(Path(femm_dir) / name / "envelope.csv")
        res = [("v1", "-", evaluate(d, sp, rp, mt, ev))]
        for keep in (0.0, 0.25, 0.5):
            res.append(("bridge-span gap permeance", f"x {keep}", evaluate(d, sp, with_bridge_span(d, rp, keep), mt, ev)))
        for share in (0.0, 1.0):
            old = RN.BRIDGE_SPAN_TO_CAP
            RN.BRIDGE_SPAN_TO_CAP = share
            try:
                sp2, rp2 = machine.machine_parts(d, saturable=True, bridge_span_gap=True)
            finally:
                RN.BRIDGE_SPAN_TO_CAP = old
            res.append(("bridge span all to the " + ("rib" if share == 0 else "cap edge"), "-",
                        evaluate(d, sp2, rp2, mt, ev)))
        parts.append(table("Rotor surface over the end barriers (bridge spans)", d, res))
    for name in DESIGNS:
        d = api.load(ROOT / "benchmarks" / DESIGNS[name])
        sp, rp0 = machine.machine_parts(d, saturable=True, bridge_span_gap=True)
        rp = with_bridge_span(d, rp0, 0.0)
        _, mt = reader.read_csv(Path(femm_dir) / name / "mtpa.csv")
        _, ev = reader.read_csv(Path(femm_dir) / name / "envelope.csv")
        res = [("fix 1 (no gap permeance over the bridge spans)", "-", evaluate(d, sp, rp, mt, ev)),
               ("all iron", "no saturation", evaluate(d, sp, rp, mt, ev, modifier(IRON, linear=True)))]
        for g, pat in GROUPS.items():
            for change, k in (("x 0.8", 0.8), ("x 1.25", 1.25)):
                res.append((g, change, evaluate(d, sp, rp, mt, ev, modifier(pat, k=k))))
        parts.append(table("After fix 1, one group at a time", d, res))
    text = "\n".join(parts)
    if out:
        Path(out).write_text(text, encoding="utf-8")
    print(text)



# ---------------------------------------------------------------------------------------------------------------
# Structural variants: the rotor surface over the end barriers (bridge spans)
# ---------------------------------------------------------------------------------------------------------------

def bridge_spans(design, rp):
    """Angular intervals (rotor frame, rad) of the rotor surface over the end barriers: [c -+ phi_OB, c -+ phi_OT]."""
    from fluxpathsim.model import derived
    g = derived(design).rotor
    psi, p_ot, p_ob = g.inputs.psi, g.phi_OT, g.phi_OB
    n = int(round(rp.sector_angle / (2 * psi)))
    out = []
    for k in range(-1, n + 1):
        ck = 2 * psi * k
        out += [(ck - p_ob, ck - p_ot), (ck + p_ot, ck + p_ob)]
    return out


def with_bridge_span(design, rp, keep: float):
    """Rotor part whose surface over the bridge spans keeps only the fraction ``keep`` of its gap permeance (the
    spans are narrowed about their centres; 0 removes them: no gap flux enters the rotor over a saturated bridge)."""
    import dataclasses
    spans = bridge_spans(design, rp)
    new = []
    for node, a, b in rp.surface:
        pieces = [(a, b)]
        for s0, s1 in spans:
            nxt = []
            for p0, p1 in pieces:
                lo, hi = max(p0, s0), min(p1, s1)
                if hi <= lo:
                    nxt.append((p0, p1))
                    continue
                if p0 < lo:
                    nxt.append((p0, lo))
                if keep > 0:
                    mid, half = 0.5 * (lo + hi), 0.5 * keep * (hi - lo)
                    nxt.append((mid - half, mid + half))
                if hi < p1:
                    nxt.append((hi, p1))
            pieces = nxt
        new += [(node, p0, p1) for p0, p1 in pieces if p1 - p0 > 1e-12]
    return dataclasses.replace(rp, surface=new)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
