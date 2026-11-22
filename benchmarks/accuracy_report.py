"""Accuracy harness (WP25): the MEC against FEMM on the benchmark set, as the spec §7.2 table plus error-source
diagnostics, for CP11 (accuracy, error sources, calibration decision).

    .venv\\Scripts\\python -m benchmarks.accuracy_report                 # whole set, femm_runs/accuracy/
    .venv\\Scripts\\python -m benchmarks.accuracy_report --set ref_v_prius2004,ref_i_oilpump

For each motor it reads whatever FEMM results exist (``benchmarks.femm.batch`` writes them) and solves the MEC at
exactly FEMM's rotor angles and currents (no interpolation), so differences are model differences:

* **Spec §7.2 checks** — psi_m (±10 %); apparent Ld, Lq on the MTPA path at 25-100 % Imax (±15 %); torque there
  (±10 %); with a FEMM flux map: envelope torque at 10 speeds (±20 %), base speed and maximum power (±15 %),
  efficiency at the rated point (±3 points). Envelope quantities come from the same performance code run on the
  FEMM map and on the MEC map at the same grid and positions; the iron-loss model (MEC peak B) is shared, so the
  efficiency check measures the operating-point difference, not the loss model.
* **Torque error budget** on each MTPA point: dT = 3/2 p (d lambda_d iq - d lambda_q id) split exactly into
  magnet flux (psi_m: magnet, bridges, barrier leakage), cross-coupling (lambda_d(0, iq) - psi_m: q current
  saturating d paths), d-axis armature (lambda_d(id, iq) - lambda_d(0, iq): d-path permeance, bridges
  desaturating), q-path (lambda_q(0, iq): q-axis rib, pole cap, slot leakage, teeth) and d-on-q
  (lambda_q(id, iq) - lambda_q(0, iq)).
* **Envelope spot checks** (envelope stage, D87): FEMM at the MEC's own maximum-torque points above base speed.
  At each point the torque and voltage at the same current are compared, and the FEMM-corrected envelope torque is
  estimated by correcting the MEC map locally (lambda_d shifted, lambda_q scaled by FEMM / MEC at that point) and
  repeating the maximum-torque search; base speed and rated-point efficiency use the correction at the Imax MTPA
  point. Without a full map these estimates stand in for the envelope, base-speed, power and efficiency checks.
* **Flux-map error pattern** (map stage): lambda_d, lambda_q errors over the grid, summarised on the iq = 0 row
  (d axis, bridges), the id = 0 column (q axis and cross-coupling) and the interior; heat maps.
* **Branch groups** (where FEMM solutions were kept): MEC branch flux against FEMM flux through the same
  cross-sections, summed per group (teeth, yoke, magnets, bridges, q-rib, pole cap, rotor yoke, post).
* **Magnet position in the slot** (designs with fill < 1): FEMM psi_m and torque at Imax with the magnets at either
  end of their slots against centred (the MEC always centres them, D30).
* **Across the set**: pass counts, bias and spread of each metric, and the calibration-policy check (a single
  global factor fitted on one half of the set and tested on the other).

FEMM results made from different design inputs (the CSV's input hash) are flagged stale and left out.
"""

from __future__ import annotations

import argparse
import csv
import datetime
import math
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

ACCEPT = {"psi_m": 10.0, "Ld": 15.0, "Lq": 15.0, "T": 10.0, "envelope": 20.0, "base_speed": 15.0,
          "max_power": 15.0, "efficiency": 3.0}
N_ENVELOPE_SPEEDS = 10
BRANCH_GROUPS = (("stator.tooth_body", "stator teeth (body)"), ("stator.tooth_tip", "stator tooth tips"),
                 ("stator.yoke", "stator yoke"), ("rotor.magnet", "magnets"), ("rotor.bridge", "bridges"),
                 ("rotor.q_rib", "q-axis rib"), ("rotor.pole_cap", "pole cap"), ("rotor.rotor_yoke", "rotor yoke"),
                 ("rotor.center_post", "centre post"))
KEPT_POINTS = ("zero", "q_1", "mtpa_1")
BUDGET_TERMS = (("magnet", "magnet flux psi_m"), ("cross", "cross-coupling"), ("d_arm", "d-axis armature"),
                ("q_path", "q path"), ("d_on_q", "d on q"))


@dataclass
class Check:
    quantity: str
    at: str
    femm: float
    mec: float
    unit: str
    err: float              # % (or percentage points for efficiency)
    accept: float
    kind: str               # psi_m, Ld, Lq, T, envelope, base_speed, max_power, efficiency
    note: str = ""

    @property
    def ok(self) -> bool:
        return math.isfinite(self.err) and abs(self.err) <= self.accept

    @property
    def err_unit(self) -> str:
        return "pt" if self.kind == "efficiency" else "%"


def _pct(a, b) -> float:
    return 100.0 * (a - b) / b if abs(b) > 1e-12 else float("nan")


# ---------------------------------------------------------------------------
# Finding results
# ---------------------------------------------------------------------------

def find_csv(b, runs, name: str):
    """First ``name`` among the motor's result folders (femm_runs/<key>, then older names), or None."""
    runs = Path(runs)
    for d in (b.key,) + tuple(b.run_dirs):
        p = runs / d / name
        if p.exists():
            return p
    return None


def csv_state(design, header) -> str:
    """'ok' (input hash matches), 'stale' (different inputs) or 'unknown' (file made before WP25)."""
    from benchmarks.benchmark_set import input_hash
    from benchmarks.femm.run_femm import header_value
    h = header_value(header, "input hash")
    if h is None:
        return "unknown"
    return "ok" if h == input_hash(design) else "stale"


def _load(design, path, notes: list, what: str):
    from benchmarks.femm.reader import read_csv
    if path is None:
        return None
    header, rows = read_csv(path)
    st = csv_state(design, header)
    if st == "stale":
        notes.append(f"{what}: {path.name} was made from different design inputs (input hash); left out. "
                     "Re-run that stage.")
        return None
    if st == "unknown":
        notes.append(f"{what}: {path.name} predates input hashes (WP25); assumed to match the current design.")
    return rows


# ---------------------------------------------------------------------------
# MTPA stage: spec checks and torque error budget
# ---------------------------------------------------------------------------

