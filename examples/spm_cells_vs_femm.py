"""Ref-S: MEC with 3 / 5 / 7 / 9 magnet cells per pole, at the CP-F MTPA points, and (when the FEMM CSV is given)
against FEMM with the same metrics as reader.compare_points.

    python examples/spm_cells_vs_femm.py [femm_runs/ref_s_servo/mtpa.csv]
"""
import math
import sys
import time

import numpy as np

from pathlib import Path

ROOT = str(Path(__file__).resolve().parents[1])
sys.path.insert(0, ROOT)
CSV = sys.argv[1] if len(sys.argv) > 1 else None

from benchmarks.femm import points as P          # noqa: E402
from benchmarks.femm import reader as R          # noqa: E402
from fluxpathsim import performance                  # noqa: E402
from fluxpathsim.mec.builder import flux_linkage     # noqa: E402
from fluxpathsim.mec.machine import machine_parts    # noqa: E402
from fluxpathsim.model import MotorDesign            # noqa: E402

CELLS = (3, 5, 7, 9)
BANDS = {"psi": 5.0, "Ld": 16.0, "Lq": 13.0, "T": 8.0}   # CP11 bands (FEMM_GUIDE 8c)

d = MotorDesign.load(f"{ROOT}/benchmarks/ref_s_servo.ipm.json")
sp9, _ = machine_parts(d)

# --- the FEMM rows, or stand-in rows at the batch's own points (3 positions) ---------------------------------
if CSV:
    header, rows = R.read_csv(CSV)
    rows = [r for r in rows if r["stage"] == "mtpa"]
    src = "FEMM"
else:
    pts = P.mtpa_points(d, 3, sp=sp9)
    rows = [{"stage": "mtpa", "point": p["point"], "position": p["position"], "theta_r_deg": math.degrees(p["theta_r"]),
             "id_A": p["id"], "iq_A": p["iq"]} for p in pts]
    src = "MEC 9 cells (stand-in)"


def metrics_from(points: dict, which: str) -> dict:
    m = {}
    if "zero" in points:
        m["psi"] = points["zero"][f"lambda_d_{which}"]
    for name, v in points.items():
        if name.startswith("mtpa_"):
            f, q = name[5:], points.get(f"q_{name[5:]}")
            if q is None or v["id"] == 0:
                continue
            m[f"Ld_{f}"] = (v[f"lambda_d_{which}"] - q[f"lambda_d_{which}"]) / v["id"]
            m[f"Lq_{f}"] = v[f"lambda_q_{which}"] / v["iq"]
            m[f"T_{f}"] = v[f"torque_{which}"]
    return m


def mec_points(parts) -> dict:
    sp, rp = parts
    groups = {}
    for r in rows:
        fl = flux_linkage(sp, rp, math.radians(r["theta_r_deg"]), r["id_A"], r["iq_A"])
        g = groups.setdefault(r["point"], {"id": r["id_A"], "iq": r["iq_A"], "ld": [], "lq": []})
        g["ld"].append(fl.lambda_d)
        g["lq"].append(fl.lambda_q)
    out = {}
    for k, g in groups.items():
        ld, lq = float(np.mean(g["ld"])), float(np.mean(g["lq"]))
        out[k] = {"id": g["id"], "iq": g["iq"], "lambda_d_mec": ld, "lambda_q_mec": lq,
                  "torque_mec": 1.5 * sp.p * (ld * g["iq"] - lq * g["id"])}
    return out


# --- per variant ------------------------------------------------------------------------------------------------
results = {}
for n in CELLS:
    parts = machine_parts(d, n_cap=n)
    t = time.perf_counter()
    if CSV:
        c = R.compare_points(d, rows, parts)
        pts = c["points"]
        ref = metrics_from(pts, "femm")
    else:
        pts = mec_points(parts)
        ref = None
    t_pts = time.perf_counter() - t
    mm = metrics_from(pts, "mec")
    # full run: flux map (default settings), MTPA at Imax, base speed, peak power over the speed range
    t = time.perf_counter()
    mach = performance.machine_model(d, cache=False, n_cap=n)
    t_map = time.perf_counter() - t
    _, i_d, i_q, T_imax = mach.mtpa(mach.Imax)
    nb = float(mach.base_speed())
    speeds = np.linspace(nb, d.operating.speed_max_rpm, 9)
    pmax = max(op.T_shaft * s * math.pi / 30
               for s in speeds for op in [mach.max_torque(float(s))] if op is not None)
    results[n] = dict(rotor_nodes=len(parts[1].net.nodes), mec=mm, ref=ref, t_pts=t_pts, t_map=t_map,
                      T_imax=float(T_imax), id_mtpa=float(i_d), nb=nb, pmax=pmax,
                      psi_m=float(mach.fm.psi_m))
    print(f"n_cap {n}: done (map {t_map:.1f} s)", file=sys.stderr)

# --- report -----------------------------------------------------------------------------------------------------
base = results[9]
ref_metrics = base["ref"] if CSV else base["mec"]
keys = list(ref_metrics)
label = {"psi": "psi_m (mWb)", "Ld": "Ld app (mH)", "Lq": "Lq app (mH)", "T": "Torque (N m)"}
scale = {"psi": 1e3, "Ld": 1e3, "Lq": 1e3, "T": 1.0}

print(f"# Ref-S: magnet cells per pole vs {src}\n")
print("| Quantity | " + src + " | " + " | ".join(f"{n} cells" for n in CELLS) + " | band |")
print("|---|---|" + "---|" * len(CELLS) + "---|")
for k in keys:
    kind, _, f = k.partition("_")
    name = label[kind] + (f" at {float(f) * 100:.0f} % Imax" if f else "")
    r0 = ref_metrics[k]
    cells = []
    for n in CELLS:
        v = results[n]["mec"][k]
        e = 100 * (v - r0) / r0 if r0 else float("nan")
        flag = "" if (not CSV or abs(e) <= BANDS[kind]) else " ✗"
        cells.append(f"{v * scale[kind]:.4g} ({e:+.1f} %){flag}")
    print(f"| {name} | {r0 * scale[kind]:.4g} | " + " | ".join(cells) + f" | ±{BANDS[kind]:g} % |")

print("\n| Run (default map 21 x 21 x 5) | " + " | ".join(f"{n} cells" for n in CELLS) + " |")
print("|---|" + "---|" * len(CELLS))
for lab, f in (("rotor nodes", lambda r: f"{r['rotor_nodes']}"),
               ("flux map time here (s)", lambda r: f"{r['t_map']:.1f}"),
               ("torque on MTPA at Imax (N m)", lambda r: f"{r['T_imax']:.3f}"),
               ("MTPA id at Imax (A)", lambda r: f"{r['id_mtpa']:.2f}"),
               ("base speed (rpm)", lambda r: f"{r['nb']:.0f}"),
               ("peak power, base..max speed (kW)", lambda r: f"{r['pmax'] / 1e3:.3f}")):
    print(f"| {lab} | " + " | ".join(f(results[n]) for n in CELLS) + " |")
