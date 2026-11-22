"""Read FEMM result CSVs and compare with the MEC at exactly the same rotor angles and currents (WP07).

The MEC side is solved directly (``builder.flux_linkage`` on the saturable network, milliseconds a point), not
interpolated from a map, so differences are model differences. FEMM flux linkages are 2-D; the MEC's end-winding
term L_end i is added to them before comparing (both models then carry the same 3-D estimate).

* :func:`read_csv` — rows as dicts of floats (stage and point names kept as text) plus the ``#`` header lines.
* :func:`compare_noload` — phase flux-linkage waveforms, fundamental psi_1 and the **convention check** (does
  FEMM's waveform match the MEC's, or its mirror image: a rotation-sign error).
* :func:`compare_points` — position-averaged lambda_d, lambda_q and torque per point; apparent Ld / Lq on the
  MTPA points (D59); the spec §7.2 metrics.
* :func:`write_report` — markdown + PNG next to the CSV.
"""

from __future__ import annotations

import csv
import math
from collections import defaultdict
from pathlib import Path

import numpy as np

TEXT_FIELDS = ("stage", "point")


def read_csv(path) -> tuple[list, list]:
    header, rows = [], []
    with Path(path).open(encoding="utf-8") as fh:
        lines = [ln for ln in fh]
    header = [ln[1:].strip() for ln in lines if ln.startswith("#")]
    body = [ln for ln in lines if not ln.startswith("#")]
    for r in csv.DictReader(body):
        rows.append({k: (v if k in TEXT_FIELDS else float(v)) for k, v in r.items()})
    return header, rows


def _mec(design, linear: bool = False):
    """MEC parts matching the FEMM run: saturable (default), or linear steel with linear bridges (--linear)."""
    from fluxpathsim.mec import machine
    if linear:
        return machine.machine_parts(design, saturable=False, bridge_model="linear")
    return machine.machine_parts(design, saturable=True)


def mec_at(design, rows, parts=None) -> list:
    """MEC lambda_d, lambda_q, lambda_abc and torque at each row's rotor angle and currents."""
    from fluxpathsim.mec import builder
    sp, rp = parts or _mec(design)
    out = []
    for r in rows:
        fl = builder.flux_linkage(sp, rp, math.radians(r["theta_r_deg"]), r["id_A"], r["iq_A"])
        out.append({"lambda_d": fl.lambda_d, "lambda_q": fl.lambda_q, "lambda_abc": np.asarray(fl.lambda_abc),
                    "torque": 1.5 * sp.p * (fl.lambda_d * r["iq_A"] - fl.lambda_q * r["id_A"])})
    return out


def _with_end(r, L_end):
    """FEMM 2-D flux linkages plus the end-winding term (dq and abc)."""
    return (r["lambda_d_Wb"] + L_end * r["id_A"], r["lambda_q_Wb"] + L_end * r["iq_A"],
            np.array([r["lambda_a_Wb"] + L_end * r["ia_A"], r["lambda_b_Wb"] + L_end * r["ib_A"],
                      r["lambda_c_Wb"] + L_end * r["ic_A"]]))


def _pct(a, b):
    return 100.0 * (a - b) / b if abs(b) > 1e-12 else float("nan")


def compare_noload(design, rows, parts=None) -> dict:
    sp, rp = parts or _mec(design)
    rows = sorted([r for r in rows if r["stage"] == "noload"], key=lambda r: r["position"])
    if not rows:
        raise ValueError("No no-load rows in this file.")
    mec = mec_at(design, rows, (sp, rp))
    te = np.radians([r["theta_e_deg"] for r in rows])
    fa = np.array([r["lambda_a_Wb"] for r in rows])
    ma = np.array([m["lambda_abc"][0] for m in mec])
    n = len(rows)

    def fund(x):
        c = np.fft.rfft(x) / n
        return 2 * abs(c[1]), float(np.angle(c[1]))
    psi_f, ph_f = fund(fa)
    psi_m, ph_m = fund(ma)
    # rotation-sign check on phase B: phase A is even about the d-axis (position 0), so its mirror image looks the
    # same; with the rotor turning the wrong way FEMM's phase B would follow the MEC's phase C
    fb = np.array([r["lambda_b_Wb"] for r in rows])
    mb = np.array([m["lambda_abc"][1] for m in mec])
    mc = np.array([m["lambda_abc"][2] for m in mec])
    ok_std = np.std(fb) > 0 and np.std(fa) > 0
    corr = float(min(np.corrcoef(fa, ma)[0, 1], np.corrcoef(fb, mb)[0, 1])) if ok_std else float("nan")
    corr_mirror = float(np.corrcoef(fb, mc)[0, 1]) if ok_std else float("nan")
    ld_f = float(np.mean([r["lambda_d_Wb"] for r in rows]))
    lq_f = float(np.mean([r["lambda_q_Wb"] for r in rows]))
    ok = corr > 0.95 and ld_f > 0 and abs(lq_f) < 0.1 * abs(ld_f)
    return {"theta_e_deg": np.degrees(te), "femm_lambda_a": fa, "mec_lambda_a": ma, "psi1_femm": psi_f,
            "psi1_mec": psi_m, "psi1_err_pct": _pct(psi_m, psi_f), "phase_diff_deg": math.degrees(ph_m - ph_f),
            "corr": corr, "corr_mirror": corr_mirror, "lambda_d_femm": ld_f, "lambda_q_femm": lq_f,
            "conventions_ok": bool(ok), "mirror_suspected": bool(corr_mirror > corr + 0.05)}