def mtpa_checks(design, cmp: dict, known_limit: str = "") -> list:
    """Spec §7.2 checks from ``reader.compare_points`` output."""
    from benchmarks.femm.reader import metric_rows
    out = []
    for (label, f, m, unit, err, acc, ok), (k, _) in zip(metric_rows(cmp["metrics"]), cmp["metrics"].items()):
        kind = "psi_m" if k == "psi_m" else k.split("_")[0]
        at = "id = iq = 0" if kind == "psi_m" else f"MTPA, {float(k.split('_')[1]) * 100:.0f} % Imax"
        q = {"psi_m": "psi_m", "Ld": "Ld apparent", "Lq": "Lq apparent", "T": "Torque"}[kind]
        out.append(Check(q, at, f, m, unit, err, acc, kind, known_limit if not ok else ""))
    return out


def error_budget(cmp: dict, p: int) -> list:
    """Per MTPA fraction: FEMM torque, MEC - FEMM torque and its exact split into the five terms (N m)."""
    pts = cmp["points"]
    z = pts.get("zero")
    out = []
    if z is None:
        return out
    for name, v in sorted(pts.items()):
        if not name.startswith("mtpa_"):
            continue
        f = name[5:]
        q = pts.get(f"q_{f}")
        if q is None:
            continue
        i_d, i_q = v["id"], v["iq"]
        dpsi = z["lambda_d_mec"] - z["lambda_d_femm"]
        dX = (q["lambda_d_mec"] - z["lambda_d_mec"]) - (q["lambda_d_femm"] - z["lambda_d_femm"])
        dD = (v["lambda_d_mec"] - q["lambda_d_mec"]) - (v["lambda_d_femm"] - q["lambda_d_femm"])
        dQ = q["lambda_q_mec"] - q["lambda_q_femm"]
        dDQ = (v["lambda_q_mec"] - q["lambda_q_mec"]) - (v["lambda_q_femm"] - q["lambda_q_femm"])
        k = 1.5 * p
        terms = {"magnet": k * dpsi * i_q, "cross": k * dX * i_q, "d_arm": k * dD * i_q, "q_path": -k * dQ * i_d,
                 "d_on_q": -k * dDQ * i_d}
        out.append({"fraction": float(f), "id": i_d, "iq": i_q, "torque_femm": v["torque_femm"],
                    "torque_mec": v["torque_mec"], "dT": v["torque_mec"] - v["torque_femm"], "terms": terms,
                    "dlambda_mWb": {"magnet": 1e3 * dpsi, "cross": 1e3 * dX, "d_arm": 1e3 * dD, "q_path": 1e3 * dQ,
                                    "d_on_q": 1e3 * dDQ}})
    return out


def dominant_term(budget_row: dict) -> str:
    t = budget_row["terms"]
    return max(t, key=lambda k: abs(t[k]))


# ---------------------------------------------------------------------------
# Envelope stage: spot checks above base speed (D87)
# ---------------------------------------------------------------------------

def corrected_machine(m, dl_d: float, k_q: float):
    """The MEC machine with its flux map corrected by one point's FEMM / MEC difference: lambda_d + dl_d and
    lambda_q x k_q (odd in iq, so the map keeps its symmetry). Same Rs, limits and loss model."""
    import dataclasses
    from fluxpathsim import performance
    fm = dataclasses.replace(m.fm, lambda_d=m.fm.lambda_d + dl_d, lambda_q=m.fm.lambda_q * k_q)
    return performance.PMMachine(fm, m.Rs, m.Vmax, m.Imax, m.loss_model, m.name + " (FEMM-corrected)")


def _correction(v: dict) -> tuple:
    dl = v["lambda_d_femm"] - v["lambda_d_mec"]
    kq = v["lambda_q_femm"] / v["lambda_q_mec"] if abs(v["lambda_q_mec"]) > 1e-12 else 1.0
    return dl, kq


def envelope_analysis(design, rows, parts, mtpa_points=None, known_limit: str = "", machine=None) -> dict:
    """Spot-check comparison at the envelope points and the point-corrected envelope estimates."""
    from fluxpathsim import performance
    from benchmarks.femm.reader import compare_points

    m = machine if machine is not None else performance.machine_model(design)
    cmp = compare_points(design, [r for r in rows if r["stage"] == "envelope"], parts)
    table = []
    for name, v in sorted(cmp["points"].items(), key=lambda kv: float(kv[0].split("_")[1])):
        rpm = float(name.split("_")[1])
        w = m.omega_e(rpm)

        def volt(ld, lq):
            return math.hypot(m.Rs * v["id"] - w * lq, m.Rs * v["iq"] + w * ld)
        Vf, Vm = volt(v["lambda_d_femm"], v["lambda_q_femm"]), volt(v["lambda_d_mec"], v["lambda_q_mec"])
        op_m = m.max_torque(rpm)
        op_c = corrected_machine(m, *_correction(v)).max_torque(rpm)
        T_m = op_m.T_em if op_m is not None else float("nan")
        T_c = op_c.T_em if op_c is not None else float("nan")
        table.append({"point": name, "rpm": rpm, "id": v["id"], "iq": v["iq"], "torque_femm": v["torque_femm"],
                      "torque_mec": v["torque_mec"], "torque_err": v["torque_err_pct"], "V_femm": Vf, "V_mec": Vm,
                      "V_err": _pct(Vm, Vf), "Vmax": m.Vmax, "T_env_mec": T_m, "T_env_est": T_c,
                      "T_env_err": _pct(T_m, T_c), "P_mec": T_m * rpm * math.pi / 30, "P_est": T_c * rpm * math.pi / 30,
                      "dlambda_d_mWb": 1e3 * (v["lambda_d_mec"] - v["lambda_d_femm"]),
                      "lambda_q_err": v["lambda_q_err_pct"]})
    checks = []
    if table:
        errs = np.array([t["T_env_err"] for t in table])
        k = int(np.nanargmax(np.abs(errs))) if np.isfinite(errs).any() else 0
        checks.append(Check("Envelope torque", f"worst of {len(table)} speeds above base ({table[k]['rpm']:.0f} rpm; "
                            "point-corrected estimate)", table[k]["T_env_est"], table[k]["T_env_mec"], "N m",
                            float(errs[k]), ACCEPT["envelope"], "envelope"))
        Pm = max(t["P_mec"] for t in table)
        Pe = max(t["P_est"] for t in table)
        checks.append(Check("Max power", f"over the {len(table)} speeds (point-corrected estimate)", Pe / 1e3, Pm / 1e3,
                            "kW", _pct(Pm, Pe), ACCEPT["max_power"], "max_power"))
    v1 = (mtpa_points or {}).get("mtpa_1")
    if v1 is not None:
        mc = corrected_machine(m, *_correction(v1))
        nb_m, nb_c = float(m.base_speed()), float(mc.base_speed())
        checks.append(Check("Base speed", "MTPA at Imax (point-corrected estimate)", nb_c, nb_m, "rpm", _pct(nb_m, nb_c),
                            ACCEPT["base_speed"], "base_speed"))
        n_r = min(nb_m, nb_c)
        e = {}
        for tag, mm in (("mec", m), ("est", mc)):
            _, i_d, i_q, _ = mm.mtpa(mm.Imax)
            e[tag] = mm.point(i_d, i_q, n_r).efficiency
        checks.append(Check("Efficiency", f"rated point (Imax on MTPA, {n_r:.0f} rpm; point-corrected estimate)",
                            100 * e["est"], 100 * e["mec"], "%", 100 * (e["mec"] - e["est"]), ACCEPT["efficiency"],
                            "efficiency"))
    for c in checks:
        if not c.ok:
            c.note = known_limit
    return {"table": table, "checks": checks}


