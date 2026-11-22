"""WP13 evidence: the nonlinear mesh (loop-flux) Newton solver (D38, D48).

Writes docs/nonlinear_solver_report.md:
  1. single saturable branch vs bisection,
  2. the CP3 bridge circuit: undamped nodal Newton vs the WP13 solver (Newton and fixed point),
  3. a residual history (quadratic convergence),
  4. full Ref-V and Ref-I networks with every iron branch saturable, no load to 3 x Imax,
  5. timing on a 156-node saturable grid.

Sections 4-5 test the solver only. The motor networks here still use the WP11/12 bridge flux sources;
the saturable motor network, no-load psi_m and bridge B are WP14 / CP5.

    python examples/nonlinear_solver_report.py   [output.md]
"""

import sys
import time
from pathlib import Path

import numpy as np
from scipy.optimize import brentq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "examples"))

from nodal_vs_mesh_newton import nodal  # noqa: E402  (CP3 undamped nodal Newton)
from test_wp13_nonlinear import (BH, MU0, cp3_circuit, core_gap, saturable_motor_network,  # noqa: E402
                                 test_timing_150_node_grid)
from fluxpathsim.mec.network import Network  # noqa: E402
from fluxpathsim.model import MotorDesign  # noqa: E402


def timed(fn, n=5):
    fn()
    t = time.perf_counter()
    for _ in range(n):
        out = fn()
    return out, (time.perf_counter() - t) / n * 1e3


def grid():
    """Same grid as the test (156 nodes)."""
    import inspect
    src = inspect.getsource(test_timing_150_node_grid)
    body = src.split('"""', 2)[2].split("assert len")[0]
    ns = {"Network": Network, "np": np, "BH": BH, "MU0": MU0}
    exec("\n".join(line[4:] for line in body.splitlines()), ns)
    return ns["n"]


def main(out: Path):
    L = ["# WP13 nonlinear solver: evidence", "",
         "Mesh (loop-flux) Newton-Raphson with the analytic Jacobian l/A dH/dB, an Armijo line search on the "
         "stored magnetic energy (convex, so descent is guaranteed from any start) and a secant-permeability "
         "fixed-point fallback with exact line minimisation (D38, D48). Steel: M19-29G. Tolerance: KVL "
         "residual <= 1e-9 x the largest MMF in the problem.", ""]

    L += ["## 1. Single saturable branch vs bisection", "",
          "Coil MMF F drives an iron core (200 mm, 4 cm2) in series with a 0.5 mm air gap. "
          "Reference: bisection (Brent) on F = l H(B) + g B / mu0 to 1e-15.", "",
          "| F (A) | B, solver (T) | B, bisection (T) | relative error | Newton iterations |", "|---|---|---|---|---|"]
    for F in (5, 50, 500, 2000, 1e4, 1e5, 1e6):
        s = core_gap(F).solve()
        Bx = brentq(lambda B: 0.2 * float(BH.H(B)) + 0.5e-3 * B / MU0 - F, 0, 20, xtol=1e-15, rtol=1e-15)
        L.append(f"| {F:g} | {s.B('core'):.10f} | {Bx:.10f} | {abs(s.B('core') / Bx - 1):.1e} | "
                 f"{s.info['iterations']} |")

    L += ["", "## 2. CP3 bridge circuit", "",
          "Coil, iron core and a 0.5 mm air gap in parallel with a thin saturable bridge (2 mm x 0.1 cm2): the "
          "circuit used at CP3 to show that undamped nodal Newton fails. Iterations to convergence from the "
          "default start (linear solve at mu_r(1.0 T)).", "",
          "| Coil MMF (A) | Core B (T) | Bridge B (T) | Undamped nodal Newton (CP3) | WP13 Newton | line-search cuts "
          "| WP13 fixed point |", "|---|---|---|---|---|---|---|"]
    for F in (50, 200, 500, 1000, 2000, 5000, 10000, 20000, 50000):
        s = cp3_circuit(F).solve()
        fp = cp3_circuit(F).solve(algorithm="fixed_point")
        itn, _ = nodal(F)
        L.append(f"| {F} | {s.B('core'):.3f} | {s.B('bridge'):.3f} | {itn if itn else 'no convergence (60)'} | "
                 f"{s.info['iterations']} | {s.info['line_search_cuts']} | {fp.info['iterations']} |")

    s = cp3_circuit(1000).solve(guess=1e4 * cp3_circuit(1000).solve().phi)
    L += ["", "## 3. Residual history", "",
          "CP3 circuit at 1000 A, started with every branch flux 10,000 times its solution (far beyond "
          "saturation):", "",
          "| Iteration | relative KVL residual |", "|---|---|"]
    L += [f"| {k} | {r:.2e} |" for k, r in enumerate(s.info["residual_history"])]
    L += ["", f"Line-search step cuts: {s.info['line_search_cuts']}. The last steps show the quadratic "
          "convergence of Newton (the error roughly squares each iteration).", ""]

    L += ["## 4. Motor networks with saturable iron", "",
          "Full linear WP10-WP12 networks (sector, rotor at phi_A + tau/3) with every stator tooth tip, tooth "
          "body and yoke segment and every rotor pole-cap, q-rib and rotor-yoke branch given the steel's B-H "
          "curve. Bridges and posts remain the WP11/12 saturated flux sources (WP14 makes them saturable). "
          "Times are the mean of 5 solves of the assembled network, including the topology analysis.", "",
          "| Design | id (A) | iq (A) | Newton iterations | cuts | fallback | peak iron B (T) | KVL residual | "
          "time (ms) |", "|---|---|---|---|---|---|---|---|---|"]
    for path, name in (("ref_v_prius2004.ipm.json", "Ref-V Prius"), ("ref_i_oilpump.ipm.json", "Ref-I")):
        I = MotorDesign.load(ROOT / "benchmarks" / path).operating.Imax_A
        for di, qi in ((0, 0), (-1, 0), (0, 1), (-0.7, 0.7), (0, 3), (3, 0)):
            _, net = saturable_motor_network(path, di * I, qi * I, k=1)

            def run():
                net._topo = None                      # include the topology analysis in the time
                return net.solve()
            s, dt = timed(run)
            Bmax = max(abs(s.B(b.name)) for b in net.branches if b.bh is not None)
            L.append(f"| {name} | {di * I:g} | {qi * I:g} | {s.info['iterations']} | {s.info['line_search_cuts']} "
                     f"| {'yes' if s.info['fallback_used'] else 'no'} | {Bmax:.2f} | {s.kvl_residual:.0e} | "
                     f"{dt:.1f} |")
        L.append(f"| | | | | | | | | {len(net.topology().nodes)} nodes, {len(net.branches)} branches, "
                 f"{s.info['unknowns']} loop unknowns |")

    n = grid()
    def run_grid():
        n._topo = None
        return n.solve()
    s, dt = timed(run_grid)
    Bmax = max(abs(s.B(b.name)) for b in n.branches if b.bh is not None)
    L += ["", "## 5. Timing on a 156-node grid", "",
          f"12 x 13 grid of saturable iron with coils, air gaps and an anti-periodic boundary: "
          f"{len(n.topology().nodes)} nodes, {len(n.branches)} branches, {s.info['unknowns']} loop unknowns, "
          f"{s.info['saturable_branches']} saturable branches, peak B {Bmax:.2f} T. "
          f"Newton: {s.info['iterations']} iterations, {dt:.1f} ms per solve (WP14 target for the motor network: "
          "20 ms).", ""]
    text = "\n".join(L)
    print(text)
    out.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "nonlinear_solver_report.md")
