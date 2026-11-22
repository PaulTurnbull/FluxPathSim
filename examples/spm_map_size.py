"""D126 review script. Ref-S: how small can the flux map be under id = 0 control (field weakening above base speed)?

Compares reduced grids (5 magnet cells) with the full 21 x 21 x 5 map (5 cells) and with today's run (9 cells,
21 x 21 x 5, MTPA). id = 0 control is the PM machine's control law "id0" (WP36b, D127).

    python examples/spm_map_size.py [Imax factor, default 1]
"""
import math
import sys
import time

import numpy as np

from pathlib import Path

ROOT = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, ROOT)
from fluxpathsim import performance as perf          # noqa: E402
from fluxpathsim.fluxmap import FluxMapSettings      # noqa: E402
from fluxpathsim.model import MotorDesign            # noqa: E402

d = MotorDesign.load(f"{ROOT}/benchmarks/ref_s_servo.ipm.json")
K = float(sys.argv[1]) if len(sys.argv) > 1 else 1.0
d = d.model_copy(update={"operating": d.operating.model_copy(update={"Imax_A": K * d.operating.Imax_A})})
nmax = d.operating.speed_max_rpm


def id0(m):
    """Switch the machine to id = 0 control (WP36b, D127: the PM machine's control law)."""
    m.control_law, m.law_label, m._mtpa_tab = "id0", "id=0", None
    return m


def summary(m):
    nb = m.base_speed()
    speeds = np.linspace(500, nmax, 8)
    env = [m.max_torque(float(s)) for s in speeds]
    T_env = np.array([op.T_shaft if op else np.nan for op in env])
    P = T_env * speeds * math.pi / 30
    # efficiency at a few torque / speed points (shaft torque requests)
    Tq = float(m.torque(0.0, m.Imax))
    eff = []
    for s in (1000, 3000, nmax):
        for f in (0.25, 0.75):
            op = m.torque_request(f * Tq, float(s))
            eff.append(op.efficiency if op else np.nan)
    return dict(psi=float(m.fm.psi_m), T_imax=Tq, nb=nb, T_env=T_env, Pmax=np.nanmax(P), eff=np.array(eff))


cases = [("D125: 9 cells, 21x21x5, MTPA", dict(n_cap=9), FluxMapSettings(), False),
         ("5 cells, 21x21x5, id=0", dict(n_cap=5), FluxMapSettings(), True)]
for n_id, n_iq, n_t in ((7, 11, 5), (5, 7, 5), (4, 6, 5), (5, 7, 3), (5, 7, 1)):
    cases.append((f"5 cells, {n_id}x{n_iq}x{n_t}, id=0", dict(n_cap=5), FluxMapSettings(n_id=n_id, n_iq=n_iq,
                                                                                        n_theta=n_t), True))
rows = []
for label, kw, ms, ctl in cases:
    t = time.perf_counter()
    m = perf.machine_model(d, map_settings=ms, cache=False, **kw)
    t_map = time.perf_counter() - t
    n_solves = int(np.size(m.fm.iterations))
    if ctl:
        id0(m)
    t = time.perf_counter()
    s = summary(m)
    s.update(label=label, t_map=t_map, n=n_solves, t_perf=time.perf_counter() - t)
    rows.append(s)
    print(f"{label}: map {t_map:.1f} s", file=sys.stderr)

ref = rows[1]
print("| Case | solves | map time (s) | psi_m (mWb) | T(id=0, Imax) | base speed | peak power | worst envelope T | "
      "worst efficiency |")
print("|---|---|---|---|---|---|---|---|---|")
for r in rows:
    dT = np.nanmax(np.abs(r["T_env"] / ref["T_env"] - 1)) * 100
    de = np.nanmax(np.abs(r["eff"] - ref["eff"])) * 100
    print(f"| {r['label']} | {r['n']} | {r['t_map']:.2f} | {r['psi'] * 1e3:.2f} | {r['T_imax']:.3f} N m "
          f"({(r['T_imax'] / ref['T_imax'] - 1) * 100:+.2f} %) | {r['nb']:.0f} rpm ({(r['nb'] / ref['nb'] - 1) * 100:+.2f} %) "
          f"| {r['Pmax'] / 1e3:.3f} kW ({(r['Pmax'] / ref['Pmax'] - 1) * 100:+.2f} %) | {dT:.2f} % | {de:.2f} pt |")
print("\nReference for the % columns: 5 cells, 21x21x5, id = 0. Efficiencies at 1000 / 3000 / nmax rpm, 25 / 75 % "
      "of T(id = 0, Imax); envelope torque at 8 speeds 500 rpm..nmax.")
print("ref efficiencies:", np.round(ref["eff"] * 100, 2), " envelope T:", np.round(ref["T_env"], 3))
