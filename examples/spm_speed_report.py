"""WP36b review artifacts (D127): surface-magnet speed on Ref-S.

1. rotor cells per magnet (3 / 5 / 7 / 9) against the CP-F FEMM points (``femm_runs/ref_s_servo/mtpa.csv``, D126);
2. run time and results: D125 (9 cells, 21 x 21 x 5) against WP36b (5 cells, 5 x 7 x 5), MTPA and id = 0;
3. id = 0 against MTPA control on Ref-S: envelope, base speed, power, efficiency (figure).

    python examples/spm_speed_report.py  [mtpa.csv]  [output folder]
"""

import math
import sys
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from benchmarks.femm import reader as R          # noqa: E402
from fluxpathsim import api                          # noqa: E402
from fluxpathsim import performance as perf          # noqa: E402
from fluxpathsim.fluxmap import FluxMapSettings      # noqa: E402
from fluxpathsim.mec.machine import machine_parts    # noqa: E402
from fluxpathsim.model import MotorDesign            # noqa: E402

BANDS = {"psi": 5.0, "Ld": 16.0, "Lq": 13.0, "T": 8.0}


def ctl(d, control):
    return d.model_copy(update={"operating": d.operating.model_copy(update={"control": control})})


def cells_vs_femm(d, csv_path, lines):
    lines += ["## 1. Rotor cells against the CP-F FEMM points", ""]
    if not Path(csv_path).exists():
        lines += [f"`{csv_path}` not found: run CP-F (D126) first.", ""]
        return
    _, rows = R.read_csv(csv_path)
    rows = [r for r in rows if r["stage"] == "mtpa"]
    res = {}
    for n in (3, 5, 7, 9):
        c = R.compare_points(d, rows, machine_parts(d, n_cap=n))
        res[n] = c["metrics"]
    lines += ["FEMM: gap-half mesh, 3 positions, the MEC's D125 MTPA currents. MEC error per magnet-cell count; "
              "✗ outside the CP11 band.", "",
              "| Quantity | FEMM | 3 cells | **5 cells (WP36b)** | 7 cells | 9 cells (D125) | Band |", "|---|---|---|---|---|---|---|"]
    label = {"psi": "psi_m (mWb)", "Ld": "Ld apparent (mH)", "Lq": "Lq apparent (mH)", "T": "Torque (N m)"}
    scale = {"psi": 1e3, "Ld": 1e3, "Lq": 1e3, "T": 1.0}
    for k, (fe, _) in res[9].items():
        kind, _, f = k.partition("_")
        name = label[kind] + (f" at {float(f) * 100:.0f} % Imax" if kind != "psi" else "")
        cells = []
        for n in (3, 5, 7, 9):
            e = 100 * (res[n][k][1] / fe - 1)
            cells.append(f"{e:+.1f} %" + (" ✗" if abs(e) > BANDS[kind] else ""))
        lines.append(f"| {name} | {fe * scale[kind]:.4g} | " + " | ".join(cells) + f" | ±{BANDS[kind]:g} % |")
    lines += ["", "psi_m and torque do not depend on the cell count; more cells lower both inductances, and 5 cells "
              "is closest to FEMM overall (D126).", ""]


def timing(d, lines):
    lines += ["## 2. Run time and results (whole `api.run`, no cache)", "",
              "| Case | Rotor nodes | Map solves | Map (s) | Run (s) | psi_m (mWb) | Rated T (N m) | Base speed (rpm) | "
              "Max power (kW) |", "|---|---|---|---|---|---|---|---|---|"]
    cases = [("D125: 9 cells, 21 x 21 x 5, MTPA", d, api.RunOptions(cache=False, map_settings=FluxMapSettings(),
                                                                      rotor_kw={"n_cap": 9})),
             ("WP36b: 5 cells, 5 x 7 x 5, MTPA (Ref-S default)", d, api.RunOptions(cache=False)),
             ("WP36b: 5 cells, 5 x 7 x 5, id = 0", ctl(d, "id0"), api.RunOptions(cache=False)),
             ("5 cells, 21 x 21 x 5, id = 0 (fine map)", ctl(d, "id0"), api.RunOptions(cache=False,
                                                                                     map_settings=FluxMapSettings()))]
    out = {}
    for name, dd, opt in cases:
        t = time.perf_counter()
        r = api.run(dd, opt)
        el = time.perf_counter() - t
        nodes = len(machine_parts(dd, **opt.rotor_kw)[1].net.nodes)
        out[name] = r
        lines.append(f"| {name} | {nodes} | {r.flux_map.iterations.size} | {r.timings['flux_map_s']:.2f} | {el:.2f} | "
                     f"{r.machine.psi_m_Wb * 1e3:.2f} | {r.rated.T_em:.3f} | {r.base_speed_rpm:.0f} | "
                     f"{r.envelope.max_power_W / 1e3:.3f} |")
    lines += ["", "Times from Claude's workspace (Paul's PC: D125 run 24.7 s). The rest of a run is the no-load waveform "
              "and field checks (about 0.5 s) and the envelope (about 0.2 s); unchanged (Q3, D126).", ""]
    return out


