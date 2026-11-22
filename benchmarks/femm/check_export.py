"""CP-B check of the FEMM export (WP29): solve an exported .fem in FEMM and the pyfemm-drawn model of the same design
at the same point, and compare. Run from the ``code`` folder with the project's Python:

    .venv\\Scripts\\python -m benchmarks.femm.check_export benchmarks\\ref_v_prius2004.ipm.json --point rated
    .venv\\Scripts\\python -m benchmarks.femm.check_export benchmarks\\ref_i_oilpump.ipm.json --point rated

Steps: (1) ``export_femm`` writes ``femm_runs/export_check/<name>_<point>.fem`` and its side note; (2) FEMM opens
that file, meshes and solves it (``opendocument`` / ``mi_analyze``); (3) the WP07 driver draws the same design
through pyfemm with the same mesh setting, sets the same rotor angle and circuit currents and solves; (4) the phase
flux linkages, dq flux linkages, torque (air-gap integral) and node counts are printed side by side with the MEC's
values from the side note, and written to ``<name>_<point>_check.md``. Acceptance (plan CP-B): exported and
pyfemm-drawn results equal within 0.1 % (full machine). ``--dry-run`` uses the stand-in (no FEMM).
"""

from __future__ import annotations

import argparse
import math
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def _solve_open(femm, path, circuits, a: int) -> dict:
    femm.opendocument(str(path))
    t0 = time.perf_counter()
    femm.mi_analyze(1)
    femm.mi_loadsolution()
    lam = [float(_re(femm.mo_getcircuitproperties(c)[2])) / a for c in circuits]
    T = -float(_re(femm.mo_gapintegral("AGE", 0)))
    nodes = int(femm.mo_numnodes()) if hasattr(femm, "mo_numnodes") else 0
    femm.mo_close()
    return {"lambda_abc": lam, "torque_gap": T, "nodes": nodes, "solve_s": time.perf_counter() - t0}


def _re(x):
    return x.real if isinstance(x, complex) else x


def check(design, point: str = "rated", mesh: str = "fine", angle=None, femm=None, out=None, log=print, **pkw) -> dict:
    from benchmarks.femm import driver
    from fluxpathsim.femm import mesh as M
    from fluxpathsim.femm.export import export_femm
    from fluxpathsim.femm.model import build_model
    from fluxpathsim.mec.builder import park

    out = Path(out or ROOT / "femm_runs" / "export_check")
    out.mkdir(parents=True, exist_ok=True)
    stem = "".join(ch if ch.isalnum() or ch in "-_" else "_" for ch in design.name)[:40] + f"_{point}"
    log(f"Exporting {design.name}, {point}, mesh {mesh} ...")
    r = export_femm(design, out / f"{stem}.fem", point, angle, mesh, **pkw)
    a = design.winding.a
    circuits = ("A", "B", "C")
    log(f"  {r.fem_path}  ({r.counts['nodes']} drawing nodes); FEMM solving the exported file ...")
    ex = _solve_open(femm, r.fem_path, circuits, a)
    log(f"  done in {ex['solve_s']:.0f} s ({ex['nodes']} mesh nodes). Drawing the same design through pyfemm ...")
    m = build_model(design, **M.get(mesh).build_kwargs(design))
    driver.draw(femm, m, out / f"{stem}_pyfemm.fem")
    py = driver.solve_point(femm, m, math.radians(r.theta_r_deg), r.i_abc_A, m.poles // 2)
    log(f"  done in {py['solve_s']:.0f} s ({py.get('nodes', 0)} mesh nodes).")
    te = math.radians(r.theta_e_deg)
    p = m.poles // 2
    rows = []
    res = {"export": r, "exported": ex, "pyfemm": py, "rows": rows}
    vals = {}
    for name, d in (("exported", ex), ("pyfemm", py)):
        ld, lq = park(d["lambda_abc"], te)
        vals[name] = list(d["lambda_abc"]) + [ld, lq, d["torque_gap"],
                                              1.5 * p * (ld * r.point.iq_A - lq * r.point.id_A)]
    mec = r.mec
    mec_vals = (list(mec["lambda_abc_Wb"]) + [mec["lambda_d_Wb"], mec["lambda_q_Wb"], mec["torque_Nm"],
                                                mec["torque_Nm"]]) if mec and "error" not in mec else [math.nan] * 7
    names = ["lambda_a (mWb)", "lambda_b (mWb)", "lambda_c (mWb)", "lambda_d (mWb)", "lambda_q (mWb)",
             "torque, gap integral (N m)", "torque, 3/2 p (ld iq - lq id) (N m)"]
    worst = 0.0
    scale_lam = max(abs(x) for x in vals["pyfemm"][:5]) or 1.0
    for k, nm in enumerate(names):
        e, q, c = vals["exported"][k], vals["pyfemm"][k], mec_vals[k]
        f = 1e3 if "mWb" in nm else 1.0
        ref = scale_lam if "mWb" in nm else (abs(q) or 1.0)
        diff = 100.0 * (e - q) / ref
        worst = max(worst, abs(diff))
        rows.append((nm, e * f, q * f, c * f, diff))
    res["worst_pct"] = worst
    res["pass"] = worst <= 0.1
    lines = [f"# FEMM export check: {design.name}, {point}", "",
             f"Rotor angle {r.theta_r_deg:.6g} deg (MEC), mesh {mesh}; exported file {r.fem_path.name}, "
             f"{ex['nodes']} mesh nodes; pyfemm-drawn {py.get('nodes', 0)} mesh nodes.", "",
             "| Quantity | Exported .fem | pyfemm-drawn | MEC (2-D) | Exported vs pyfemm (%) |", "|---|---:|---:|---:|---:|"]
    for nm, e, q, c, d in rows:
        lines.append(f"| {nm} | {e:.5g} | {q:.5g} | {c:.5g} | {d:+.3f} |")
    lines += ["", "Flux-linkage differences are relative to the largest pyfemm phase / dq flux linkage.",
              f"**Largest difference {worst:.3f} % -> {'PASS' if res['pass'] else 'CHECK'}** (CP-B: within 0.1 %)."]
    md = out / f"{stem}_check.md"
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    res["report"] = md
    for ln in lines[4:]:
        log(ln)
    log(f"Report: {md}")
    return res


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Solve an exported .fem and the pyfemm model at the same point.")
    ap.add_argument("design")
    ap.add_argument("--point", default="rated", choices=["noload", "rated", "typical", "demag"])
    ap.add_argument("--mesh", default="fine")
    ap.add_argument("--angle", type=float, default=None, help="MEC rotor angle, mechanical deg (default: d on A)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--hide", action="store_true")
    a = ap.parse_args(argv)
    from benchmarks.femm.run_femm import open_femm
    from fluxpathsim import api
    d = api.load(a.design)
    femm = open_femm(a.dry_run, a.hide, d)
    try:
        r = check(d, a.point, a.mesh, a.angle, femm)
    finally:
        if hasattr(femm, "closefemm"):
            femm.closefemm()
    return 0 if r["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