# ---------------------------------------------------------------------------
# Map stage: FEMM flux map, error pattern, envelope checks
# ---------------------------------------------------------------------------

def femm_flux_map(design, rows, sp):
    """A :class:`fluxpathsim.fluxmap.FluxMap` from FEMM map rows (end-winding term added, as in the comparison),
    mirrored to iq < 0 like the MEC's maps (the positions are symmetric about the d-axis)."""
    from fluxpathsim.fluxmap import FluxMap, FluxMapSettings
    rows = [r for r in rows if r["stage"] == "map"]
    if not rows:
        raise ValueError("No map rows.")
    idx = {}
    for r in rows:
        a, b = (int(x) for x in str(r["point"])[1:].split("_"))
        idx[(a, b, int(r["position"]))] = r
    n_d = max(a for a, _, _ in idx) + 1
    n_q = max(b for _, b, _ in idx) + 1
    n_t = max(t for _, _, t in idx) + 1
    missing = n_d * n_q * n_t - len(idx)
    if missing:
        raise ValueError(f"The FEMM map is incomplete ({missing} of {n_d * n_q * n_t} points missing); resume it.")
    L_end = sp.L_end_H
    ld = np.empty((n_t, n_d, n_q))
    lq = np.empty((n_t, n_d, n_q))
    id_A = np.empty(n_d)
    iq_half = np.empty(n_q)
    pos = np.empty(n_t)
    for (a, b, t), r in idx.items():
        ld[t, a, b] = r["lambda_d_Wb"] + L_end * r["id_A"]
        lq[t, a, b] = r["lambda_q_Wb"] + L_end * r["iq_A"]
        id_A[a], iq_half[b], pos[t] = r["id_A"], r["iq_A"], math.radians(r["theta_r_deg"])

    def full(x, odd=False, per_position=False):
        src = x[::-1] if per_position else x
        neg = src[..., :0:-1]
        return np.concatenate([-neg if odd else neg, x], axis=-1)
    lq_half = lq.mean(axis=0)
    lq_half[:, 0] = 0.0
    iq_A = np.concatenate([-iq_half[:0:-1], iq_half])
    settings = FluxMapSettings(n_id=n_d, n_iq=n_q, n_theta=n_t,
                               current_factor=float(iq_half[-1]) / float(design.operating.Imax_A))
    return FluxMap(id_A, iq_A, full(ld.mean(axis=0)), full(lq_half, odd=True), full(ld, per_position=True),
                   full(lq, odd=True, per_position=True), pos, {}, np.zeros((n_t, n_d, n_q), int),
                   np.zeros((n_t, n_d, n_q)), sp.p, "femm", settings, {"source": "FEMM"})