def compare_points(design, rows, parts=None) -> dict:
    """Position-averaged comparison per point name (stages mtpa, envelope and map)."""
    sp, rp = parts or _mec(design)
    L_end = sp.L_end_H
    rows = [r for r in rows if r["stage"] in ("mtpa", "map", "envelope")]
    mec = mec_at(design, rows, (sp, rp))
    groups = defaultdict(list)
    for r, m in zip(rows, mec):
        groups[r["point"]].append((r, m))
    out = {}
    for name, items in groups.items():
        ld_f = np.mean([_with_end(r, L_end)[0] for r, _ in items])
        lq_f = np.mean([_with_end(r, L_end)[1] for r, _ in items])
        r0 = items[0][0]
        T_f = 1.5 * sp.p * (ld_f * r0["iq_A"] - lq_f * r0["id_A"])
        T_gap = np.mean([r["torque_gap_Nm"] for r, _ in items])
        ld_m = np.mean([m["lambda_d"] for _, m in items])
        lq_m = np.mean([m["lambda_q"] for _, m in items])
        T_m = np.mean([m["torque"] for _, m in items])
        out[name] = {"id": r0["id_A"], "iq": r0["iq_A"], "n_pos": len(items), "lambda_d_femm": ld_f,
                     "lambda_q_femm": lq_f, "lambda_d_mec": ld_m, "lambda_q_mec": lq_m, "torque_femm": T_f,
                     "torque_gap_femm": T_gap, "torque_mec": T_m, "lambda_d_err_pct": _pct(ld_m, ld_f),
                     "lambda_q_err_pct": _pct(lq_m, lq_f), "torque_err_pct": _pct(T_m, T_f)}
    # spec §7.2 metrics on the MTPA stage
    metrics = {}
    if "zero" in out:
        metrics["psi_m"] = (out["zero"]["lambda_d_femm"], out["zero"]["lambda_d_mec"])
    for name, v in out.items():
        if name.startswith("mtpa_"):
            f = name[5:]
            q = out.get(f"q_{f}")
            if q is None or v["id"] == 0:
                continue
            Ld_f = (v["lambda_d_femm"] - q["lambda_d_femm"]) / v["id"]
            Ld_m = (v["lambda_d_mec"] - q["lambda_d_mec"]) / v["id"]
            Lq_f, Lq_m = v["lambda_q_femm"] / v["iq"], v["lambda_q_mec"] / v["iq"]
            metrics[f"Ld_{f}"] = (Ld_f, Ld_m)
            metrics[f"Lq_{f}"] = (Lq_f, Lq_m)
            metrics[f"T_{f}"] = (v["torque_femm"], v["torque_mec"])
    return {"points": out, "metrics": metrics, "L_end_H": L_end}


def _fmt_pct(err, ref) -> str:
    return "-" if not math.isfinite(err) or abs(ref) < 1e-9 else f"{err:+.1f} %"


ACCEPT = {"psi_m": 10.0, "Ld": 15.0, "Lq": 15.0, "T": 10.0}


def metric_rows(metrics) -> list:
    """(name, FEMM, MEC, error %, acceptance %, pass) with display units (mWb, mH, N m)."""
    rows = []
    for k, (f, m) in metrics.items():
        kind = k.split("_")[0]
        scale, unit = {"psi": (1e3, "mWb"), "Ld": (1e3, "mH"), "Lq": (1e3, "mH"), "T": (1.0, "N m")}[kind]
        err = _pct(m, f)
        acc = ACCEPT["psi_m" if kind == "psi" else kind]
        label = {"psi": "psi_m", "Ld": "Ld apparent", "Lq": "Lq apparent", "T": "Torque"}[kind]
        if kind != "psi":
            label += f" on MTPA at {float(k.split('_')[1]) * 100:.0f} % Imax"
        rows.append((label, f * scale, m * scale, unit, err, acc, abs(err) <= acc))
    return rows


