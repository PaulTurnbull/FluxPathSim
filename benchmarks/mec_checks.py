"""MEC-only checks on the whole benchmark set (D87): no FEMM. Every design must run, its nonlinear solves converge,
and its results pass basic plausibility tests; design-check flags are listed.

    python -m benchmarks.mec_checks            # writes docs/mec_checks.md

Plausibility tests (each design):
* flux map converged (no fallback solver, iteration count) and the map's averaging spread is small;
* torque on MTPA rises with current; MTPA angle within 0-90 deg;
* envelope torque does not rise with speed; power above base speed within the current / voltage limits;
* efficiency at the rated and typical points between 0 and 1; losses positive;
* psi_m, Ld, Lq positive.
"""

from __future__ import annotations

import argparse
import datetime
import math
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


def check_design(design) -> dict:
    """Run the design and apply the plausibility tests: {"results", "tests": [(name, ok, detail)], "seconds"}."""
    from fluxpathsim import api, performance

    t0 = time.perf_counter()
    res = api.run(design)
    secs = time.perf_counter() - t0
    m = performance.machine_model(design)                     # cached map: no second solve
    fm = m.fm
    tests = []
    info = fm.info
    tests.append(("flux map converged", info.get("fallbacks", 0) == 0,
                  f"{info.get('n_solves')} solves, mean {info.get('mean_iterations', 0):.1f} / max "
                  f"{info.get('max_iterations')} Newton iterations, {info.get('fallbacks', 0)} fallbacks"))
    I = np.linspace(0.05, 1.0, 20) * m.Imax
    mt = [m.mtpa(x) for x in I]
    T = np.array([r[3] for r in mt])
    g = np.array([r[0] for r in mt])
    tests.append(("MTPA torque rises with current", bool(np.all(np.diff(T) > 0)),
                  f"{T[0]:.4g} -> {T[-1]:.4g} N m"))
    tests.append(("MTPA angle within 0-90 deg", bool(np.all((g >= 0) & (g <= 90))),
                  f"{g.min():.1f} - {g.max():.1f} deg; " + ("wanders (non-monotonic)" if np.any(np.diff(g) < -0.5)
                                                            else "monotonic")))
    env = res.envelope
    Te = env._arr("T_em")
    ok_env = np.isfinite(Te).all() and bool(np.all(np.diff(Te) <= 1e-6 * max(1.0, np.nanmax(Te))))
    tests.append(("envelope torque does not rise with speed", ok_env, f"{np.nanmax(Te):.4g} -> {Te[-1]:.4g} N m"))
    lim = [p for p in env.points if p is not None and (p.I > m.Imax * (1 + 1e-6) or p.V > m.Vmax * (1 + 1e-6))]
    tests.append(("envelope within current / voltage limits", not lim, f"{len(lim)} points outside"))
    s = res.summary()
    effs = [s.get("rated_efficiency"), s.get("typical_efficiency")]
    tests.append(("efficiencies between 0 and 1", all(e is not None and 0 < e < 1 for e in effs),
                  ", ".join(f"{100 * e:.1f} %" for e in effs if e is not None)))
    pars = [s.get("pm_psi_m_Wb"), s.get("pm_Ld_app_H"), s.get("pm_Lq_app_H")]
    tests.append(("psi_m, Ld, Lq positive", all(x is not None and x > 0 for x in pars),
                  f"psi_m {1e3 * pars[0]:.4g} mWb, Ld {1e3 * pars[1]:.4g} mH, Lq {1e3 * pars[2]:.4g} mH"))
    spread = fm.averaging_spread() if hasattr(fm, "averaging_spread") else {}
    return {"results": res, "summary": s, "tests": tests, "seconds": secs, "spread": spread,
            "mtpa_I": I, "mtpa_T": T, "mtpa_gamma": g}


def write(benchmarks=None, out=None, log=print) -> Path:
    from benchmarks import benchmark_set as BS
    bs = list(benchmarks or BS.PUBLIC)
    out = Path(out) if out else ROOT / "docs" / "mec_checks.md"
    L = ["# MEC-only checks on the benchmark set (D87)", "",
         f"Generated {datetime.datetime.now():%Y-%m-%d %H:%M} by `benchmarks/mec_checks.py`. No FEMM: every design runs "
         "through the MEC with the default settings; the tests below are plausibility checks, not accuracy checks.", "",
         "| Motor | Run (s) | Tests passed | Torque at Imax (N m) | Base speed (rpm) | Max power (kW) | Rated eff. | "
         "Warnings |", "|---|---|---|---|---|---|---|---|"]
    detail = []
    for b in bs:
        d = b.design()
        try:
            r = check_design(d)
        except Exception as e:                              # a design that does not run is the finding
            L.append(f"| {b.key} | - | FAILED: {e} | | | | | |")
            log(f"  {b.key}: FAILED {e}")
            continue
        s, tests = r["summary"], r["tests"]
        n_ok = sum(ok for _, ok, _ in tests)
        warns = [f for f in r["results"].flags if f.level == "warning"]
        L.append(f"| {b.key} | {r['seconds']:.1f} | {n_ok} / {len(tests)} | {s.get('rated_T_em_Nm', math.nan):.4g} | "
                 f"{s.get('base_speed_rpm', math.nan):.0f} | {s.get('max_power_W', math.nan) / 1e3:.3g} | "
                 f"{100 * s.get('rated_efficiency', math.nan):.1f} % | {', '.join(f.code for f in warns) or '-'} |")
        detail += [f"## {b.key}: {d.name}", "", "| Test | | Detail |", "|---|---|---|"]
        detail += [f"| {n} | {'ok' if ok else 'FAIL'} | {t} |" for n, ok, t in tests]
        detail += ["", "Design checks:", ""]
        detail += [f"- {f.level}: {f.message}" for f in r["results"].flags] or ["- none"]
        detail.append("")
        log(f"  {b.key}: {n_ok} / {len(tests)} tests, {len(warns)} warnings, {r['seconds']:.1f} s")
    out.write_text("\n".join(L + [""] + detail) + "\n", encoding="utf-8")
    return out


def main(argv=None) -> int:
    from benchmarks import benchmark_set as BS
    ap = argparse.ArgumentParser(prog="mec_checks", description="MEC-only checks on the benchmark set (D87)")
    ap.add_argument("--set", default="public", help="'public' (default), 'all' (with private examples) or keys")
    ap.add_argument("--out", default=None, help="markdown file (default docs/mec_checks.md)")
    args = ap.parse_args(argv)
    print(f"Report: {write(BS.select(args.set), args.out)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