def map_analysis(design, rows, parts, known_limit: str = "") -> dict:
    """Error pattern over the grid and the envelope checks (FEMM map vs MEC map at the same grid and positions)."""
    from fluxpathsim import performance
    from fluxpathsim.fluxmap import FluxMapSettings, flux_map
    from fluxpathsim.losses import LossModel
    from fluxpathsim.model import derived
    from benchmarks.femm.reader import compare_points

    sp, rp = parts
    fm_f = femm_flux_map(design, rows, sp)
    n_d, n_qf = fm_f.shape
    n_q = n_qf // 2 + 1
    n_t = len(fm_f.positions)
    fm_m = flux_map(design, FluxMapSettings(n_id=n_d, n_iq=n_q, n_theta=n_t,
                                            current_factor=fm_f.settings.current_factor))
    cmp = compare_points(design, rows, parts)
    pts = cmp["points"]
    err_d = np.full((n_d, n_q), np.nan)
    err_q = np.full((n_d, n_q), np.nan)
    psi = max(abs(fm_f.psi_m), 1e-9)
    for name, v in pts.items():
        a, b = (int(x) for x in name[1:].split("_"))
        err_d[a, b] = 1e3 * (v["lambda_d_mec"] - v["lambda_d_femm"])
        err_q[a, b] = 1e3 * (v["lambda_q_mec"] - v["lambda_q_femm"])
    # consistency: the MEC map at these settings against the direct MEC solves (positions and grid must agree)
    mec_d = np.array([[pts[f"g{a:02d}_{b:02d}"]["lambda_d_mec"] for b in range(n_q)] for a in range(n_d)])
    map_dev = float(np.max(np.abs(fm_m.lambda_d[:, -n_q:] - mec_d))) / psi

    def stats(e):
        e = e[np.isfinite(e)]
        return {"rms_mWb": float(np.sqrt(np.mean(e ** 2))) if e.size else float("nan"),
                "max_mWb": float(np.max(np.abs(e))) if e.size else float("nan"),
                "mean_mWb": float(np.mean(e)) if e.size else float("nan")}
    interior = np.zeros((n_d, n_q), bool)
    interior[:-1, 1:] = True
    pattern = {"lambda_d": {"iq = 0 row (d axis, bridges)": stats(err_d[:, 0]),
                            "id = 0 column (cross-coupling)": stats(err_d[-1, :]),
                            "interior": stats(err_d[interior]), "all": stats(err_d)},
               "lambda_q": {"id = 0 column (q path)": stats(err_q[-1, 1:]),
                            "interior (d on q)": stats(err_q[interior]), "all": stats(err_q[:, 1:])}}

    der = derived(design)
    Rs, Vmax, Imax = der.winding.Rs_ohm, performance.v_max(design), float(design.operating.Imax_A)
    lm = LossModel(design, fm_m)
    m_f = performance.PMMachine(fm_f, Rs, Vmax, Imax, lm, design.name + " (FEMM map)")
    m_m = performance.PMMachine(fm_m, Rs, Vmax, Imax, lm, design.name + " (MEC map)")
    n_max = float(design.operating.speed_max_rpm)
    speeds = np.linspace(n_max / N_ENVELOPE_SPEEDS, n_max, N_ENVELOPE_SPEEDS)
    env = {}
    for tag, m in (("femm", m_f), ("mec", m_m)):
        e = performance.envelope(m, rpm=speeds, refine=False)
        full_env = performance.envelope(m, rpm_max=n_max, n=50, refine=True)
        env[tag] = {"T": e._arr("T_em"), "base": float(m.base_speed()), "Pmax": float(full_env.max_power_W),
                    "Pmax_rpm": float(full_env.max_power_rpm), "machine": m}
    errs = np.array([_pct(tm, tf) for tm, tf in zip(env["mec"]["T"], env["femm"]["T"])])
    k_worst = int(np.nanargmax(np.abs(errs))) if np.isfinite(errs).any() else 0
    checks = [Check("Envelope torque", f"worst of {N_ENVELOPE_SPEEDS} speeds ({speeds[k_worst]:.0f} rpm)",
                    float(env["femm"]["T"][k_worst]), float(env["mec"]["T"][k_worst]), "N m",
                    float(errs[k_worst]), ACCEPT["envelope"], "envelope"),
              Check("Base speed", "envelope", env["femm"]["base"], env["mec"]["base"], "rpm",
                    _pct(env["mec"]["base"], env["femm"]["base"]), ACCEPT["base_speed"], "base_speed"),
              Check("Max power", "envelope", env["femm"]["Pmax"] / 1e3, env["mec"]["Pmax"] / 1e3, "kW",
                    _pct(env["mec"]["Pmax"], env["femm"]["Pmax"]), ACCEPT["max_power"], "max_power")]
    n_r = min(env["femm"]["base"], env["mec"]["base"])
    eff = {}
    for tag in ("femm", "mec"):
        m = env[tag]["machine"]
        _, i_d, i_q, _ = m.mtpa(Imax)
        eff[tag] = m.point(i_d, i_q, n_r).efficiency
    checks.append(Check("Efficiency", f"rated point (Imax on MTPA, {n_r:.0f} rpm)", 100 * eff["femm"],
                        100 * eff["mec"], "%", 100 * (eff["mec"] - eff["femm"]), ACCEPT["efficiency"], "efficiency"))
    for c in checks:
        if not c.ok:
            c.note = known_limit
    return {"checks": checks, "speeds": speeds, "T_femm": env["femm"]["T"], "T_mec": env["mec"]["T"],
            "T_err": errs, "err_d": err_d, "err_q": err_q, "id_A": fm_f.id_A, "iq_A": fm_f.iq_A[-n_q:],
            "pattern": pattern, "psi_m_femm": fm_f.psi_m, "map_vs_direct": map_dev, "grid": (n_d, n_q, n_t)}


# ---------------------------------------------------------------------------
# Magnet position in the slot, and branch groups
# ---------------------------------------------------------------------------

def shift_analysis(b, runs, design, cmp_centre, parts) -> list:
    """FEMM psi_m and torque at Imax with the magnets moved to each end of their slots, against centred."""
    from benchmarks.femm.reader import compare_points, read_csv
    out = []
    if cmp_centre is None or float(design.rotor.magnet_fill) >= 1.0:
        return out
    zc, tc = cmp_centre["points"].get("zero"), cmp_centre["points"].get("mtpa_1")
    for s in (-1.0, 1.0):
        p = Path(runs) / f"{b.key}_shift{s:+g}" / "mtpa_zero-mtpa_1.csv"
        if not p.exists():
            continue
        header, rows = read_csv(p)
        if csv_state(design, header) == "stale":
            continue
        c = compare_points(design, rows, parts)["points"]
        z, t = c.get("zero"), c.get("mtpa_1")
        if z is None or t is None or zc is None or tc is None:
            continue
        out.append({"shift": s, "psi_m_femm": z["lambda_d_femm"], "torque_femm": t["torque_femm"],
                    "psi_m_change_pct": _pct(z["lambda_d_femm"], zc["lambda_d_femm"]),
                    "torque_change_pct": _pct(t["torque_femm"], tc["torque_femm"]),
                    "mec_psi_err_pct": _pct(zc["lambda_d_mec"], z["lambda_d_femm"]),
                    "mec_torque_err_pct": _pct(tc["torque_mec"], t["torque_femm"])})
    return out