def control_compare(d, out_dir, lines):
    mt = perf.machine_model(d, cache=False)
    z = perf.machine_model(ctl(d, "id0"), cache=False)
    nmax = d.operating.speed_max_rpm
    rpm = np.linspace(0, nmax, 41)
    env = {k: [m.max_torque(float(n)) for n in rpm] for k, m in (("MTPA", mt), ("id = 0", z))}
    lines += ["## 3. id = 0 against MTPA control on Ref-S (5 x 7 x 5 map)", "",
              "| Speed (rpm) | MTPA: T (N m), id (A), region | id = 0: T (N m), id (A), region |", "|---|---|---|"]
    for n in (1000, 3000, 3700, 4000):
        a, b = mt.max_torque(float(n)), z.max_torque(float(n))
        lines.append(f"| {n} | {a.T_shaft:.3f}, {a.i_d:.2f}, {a.region} | {b.T_shaft:.3f}, {b.i_d:.2f}, {b.region} |")
    lines += ["", f"Base speed: MTPA {mt.base_speed():.0f} rpm, id = 0 {z.base_speed():.0f} rpm (MTPA's small -id, "
              f"{mt.mtpa(mt.Imax)[1]:.2f} A, lowers the voltage). Above base speed both add -id to hold the voltage; "
              "an id = 0 drive adds just enough (the smallest current angle on the current limit), D127. Just above "
              "its base speed the id = 0 torque rises a little: Ref-S has some saliency at Imax (apparent Lq / Ld "
              "about 1.13 in FEMM, 1.2-1.3 in the MEC), so the added -id brings reluctance torque until the current "
              "angle reaches the MTPA angle; from there both controls give the same envelope.", "",
              "| Efficiency (%) at | MTPA | id = 0 |", "|---|---|---|"]
    Tq = float(z.law(z.Imax)[3])
    for n in (1000.0, 3000.0, nmax):
        for f in (0.25, 0.75):
            a, b = mt.torque_request(f * Tq, n), z.torque_request(f * Tq, n)
            ea = f"{100 * a.efficiency:.2f}" if a else "-"
            eb = f"{100 * b.efficiency:.2f}" if b else "-"
            lines.append(f"| {f * Tq:.2f} N m, {n:.0f} rpm | {ea} | {eb} |")
    fig, (ax1, ax2) = plt.subplots(2, 1, figsize=(8, 7), sharex=True)
    for k, pts in env.items():
        T = np.array([p.T_shaft if p else np.nan for p in pts])
        ax1.plot(rpm, T, lw=2, label=k)
        ax2.plot(rpm, T * rpm * math.pi / 30 / 1e3, lw=2, label=k)
    ax1.set_ylabel("shaft torque (N m)")
    ax2.set_ylabel("shaft power (kW)")
    ax2.set_xlabel("speed (rpm)")
    ax1.set_title("Ref-S envelope: MTPA and id = 0 control (WP36b, 5 cells, 5 x 7 x 5 map)")
    for ax in (ax1, ax2):
        ax.grid(alpha=0.3)
        ax.legend()
    fig.tight_layout()
    fig.savefig(out_dir / "spm_speed_ref_s.png", dpi=110)
    plt.close(fig)
    lines += ["", "![envelope](spm_speed_ref_s.png)", ""]


def main(csv_path, out_dir: Path):
    out_dir.mkdir(parents=True, exist_ok=True)
    d = MotorDesign.load(ROOT / "benchmarks" / "ref_s_servo.ipm.json")
    lines = ["# Ref-S surface-magnet speed (WP36b, D127)", "",
             "Three changes after CP-F (D126): at least 5 magnet cells per pole (was 9), a 5 x 7 x 5 flux map for "
             "surface magnets (was 21 x 21 x 5 + the id > 0 row), and control mode \"id0\" (id = 0 below base speed, "
             "field weakening above) as an option. Ref-S stays on MTPA (Q1).", ""]
    cells_vs_femm(d, csv_path, lines)
    timing(d, lines)
    control_compare(d, out_dir, lines)
    lines += ["Map size: `tests/test_wp36b_spm_speed.py::test_small_map_refinement_gate` (5 x 7 x 5 against 21 x 21 x 5 "
              "at 1 x and 3 x Imax) and `examples/spm_map_size.py`.", ""]
    (out_dir / "spm_speed_report.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    csv_arg = sys.argv[1] if len(sys.argv) > 1 else str(ROOT / "femm_runs" / "ref_s_servo" / "mtpa.csv")
    main(csv_arg, Path(sys.argv[2]) if len(sys.argv) > 2 else ROOT / "docs")