def write_report(design, csv_path, out_dir=None) -> Path:
    """Compare every stage found in the CSV with the MEC; write ``<csv stem>_compare.md`` and ``.png``."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    csv_path = Path(csv_path)
    out_dir = Path(out_dir or csv_path.parent)
    header, rows = read_csv(csv_path)
    stages = sorted({r["stage"] for r in rows})
    linear = any(h.replace(" ", "").lower() == "linearsteel:true" for h in header)
    parts = _mec(design, linear)
    lines = [f"# FEMM vs MEC: {design.name} ({csv_path.name})", ""]
    if linear:
        lines += ["Linear steel in both models (mu_r at 1 T; MEC bridges linear too).", ""] + [f"- {h}" for h in header] + [""]
    figs = []
    if "noload" in stages:
        c = compare_noload(design, rows, parts)
        verdict = ("**Conventions OK**: FEMM and MEC waveforms agree in shape and phase." if c["conventions_ok"] else
                   "**Convention problem**: " + ("the FEMM waveform matches the MEC's mirror image: the rotor "
                                                 "turns the wrong way in FEMM." if c["mirror_suspected"] else
                                                 "FEMM and MEC waveforms do not line up; send this file to Claude."))
        lines += ["## No load", "", verdict, "",
                  f"| | FEMM | MEC | MEC error |", "|---|---|---|---|",
                  f"| psi_1 (phase flux-linkage fundamental) | {1e3 * c['psi1_femm']:.4g} mWb | "
                  f"{1e3 * c['psi1_mec']:.4g} mWb | {c['psi1_err_pct']:+.1f} % |",
                  f"| lambda_d mean | {1e3 * c['lambda_d_femm']:.4g} mWb | | |",
                  f"| lambda_q mean | {1e3 * c['lambda_q_femm']:.3g} mWb | | |", "",
                  f"Waveform correlation {c['corr']:.4f} (phase B against the MEC's phase C, a reversed rotation: "
                  f"{c['corr_mirror']:.4f}); fundamental phase "
                  f"difference {c['phase_diff_deg']:+.1f} deg electrical.", ""]
        fig, ax = plt.subplots(figsize=(7, 4), layout="constrained")
        ax.plot(c["theta_e_deg"], 1e3 * c["femm_lambda_a"], "o-", label="FEMM (2-D)")
        ax.plot(c["theta_e_deg"], 1e3 * c["mec_lambda_a"], "s--", label="MEC")
        ax.set_xlabel("electrical angle from d-axis (deg)")
        ax.set_ylabel("phase A flux linkage (mWb)")
        ax.set_title("No-load flux linkage, phase A", fontsize=9, loc="left")
        ax.grid(True, color="#e6e4df")
        ax.legend(frameon=False, fontsize=8)
        figs.append(("noload", fig))
    if "mtpa" in stages or "map" in stages or "envelope" in stages:
        c = compare_points(design, rows, parts)
        if c["metrics"]:
            lines += ["## Acceptance metrics (spec §7.2)", "",
                      "| Quantity | FEMM | MEC | Unit | MEC error | Acceptance | |", "|---|---|---|---|---|---|---|"]
            for label, f, m, unit, err, acc, ok in metric_rows(c["metrics"]):
                lines.append(f"| {label} | {f:.4g} | {m:.4g} | {unit} | {err:+.1f} % | ±{acc:g} % | "
                             f"{'pass' if ok else 'MISS'} |")
            lines.append("")
        pts = c["points"]
        lines += ["## Points (position averaged; FEMM includes the MEC end-winding term "
                  f"{c['L_end_H'] * 1e6:.1f} uH)", "",
                  "| Point | id (A pk) | iq (A pk) | lambda_d FEMM / MEC (mWb) | lambda_q FEMM / MEC (mWb) | "
                  "Torque FEMM / MEC (N m) | Torque error | Gap-integral torque (N m) |",
                  "|---|---|---|---|---|---|---|---|"]
        for name, v in pts.items():
            lines.append(f"| {name} | {v['id']:.4g} | {v['iq']:.4g} | {1e3 * v['lambda_d_femm']:.4g} / "
                         f"{1e3 * v['lambda_d_mec']:.4g} | {1e3 * v['lambda_q_femm']:.4g} / "
                         f"{1e3 * v['lambda_q_mec']:.4g} | {v['torque_femm']:.4g} / {v['torque_mec']:.4g} | "
                         f"{_fmt_pct(v['torque_err_pct'], v['torque_femm'])} | {v['torque_gap_femm']:.4g} |")
        lines.append("")
        mt = sorted((v for k, v in pts.items() if k.startswith("mtpa_")), key=lambda v: math.hypot(v["id"], v["iq"]))
        if mt:
            fig, ax = plt.subplots(figsize=(7, 4), layout="constrained")
            I = [math.hypot(v["id"], v["iq"]) / math.sqrt(2) for v in mt]
            ax.plot(I, [v["torque_femm"] for v in mt], "o-", label="FEMM (2-D + end winding)")
            ax.plot(I, [v["torque_mec"] for v in mt], "s--", label="MEC")
            ax.set_xlabel("current on MTPA (A rms)")
            ax.set_ylabel("torque (N m)")
            ax.set_title("Torque on the MEC's MTPA trajectory (position averaged)", fontsize=9, loc="left")
            ax.grid(True, color="#e6e4df")
            ax.legend(frameon=False, fontsize=8)
            figs.append(("mtpa", fig))
    names = []
    for tag, fig in figs:
        p = out_dir / f"{csv_path.stem}_{tag}.png"
        fig.savefig(p, dpi=110)
        plt.close(fig)
        names.append(p.name)
        lines.append(f"![{tag}]({p.name})")
    md = out_dir / f"{csv_path.stem}_compare.md"
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return md