def branch_analysis(b, runs, design, mtpa_rows, parts, n_theta: int = 5) -> list:
    """Per kept FEMM solution (``ans/mtpa_<point>_pos<k>.ans``; middle position preferred): MEC and FEMM flux
    summed over each branch group, with the MEC's excess (%)."""
    from fluxpathsim.fluxmap import averaging_positions
    from benchmarks.femm import fields as FF
    from benchmarks.femm.model import build_model

    sp, rp = parts
    out = []
    folders = [Path(runs) / d / "ans" for d in (b.key,) + tuple(b.run_dirs)]
    pos = averaging_positions(sp, n_theta)
    r_split = None
    for name in KEPT_POINTS:
        rows = [r for r in mtpa_rows if r["point"] == name] if mtpa_rows else []
        if not rows:
            continue
        cands = [(abs(k - n_theta // 2), k, f / f"mtpa_{name}_pos{k}.ans") for f in folders for k in range(n_theta)]
        cands = sorted(c for c in cands if c[2].exists())
        if not cands:
            continue
        _, k, ans = cands[0]
        row = next((r for r in rows if int(r["position"]) == k), None)
        if row is None:
            continue
        if r_split is None:
            m = build_model(design)
            r_split = 0.5 * (m.r_age_in + m.r_age_out)
        th = float(pos[k])
        try:
            snap = FF.mec_snapshot(design, sp, rp, th, row["id_A"], row["iq_A"], k, n_theta)
            field = FF.Field(FF.read_ans(ans), th, r_split)
            cmp = FF.compare_branches(snap, field, design.materials.kst, design.stator.L_mm)
        except Exception as e:                           # a damaged or foreign .ans: report and go on
            out.append({"point": name, "position": k, "file": ans.name, "error": str(e)})
            continue
        groups = {}
        for prefix, label in BRANCH_GROUPS:
            sel = [r for r in cmp if r["key"].startswith(prefix)]
            if not sel:
                continue
            fm = sum(abs(r["phi_mec_mWb"]) for r in sel)
            ff = sum(abs(r["phi_femm_mWb"]) for r in sel)
            groups[label] = {"n": len(sel), "mec_mWb": fm, "femm_mWb": ff, "excess_pct": _pct(fm, ff),
                             "B_mec_max": max(r["B_mec_T"] for r in sel), "B_femm_max": max(r["B_femm_T"] for r in sel)}
        out.append({"point": name, "position": k, "file": ans.name, "groups": groups})
    return out


# ---------------------------------------------------------------------------
# One motor
# ---------------------------------------------------------------------------

def known_limit_note(b) -> str:
    """Note shown beside a missed check for a known model limit. None at present: D84 (V rotors without a centre
    post) was withdrawn at CP11 after D89 brought the Prius within limits."""
    return ""


def analyse(b, runs, log=print) -> dict:
    from benchmarks.femm.reader import compare_noload, compare_points
    from fluxpathsim.mec import machine

    design = b.design()
    parts = machine.machine_parts(design, saturable=True)
    notes: list = []
    res = {"benchmark": b, "design": design, "notes": notes, "checks": [], "budget": [], "noload": None,
           "map": None, "envelope": None, "shift": [], "branches": [], "stages": []}
    kl = known_limit_note(b)
    rows = _load(design, find_csv(b, runs, "noload.csv"), notes, "noload")
    if rows:
        try:
            res["noload"] = compare_noload(design, rows, parts)
            res["stages"].append("noload")
        except Exception as e:
            notes.append(f"noload: {e}")
    mtpa_rows = _load(design, find_csv(b, runs, "mtpa.csv"), notes, "mtpa")
    cmp = None
    if mtpa_rows:
        cmp = compare_points(design, mtpa_rows, parts)
        res["checks"] += mtpa_checks(design, cmp, kl)
        res["budget"] = error_budget(cmp, parts[0].p)
        res["mtpa_points"] = cmp["points"]
        res["stages"].append("mtpa")
        try:
            res["branches"] = branch_analysis(b, runs, design, mtpa_rows, parts)
        except Exception as e:
            notes.append(f"branch diagnostics: {e}")
    env_rows = _load(design, find_csv(b, runs, "envelope.csv"), notes, "envelope")
    res["envelope"] = None
    if env_rows:
        try:
            res["envelope"] = envelope_analysis(design, env_rows, parts, res.get("mtpa_points"), kl)
            res["stages"].append("envelope")
        except Exception as e:
            notes.append(f"envelope: {e}")
    map_rows = _load(design, find_csv(b, runs, "map.csv"), notes, "map")
    if map_rows:
        try:
            res["map"] = map_analysis(design, map_rows, parts, kl)
            res["checks"] += res["map"]["checks"]
            res["stages"].append("map")
        except ValueError as e:
            notes.append(f"map: {e}")
    if res["envelope"] is not None and res["map"] is None:    # a full map's checks take precedence
        res["checks"] += res["envelope"]["checks"]
    res["shift"] = shift_analysis(b, runs, design, cmp, parts)
    if res["shift"]:
        res["stages"].append("shift")
    if not res["stages"]:
        notes.append("No FEMM results yet.")
    log(f"  {b.key}: stages {', '.join(res['stages']) or 'none'}; "
        f"{sum(c.ok for c in res['checks'])} / {len(res['checks'])} checks pass")
    return res


# ---------------------------------------------------------------------------
# Across the set
# ---------------------------------------------------------------------------

ENVELOPE_KINDS = {"envelope": "worst speed", "base_speed": "envelope", "max_power": "envelope",
                  "efficiency": "rated point"}


def _group(c: Check) -> tuple:
    """Checks compared across motors: MTPA ones by place, envelope ones by kind (their speeds differ)."""
    return (c.kind, ENVELOPE_KINDS.get(c.kind, c.at))


def metric_kinds(results) -> list:
    kinds = []
    for r in results:
        for c in r["checks"]:
            if _group(c) not in kinds:
                kinds.append(_group(c))
    return kinds


def bias_table(results) -> list:
    """Per (metric, place): motors, mean signed error, spread (std), worst, passes."""
    out = []
    for kind, at in metric_kinds(results):
        errs, oks, names = [], [], []
        for r in results:
            for c in r["checks"]:
                if _group(c) == (kind, at) and math.isfinite(c.err):
                    errs.append(c.err)
                    oks.append(c.ok)
                    names.append(r["benchmark"].key)
        if not errs:
            continue
        e = np.array(errs)
        k = int(np.argmax(np.abs(e)))
        out.append({"kind": kind, "at": at, "n": len(e), "mean": float(e.mean()), "std": float(e.std()),
                    "worst": float(e[k]), "worst_motor": names[k], "passes": int(sum(oks))})
    return out


def calibration_check(results, kind: str = "psi_m", at: str = "id = iq = 0") -> dict | None:
    """Spec calibration policy: one global factor c (FEMM = c x MEC) fitted on one half of the set (geometric mean
    of the ratios) and applied to the other half. Reports the held-out errors before and after, both ways round."""
    from benchmarks.benchmark_set import BY_KEY
    vals = {0: [], 1: []}
    for r in results:
        for c in r["checks"]:
            if c.kind == kind and c.at == at and c.mec and c.femm and c.femm * c.mec > 0:
                vals[BY_KEY[r["benchmark"].key].half if r["benchmark"].key in BY_KEY else 0].append(
                    (r["benchmark"].key, c.femm, c.mec))
    if not vals[0] or not vals[1]:
        return None
    out = {"kind": kind, "at": at, "folds": []}
    for fit, test in ((0, 1), (1, 0)):
        c = float(np.exp(np.mean([math.log(f / m) for _, f, m in vals[fit]])))
        before = [_pct(m, f) for _, f, m in vals[test]]
        after = [_pct(c * m, f) for _, f, m in vals[test]]
        out["folds"].append({"fit_on": [k for k, _, _ in vals[fit]], "test_on": [k for k, _, _ in vals[test]],
                             "factor": c, "rms_before": float(np.sqrt(np.mean(np.square(before)))),
                             "rms_after": float(np.sqrt(np.mean(np.square(after))))})
    f = out["folds"]
    out["helps"] = all(x["rms_after"] < x["rms_before"] for x in f)
    out["factor_spread"] = abs(f[0]["factor"] - f[1]["factor"])
    return out


# ---------------------------------------------------------------------------
# Writing
# ---------------------------------------------------------------------------

def _fmt(x, nd=4) -> str:
    return f"{x:.{nd}g}" if isinstance(x, (int, float)) and math.isfinite(x) else "-"


def _err(c: Check) -> str:
    if not math.isfinite(c.err):
        return "-"
    return f"{c.err:+.1f} {'pt' if c.kind == 'efficiency' else '%'}"


def _plots(results, out: Path) -> dict:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    grid_c, ink, muted = "#e6e4df", "#2b2a27", "#6f6d66"
    colors = ["#2f6db3", "#c4572d", "#3b8a4e", "#8a5bb0", "#b38a1f", "#2a8f8f", "#a8435f", "#5c6670"]
    files = {}
    # 1. spec checks: error by metric, one marker set per motor, acceptance bands
    kinds = [(k, a) for k, a in metric_kinds(results)]
    if kinds:
        fig, ax = plt.subplots(figsize=(10, 4.6), layout="constrained")
        x = np.arange(len(kinds))
        for i, (k, a) in enumerate(kinds):
            acc = ACCEPT[k]
            ax.fill_between([i - 0.42, i + 0.42], -acc, acc, color="#efeee9", zorder=0, linewidth=0)
        for j, r in enumerate(results):
            ys = []
            for k, a in kinds:
                c = next((c for c in r["checks"] if _group(c) == (k, a)), None)
                ys.append(c.err if c is not None else np.nan)
            off = (j - (len(results) - 1) / 2) * 0.08
            ax.plot(x + off, ys, "o", ms=6, color=colors[j % len(colors)], label=r["benchmark"].key,
                    markeredgecolor="white", markeredgewidth=0.8, zorder=3)
        ax.axhline(0, color=muted, lw=0.8)
        labels = []
        for k, a in kinds:
            short = {"psi_m": "psi_m", "Ld": "Ld", "Lq": "Lq", "T": "T", "envelope": "envelope T",
                     "base_speed": "base speed", "max_power": "max power", "efficiency": "eff. (pt)"}[k]
            if k in ("Ld", "Lq", "T"):
                short += " " + a.split(", ")[1].replace(" Imax", "")
            labels.append(short)
        ax.set_xticks(x, labels, rotation=40, ha="right", fontsize=8, color=ink)
        ax.set_ylabel("MEC error vs FEMM (%)", color=ink)
        ax.grid(True, axis="y", color=grid_c)
        ax.set_axisbelow(True)
        ax.set_title("Spec §7.2 checks: MEC error by motor (shaded: acceptance)", fontsize=9, loc="left", color=ink)
        ax.legend(frameon=False, fontsize=7, loc="center left", bbox_to_anchor=(1.01, 0.5))
        p = out / "accuracy_checks.png"
        fig.savefig(p, dpi=110)
        plt.close(fig)
        files["checks"] = p.name
    # 2. error budget at Imax per motor (stacked contributions as % of FEMM torque)
    rows = [(r["benchmark"].key, next((b for b in r["budget"] if abs(b["fraction"] - 1) < 1e-9), None))
            for r in results]
    rows = [(k, b) for k, b in rows if b is not None]
    if rows:
        fig, ax = plt.subplots(figsize=(9, 1.4 + 0.45 * len(rows)), layout="constrained")
        y = np.arange(len(rows))
        pos_left = np.zeros(len(rows))                    # running sums: positive terms stack right, negative left
        neg_left = np.zeros(len(rows))
        for t, (term, label) in enumerate(BUDGET_TERMS):
            vals = np.array([100 * b["terms"][term] / b["torque_femm"] for _, b in rows])
            left = np.where(vals >= 0, pos_left, neg_left + vals)
            ax.barh(y, np.abs(vals), left=left, height=0.55, color=colors[t], edgecolor="white", linewidth=1.0,
                    label=label)
            pos_left += np.where(vals >= 0, vals, 0.0)
            neg_left += np.where(vals < 0, vals, 0.0)
        tot = [100 * b["dT"] / b["torque_femm"] for _, b in rows]
        ax.plot(tot, y, "D", color=ink, ms=5, label="total MEC - FEMM", zorder=4)
        ax.axvline(0, color=muted, lw=0.8)
        ax.set_yticks(y, [k for k, _ in rows], fontsize=8)
        ax.set_xlabel("torque error at Imax on MTPA, % of FEMM torque", color=ink)
        ax.grid(True, axis="x", color=grid_c)
        ax.set_axisbelow(True)
        ax.set_title("Where the torque error at Imax comes from", fontsize=9, loc="left", color=ink)
        ax.legend(frameon=False, fontsize=7, loc="center left", bbox_to_anchor=(1.01, 0.5))
        p = out / "accuracy_budget.png"
        fig.savefig(p, dpi=110)
        plt.close(fig)
        files["budget"] = p.name
    # 3. per motor with a map: lambda error heat maps and envelope
    for r in results:
        mp = r["map"]
        if mp is None:
            continue
        key = r["benchmark"].key
        fig, axs = plt.subplots(1, 3, figsize=(13, 3.8), layout="constrained")
        lim = np.nanmax(np.abs(np.concatenate([mp["err_d"].ravel(), mp["err_q"].ravel()])))
        lim = lim if np.isfinite(lim) and lim > 0 else 1.0
        ext = [mp["id_A"][0], mp["id_A"][-1], mp["iq_A"][0], mp["iq_A"][-1]]
        for ax, e, t in ((axs[0], mp["err_d"], "lambda_d"), (axs[1], mp["err_q"], "lambda_q")):
            im = ax.imshow(e.T, origin="lower", extent=ext, aspect="auto", cmap="RdBu_r", vmin=-lim, vmax=lim)
            ax.set_xlabel("id (A peak)")
            ax.set_ylabel("iq (A peak)")
            ax.set_title(f"{t}: MEC - FEMM (mWb)", fontsize=9, loc="left")
            fig.colorbar(im, ax=ax, shrink=0.85)
        ax = axs[2]
        ax.plot(mp["speeds"], mp["T_femm"], "o-", lw=2, ms=5, color=colors[0], label="FEMM map")
        ax.plot(mp["speeds"], mp["T_mec"], "s--", lw=2, ms=5, color=colors[1], label="MEC map")
        ax.set_xlabel("speed (rpm)")
        ax.set_ylabel("max EM torque (N m)")
        ax.grid(True, color=grid_c)
        ax.set_axisbelow(True)
        ax.legend(frameon=False, fontsize=8)
        ax.set_title("Envelope (same performance code on each map)", fontsize=9, loc="left")
        p = out / f"accuracy_map_{key}.png"
        fig.savefig(p, dpi=105)
        plt.close(fig)
        files[f"map_{key}"] = p.name
    return files


def write(benchmarks=None, runs=None, out=None, log=print) -> Path:
    """Analyse the set and write ``accuracy_report.md``, ``accuracy_checks.csv`` and the plots."""
    from benchmarks import benchmark_set as BS

    runs = Path(runs) if runs else ROOT / "femm_runs"
    out = Path(out) if out else runs / "accuracy"
    out.mkdir(parents=True, exist_ok=True)
    bs = list(benchmarks or BS.BENCHMARKS)
    log(f"Accuracy report: {len(bs)} motors, results from {runs}")
    results = [analyse(b, runs, log) for b in bs]
    files = _plots(results, out)

    # CSV of every check
    with (out / "accuracy_checks.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["motor", "quantity", "at", "femm", "mec", "unit", "error", "error_unit", "acceptance", "pass",
                    "note"])
        for r in results:
            for c in r["checks"]:
                w.writerow([r["benchmark"].key, c.quantity, c.at, f"{c.femm:.6g}", f"{c.mec:.6g}", c.unit,
                            f"{c.err:.3f}", c.err_unit, c.accept, int(c.ok), c.note])

    L = [f"# MEC accuracy against FEMM: benchmark set (spec §7.2)", "",
         f"Generated {datetime.datetime.now():%Y-%m-%d %H:%M} from `{runs}`. MEC solved at FEMM's own rotor angles and "
         "currents; FEMM flux linkages include the MEC's end-winding term. Acceptance: psi_m ±10 %, Ld / Lq ±15 %, "
         "torque on MTPA ±10 %, envelope torque ±20 %, base speed and max power ±15 %, efficiency ±3 points.", ""]
    cov = BS.coverage(bs)
    L += ["## Benchmark set", "", "| Motor | Name | Rotor | Winding | Slots / poles | Inputs | FEMM stages | Checks |",
          "|---|---|---|---|---|---|---|---|"]
    for r in results:
        b, d = r["benchmark"], r["design"]
        n_ok, n = sum(c.ok for c in r["checks"]), len(r["checks"])
        L.append(f"| {b.key} | {d.name} | {b.topology}{' + post' if b.post else ''} | {b.winding} | "
                 f"{d.stator.Q} / {d.winding.poles} | {b.provenance} | {', '.join(r['stages']) or '-'} | "
                 f"{f'{n_ok} / {n}' if n else '-'} |")
    L += ["", f"{cov['n']} motors; coverage (>= 6, both rotors, both windings): "
          f"{'met' if cov['ok'] else 'NOT met'}.", ""]

    # across the set
    bias = bias_table(results)
    if bias:
        L += ["## Across the set: bias and spread", "",
              "Mean signed MEC error, spread (standard deviation over motors) and worst case per check. A large mean "
              "with a small spread is a systematic bias (calibration candidate); a large spread is a model error that "
              "depends on the design.", "",
              "| Check | Where | Motors | Mean | Spread | Worst | Pass |", "|---|---|---|---|---|---|---|"]
        for t in bias:
            u = "pt" if t["kind"] == "efficiency" else "%"
            L.append(f"| {t['kind']} | {t['at']} | {t['n']} | {t['mean']:+.1f} {u} | {t['std']:.1f} {u} | "
                     f"{t['worst']:+.1f} {u} ({t['worst_motor']}) | {t['passes']} / {t['n']} |")
        L.append("")
        cal = [c for c in (calibration_check(results, "psi_m", "id = iq = 0"),
                           calibration_check(results, "T", "MTPA, 100 % Imax")) if c]
        if cal:
            L += ["### Calibration-policy check (one global factor, fitted on one half, tested on the other)", "",
                  "| Quantity | Fitted on | Factor (FEMM / MEC) | Tested on | RMS error before | after |",
                  "|---|---|---|---|---|---|"]
            for c in cal:
                for f in c["folds"]:
                    L.append(f"| {c['kind']} ({c['at']}) | {', '.join(f['fit_on'])} | {f['factor']:.4f} | "
                             f"{', '.join(f['test_on'])} | {f['rms_before']:.1f} % | {f['rms_after']:.1f} % |")
            L += ["", "A factor is worth considering only if it helps both ways round and the two fitted factors agree "
                  "(spec §7.2 calibration policy; decision at CP11).", ""]
        if "checks" in files:
            L += [f"![checks]({files['checks']})", ""]
        if "budget" in files:
            L += [f"![budget]({files['budget']})", ""]

    # per motor
    for r in results:
        b, d = r["benchmark"], r["design"]
        L += [f"## {b.key}: {d.name}", ""]
        for n_ in r["notes"]:
            L.append(f"- {n_}")
        if r["notes"]:
            L.append("")
        if r["noload"] is not None:
            c = r["noload"]
            L += [f"No load: psi_1 FEMM {1e3 * c['psi1_femm']:.4g} mWb, MEC {1e3 * c['psi1_mec']:.4g} mWb "
                  f"({c['psi1_err_pct']:+.1f} %); conventions {'OK' if c['conventions_ok'] else 'PROBLEM'} "
                  f"(correlation {c['corr']:.4f}).", ""]
        if r["checks"]:
            L += ["| Check | Where | FEMM | MEC | Unit | MEC error | Acceptance | | Note |",
                  "|---|---|---|---|---|---|---|---|---|"]
            for c in r["checks"]:
                L.append(f"| {c.quantity} | {c.at} | {_fmt(c.femm)} | {_fmt(c.mec)} | {c.unit} | {_err(c)} | "
                         f"±{c.accept:g} {c.err_unit} | {'pass' if c.ok else 'MISS'} | {c.note} |")
            L.append("")
        if r["budget"]:
            L += ["Torque error budget on the MTPA points (N m; the five terms add up to MEC - FEMM; largest in bold):",
                  "", "| Imax fraction | FEMM T | MEC - FEMM | " + " | ".join(lb for _, lb in BUDGET_TERMS) + " |",
                  "|---|---|---|" + "---|" * len(BUDGET_TERMS)]
            for bud in r["budget"]:
                dom = dominant_term(bud)
                cells = [(f"**{bud['terms'][k]:+.3g}**" if k == dom else f"{bud['terms'][k]:+.3g}")
                         for k, _ in BUDGET_TERMS]
                L.append(f"| {bud['fraction']:g} | {bud['torque_femm']:.4g} | {bud['dT']:+.3g} "
                         f"({_pct(bud['torque_mec'], bud['torque_femm']):+.1f} %) | " + " | ".join(cells) + " |")
            L += ["", "Flux-linkage differences behind the terms (MEC - FEMM, mWb): " + "; ".join(
                f"{bud['fraction']:g} Imax: " + ", ".join(f"{lb} {bud['dlambda_mWb'][k]:+.2f}"
                                                         for k, lb in BUDGET_TERMS)
                for bud in r["budget"]), ""]
        ev = r.get("envelope")
        if ev is not None and ev["table"]:
            L += ["Envelope spot checks (FEMM at the MEC's maximum-torque points; same current on both sides; the "
                  "estimate corrects the MEC map by each point's FEMM / MEC difference and repeats the search):", "",
                  "| Speed (rpm) | id / iq (A pk) | Torque FEMM / MEC (N m) | Error | Voltage FEMM / MEC (V pk) | Error | "
                  "Envelope T estimate / MEC (N m) | Error | lambda_d err (mWb) | lambda_q err |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
            for t in ev["table"]:
                L.append(f"| {t['rpm']:.0f} | {t['id']:.4g} / {t['iq']:.4g} | {t['torque_femm']:.4g} / "
                         f"{t['torque_mec']:.4g} | {t['torque_err']:+.1f} % | {t['V_femm']:.4g} / {t['V_mec']:.4g} | "
                         f"{t['V_err']:+.1f} % | {_fmt(t['T_env_est'])} / {_fmt(t['T_env_mec'])} | "
                         f"{t['T_env_err']:+.1f} % | {t['dlambda_d_mWb']:+.2f} | {t['lambda_q_err']:+.1f} % |")
            L += ["", f"Voltage limit {ev['table'][0]['Vmax']:.4g} V peak: a FEMM voltage above the MEC's means the "
                  "real machine runs out of voltage earlier at that speed.", ""]
        mp = r["map"]
        if mp is not None:
            n_d, n_q, n_t = mp["grid"]
            L += [f"Flux map {n_d} x {n_q} x {n_t} positions (MEC map vs direct MEC solves: "
                  f"{100 * mp['map_vs_direct']:.2g} % of psi_m). Error pattern, MEC - FEMM (mWb; psi_m "
                  f"{1e3 * mp['psi_m_femm']:.4g} mWb):", "",
                  "| Quantity | Region | Mean | RMS | Max |", "|---|---|---|---|---|"]
            for q, regs in mp["pattern"].items():
                for reg, s in regs.items():
                    L.append(f"| {q} | {reg} | {s['mean_mWb']:+.3g} | {s['rms_mWb']:.3g} | {s['max_mWb']:.3g} |")
            L += ["", "| Speed (rpm) | " + " | ".join(f"{v:.0f}" for v in mp["speeds"]) + " |",
                  "|---|" + "---|" * len(mp["speeds"]),
                  "| FEMM T (N m) | " + " | ".join(_fmt(v) for v in mp["T_femm"]) + " |",
                  "| MEC T (N m) | " + " | ".join(_fmt(v) for v in mp["T_mec"]) + " |",
                  "| Error | " + " | ".join(f"{v:+.1f} %" if math.isfinite(v) else "-" for v in mp["T_err"]) + " |",
                  ""]
            if f"map_{b.key}" in files:
                L += [f"![map {b.key}]({files['map_' + b.key]})", ""]
        if r["shift"]:
            L += ["Magnet position in its slot (FEMM; the MEC centres the magnet):", "",
                  "| Shift | psi_m FEMM (mWb) | change vs centred | Torque at Imax FEMM (N m) | change vs centred | "
                  "MEC (centred) psi_m error | MEC torque error |", "|---|---|---|---|---|---|---|"]
            for s in r["shift"]:
                L.append(f"| {s['shift']:+g} | {1e3 * s['psi_m_femm']:.4g} | {s['psi_m_change_pct']:+.2f} % | "
                         f"{s['torque_femm']:.4g} | {s['torque_change_pct']:+.2f} % | {s['mec_psi_err_pct']:+.1f} % | "
                         f"{s['mec_torque_err_pct']:+.1f} % |")
            L.append("")
        if r["branches"]:
            L += ["Branch groups (MEC flux summed over each group's branches against FEMM's flux through the same "
                  "cross-sections; rotor cuts are approximate, the network drawing is schematic there):", ""]
            for br in r["branches"]:
                if "error" in br:
                    L.append(f"- {br['point']} position {br['position']}: could not read `{br['file']}` ({br['error']})")
                    continue
                L += [f"{br['point']}, position {br['position']} (`{br['file']}`):", "",
                      "| Group | Branches | MEC (mWb) | FEMM (mWb) | MEC excess | max B MEC / FEMM (T) |",
                      "|---|---|---|---|---|---|"]
                for g, v in br["groups"].items():
                    L.append(f"| {g} | {v['n']} | {v['mec_mWb']:.3g} | {v['femm_mWb']:.3g} | {v['excess_pct']:+.1f} % | "
                             f"{v['B_mec_max']:.2f} / {v['B_femm_max']:.2f} |")
                L.append("")
    md = out / "accuracy_report.md"
    md.write_text("\n".join(L) + "\n", encoding="utf-8")
    return md


def main(argv=None) -> int:
    from benchmarks import benchmark_set as BS
    ap = argparse.ArgumentParser(prog="accuracy_report", description="MEC vs FEMM over the benchmark set (WP25)")
    ap.add_argument("--set", default="all", help="benchmark keys, comma-separated (default all)")
    ap.add_argument("--runs", default=None, help="FEMM results folder (default femm_runs)")
    ap.add_argument("--out", default=None, help="report folder (default <runs>/accuracy)")
    args = ap.parse_args(argv)
    md = write(BS.select(args.set), args.runs, args.out)
    print(f"Report: {md}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
