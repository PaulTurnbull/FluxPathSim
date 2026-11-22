"""FEMM mesh settings: the settings moved to :mod:`fluxpathsim.femm.mesh` in WP29 (re-exported here); the mesh-study
report helpers stay here (they read the benchmark CSVs)."""

from __future__ import annotations

from fluxpathsim.femm.mesh import (DEFAULT_MESH, DEFAULT_PRESET, MESH_SETTINGS, PRESETS, MeshSetting,  # noqa: F401
                               names,
                               get)


def mesh_rows(csv_path) -> list:
    """Per setting: nodes, solve time, lambda_d / lambda_q / torque at both points and their differences from
    ``baseline`` (%)."""
    import math
    from benchmarks.femm.reader import read_csv

    _, rows = read_csv(csv_path)
    by = {}
    for r in rows:
        name, pt = str(r["point"]).split("/", 1)
        by.setdefault(name, {})[pt] = r
    base = by.get("baseline", {})

    def pct(a, b):
        return 100.0 * (a - b) / b if b and abs(b) > 1e-12 else float("nan")
    out = []
    for name, pts in by.items():
        z, t = pts.get("zero"), pts.get("mtpa_1")
        rec = {"setting": name, "nodes": int(max((p.get("nodes", 0) or 0) for p in pts.values())),
               "solve_s": float(sum(p["solve_s"] for p in pts.values()) / len(pts))}
        if z is not None and t is not None:
            rec.update({"psi_m_Wb": z["lambda_d_Wb"], "lambda_d_Wb": t["lambda_d_Wb"], "lambda_q_Wb": t["lambda_q_Wb"],
                        "torque_Nm": t["torque_dq_Nm"]})
            bz, bt = base.get("zero"), base.get("mtpa_1")
            if bz is not None and bt is not None:
                rec.update({"d_psi_m_pct": pct(z["lambda_d_Wb"], bz["lambda_d_Wb"]),
                            "d_lambda_d_pct": pct(t["lambda_d_Wb"], bt["lambda_d_Wb"]),
                            "d_lambda_q_pct": pct(t["lambda_q_Wb"], bt["lambda_q_Wb"]),
                            "d_torque_pct": pct(t["torque_dq_Nm"], bt["torque_dq_Nm"])})
                bs = float(sum(p["solve_s"] for p in base.values()) / len(base))
                rec["speedup"] = bs / rec["solve_s"] if rec["solve_s"] > 0 else math.nan
        out.append(rec)
    return out


def write_mesh_report(design, csv_path, out_dir=None, tol_pct: float = 1.0):
    """Markdown table of the mesh study; settings whose four quantities are within ``tol_pct`` of baseline are
    marked usable, and the fastest usable one is suggested."""
    import math
    from pathlib import Path

    csv_path = Path(csv_path)
    out_dir = Path(out_dir or csv_path.parent)
    rows = mesh_rows(csv_path)
    lines = [f"# FEMM mesh study: {design.name}", "",
             "Two points at the middle averaging position: no load (psi_m) and the MEC's MTPA point at Imax. "
             f"Differences from `baseline` (the WP07 mesh); usable = all four within ±{tol_pct:g} %.", "",
             "| Setting | Mesh | Nodes | Solve (s) | Speed-up | psi_m | lambda_d | lambda_q | Torque | |",
             "|---|---|---|---|---|---|---|---|---|---|"]
    best = None
    for r in rows:
        diffs = [r.get(k, math.nan) for k in ("d_psi_m_pct", "d_lambda_d_pct", "d_lambda_q_pct", "d_torque_pct")]
        usable = all(math.isfinite(d) and abs(d) <= tol_pct for d in diffs)
        if usable and (best is None or r["solve_s"] < best["solve_s"]):
            best = r

        def f(d):
            return f"{d:+.2f} %" if math.isfinite(d) else "-"
        lines.append(f"| {r['setting']} | {get(r['setting']).describe()} | {r['nodes']:,} | {r['solve_s']:.1f} | "
                     f"{r.get('speedup', math.nan):.1f} x | " + " | ".join(f(d) for d in diffs) +
                     f" | {'usable' if usable else ''} |")
    lines.append("")
    if best is not None:
        lines.append(f"**Suggested for the batch runs: `{best['setting']}`** "
                     f"({best['solve_s']:.0f} s a solve, {best.get('speedup', 1.0):.1f} x faster than baseline).")
    md = out_dir / "mesh_compare.md"
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return md
