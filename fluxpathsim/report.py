"""Result export: JSON, CSV and a one-page PDF report (WP20, D64).

* :func:`to_json` — summary scalars, machine block, flags, issues, operating points, envelope boundaries, efficiency
  map (if computed) and the back-EMF; NaN written as null.
* :func:`to_csv` — ``<stem>_points.csv`` (operating points), ``<stem>_summary.csv`` (name, value) and, when computed,
  ``<stem>_efficiency.csv`` (long format: rpm, torque, efficiency, losses).
* :func:`to_pdf` — one A4 landscape page: headline numbers, machine parameters, flags, torque / power vs speed and
  the efficiency map (or flux-map torque contours when no efficiency map was computed).
"""

from __future__ import annotations

import csv
import json
import math
from pathlib import Path

import numpy as np

__all__ = ["to_dict", "to_json", "to_csv", "to_pdf"]

REPORT_FORMAT_VERSION = 1


def _clean(x):
    if isinstance(x, dict):
        return {str(k): _clean(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [_clean(v) for v in x]
    if isinstance(x, np.ndarray):
        return _clean(x.tolist())
    if isinstance(x, (np.floating, float)):
        v = float(x)
        return v if math.isfinite(v) else None
    if isinstance(x, (np.integer,)):
        return int(x)
    return x


def to_dict(res) -> dict:
    """Plain-data form of a :class:`fluxpathsim.results.Results` (JSON-ready)."""
    d = {"report_format_version": REPORT_FORMAT_VERSION, "summary": res.summary(), "machine": res.machine.as_dict(),
         "flags": [{"level": f.level, "code": f.code, "message": f.message, "value": f.value, "limit": f.limit}
                   for f in res.flags],
         "issues": [{"level": i.level, "field": i.field, "message": i.message} for i in res.issues],
         "points": res.points_table(),
         "back_emf": {"rpm": res.back_emf.rpm, "E1_LL_rms_V": res.back_emf.E1_LL_rms_V,
                      "E_LL_rms_V": res.back_emf.E_LL_rms_V, "E_LL_peak_V": res.back_emf.E_LL_peak_V,
                      "psi_1_Wb": res.back_emf.psi_1_Wb,
                      "harmonics": {str(k): v for k, v in res.back_emf.harmonics.items()}},
         "timings_s": res.timings}
    if res.envelope is not None:
        d["envelope"] = {"base_speed_rpm": res.envelope.base_speed_rpm, "boundaries_rpm": res.envelope.boundaries,
                         "max_power_W": res.envelope.max_power_W, "max_power_rpm": res.envelope.max_power_rpm}
    if res.efficiency_map is not None:
        em = res.efficiency_map
        d["efficiency_map"] = {"rpm": em.rpm, "torque_Nm": em.T_grid, "efficiency": em.efficiency,
                               "T_max_Nm": em.T_max, "losses_W": em.losses}
    return _clean(d)


def to_json(res, path) -> Path:
    path = Path(path)
    path.write_text(json.dumps(to_dict(res), indent=1), encoding="utf-8")
    return path


def to_csv(res, path_stem) -> list[Path]:
    """Write the CSV files next to ``path_stem`` (directory + file stem); returns the paths written."""
    stem = Path(path_stem)
    stem.parent.mkdir(parents=True, exist_ok=True)
    out = []
    rows = res.points_table()
    p = stem.with_name(stem.name + "_points.csv")
    with p.open("w", newline="", encoding="utf-8") as f:
        if rows:
            w = csv.DictWriter(f, fieldnames=list(rows[0]))
            w.writeheader()
            w.writerows(rows)
    out.append(p)
    p = stem.with_name(stem.name + "_summary.csv")
    with p.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["name", "value"])
        for k, v in res.summary().items():
            w.writerow([k, v])
    out.append(p)
    if res.efficiency_map is not None:
        em = res.efficiency_map
        p = stem.with_name(stem.name + "_efficiency.csv")
        names = list(em.losses)
        with p.open("w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["rpm", "torque_Nm", "efficiency", "I_A", "region"] + [f"loss_{k}_W" for k in names])
            TG = em.T_grid
            for b, r in enumerate(em.rpm):
                for a in range(TG.shape[0]):
                    T = TG[a, b]
                    if np.isfinite(em.efficiency[a, b]):
                        w.writerow([r, T, em.efficiency[a, b], em.I[a, b], em.region[a, b]]
                                   + [em.losses[k][a, b] for k in names])
        out.append(p)
    return out


def _mass_rows(res) -> list:
    """Two PDF rows with the active-part masses (D104); none for results without masses."""
    ms = getattr(res, "masses", None)
    if ms is None:
        return []
    g = lambda x: f"{x:.3g}" if math.isfinite(x) else "-"
    return [("Mass stator / rotor steel", f"{g(ms.stator_steel_kg)} / {g(ms.rotor_steel_kg)} kg"),
            (f"Mass {ms.conductor} / magnets / total", f"{g(ms.winding_kg)} / {g(ms.magnets_kg)} / "
                                                       f"{g(ms.total_kg)} kg")]


def to_pdf(res, path) -> Path:
    """One-page PDF report (A4 landscape)."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    INK, INK2, GRID, SURF = "#0b0b0b", "#52514e", "#e4e3df", "#ffffff"
    C1, C2 = "#2a78d6", "#eb6834"
    SEQ = ["#cde2fb", "#9ec5f4", "#6da7ec", "#3987e5", "#256abf"]
    path = Path(path)
    fig = plt.figure(figsize=(11.69, 8.27), facecolor=SURF)
    fig.text(0.03, 0.955, res.design_name, fontsize=15, color=INK, weight="bold")
    fig.text(0.03, 0.93, f"IPMSM MEC design aid · {res.machine_type.upper()} machine · mode {res.mode} · "
             f"flux map {res.flux_map.shape[0]} x {res.flux_map.shape[1]} x {res.flux_map.settings.n_theta}",
             fontsize=9, color=INK2)
    s = res.summary()
    pm = res.machine
    r = res.rated

    def block(x, y, title, rows):
        fig.text(x, y, title, fontsize=10, color=INK, weight="bold")
        for k, (a, b) in enumerate(rows):
            fig.text(x, y - 0.024 * (k + 1), a, fontsize=8.5, color=INK2)
            fig.text(x + 0.17, y - 0.024 * (k + 1), b, fontsize=8.5, color=INK)

    eff = (f"{100 * r.efficiency:.1f} %" if math.isfinite(r.efficiency) else "-")
    law = "id = 0" if res.mode == "id0" else "MTPA"           # control law (D127)
    block(0.03, 0.88, f"Rated point ({law} at Imax, base speed)", [
        ("Speed", f"{r.rpm:.0f} rpm"), ("Shaft / EM torque", f"{r.T_shaft:.4g} / {r.T_em:.4g} N m"),
        ("Shaft power", f"{r.P_shaft / 1e3:.4g} kW"), ("Current, angle", f"{r.I_rms:.4g} A rms ({r.I:.4g} A pk), {r.gamma_deg:.1f} deg"),
        ("Voltage", f"{r.V_LL_rms:.4g} V LL rms"), ("Power factor", f"{r.power_factor:.3f}"), ("Efficiency", eff),
        ("Losses Cu / Fe / mech", f"{r.losses['copper']:,.0f} / {r.losses['iron']:,.0f} / {r.losses['mechanical']:,.1f} W")])
    rows = [("Max shaft power", f"{res.max_power_W / 1e3:.4g} kW"
             + (f" at {res.envelope.max_power_rpm:.0f} rpm" if res.envelope is not None else ""))]
    if res.envelope is not None:
        rows.append(("Base speed", f"{res.base_speed_rpm:.0f} rpm"))
        rows += [(f"{k} from", f"{v:.0f} rpm") for k, v in res.envelope.boundaries.items()]
    if res.efficiency_map is not None:
        rows.append(("Peak efficiency", f"{100 * s['peak_efficiency']:.1f} % at {s['peak_efficiency_rpm']:.0f} rpm, "
                                        f"{s['peak_efficiency_T_Nm']:.3g} N m"))
    t = res.typical
    if t is not None:
        rows.append(("Typical point (1/3 I, 1/3 n)", f"{t.T_shaft:.4g} N m at {t.rpm:.0f} rpm, "
                     + (f"{100 * t.efficiency:.1f} %, " if math.isfinite(t.efficiency) else "")
                     + f"{t.losses['total']:,.0f} W loss"))
    rows.append((f"Back-EMF at {res.back_emf.rpm:.0f} rpm", f"{res.back_emf.E_LL_rms_V:.4g} V LL rms "
                                                           f"(fund. {res.back_emf.E1_LL_rms_V:.4g})"))
    block(0.03, 0.66, "Envelope", rows)
    block(0.03, 0.48, "Machine parameters (PM)", [
        ("psi_m / psi_d0(rated)", f"{1e3 * pm.psi_m_Wb:.4g} / {1e3 * pm.psi_d0_Wb:.4g} mWb"),
        ("Ld / Lq apparent (rated)", f"{1e3 * pm.Ld_app_H:.4g} / {1e3 * pm.Lq_app_H:.4g} mH"),
        ("Ldd / Lqq incremental", f"{1e3 * pm.Ldd_H:.4g} / {1e3 * pm.Lqq_H:.4g} mH"),
        ("Saliency Lq/Ld (rated)", f"{pm.saliency:.3g}"), ("Rs", f"{1e3 * pm.Rs_ohm:.4g} mOhm"),
        ("psi_m / Ld (small current)", f"{pm.characteristic_current_A / math.sqrt(2):.4g} A rms")]
        + _mass_rows(res))
    fig.text(0.03, 0.25, "Design flags", fontsize=10, color=INK, weight="bold")
    y = 0.23
    import textwrap
    for f_ in list(res.flags) + [type("I", (), {"level": i.level, "message": f"{i.field}: {i.message}"})()
                                 for i in res.issues]:
        for k, line in enumerate(textwrap.wrap(f"{f_.level.upper()}: {f_.message}", 78)):
            if y < 0.02:
                break
            fig.text(0.03 + (0.012 if k else 0), y, line, fontsize=7.2, color=INK if f_.level == "warning" else INK2)
            y -= 0.018

    def style(ax, title):
        ax.set_title(title, fontsize=9.5, color=INK, loc="left")
        ax.grid(True, color=GRID, lw=0.6)
        for sp_ in ("top", "right"):
            ax.spines[sp_].set_visible(False)
        ax.tick_params(colors=INK2, labelsize=8)

    pts = [p for p in res.points if p is not None]
    rpm = np.array([p.rpm for p in pts])
    ax = fig.add_axes([0.47, 0.57, 0.22, 0.32])
    style(ax, "Torque (N m)")
    ax.plot(rpm, [p.T_em for p in pts], color=C1, lw=1.8, label="EM")
    ax.plot(rpm, [p.T_shaft for p in pts], color=C2, lw=1.8, label="shaft")
    ax.set_xlabel("rpm", fontsize=8, color=INK2)
    ax.set_ylim(bottom=0)
    ax.legend(frameon=False, fontsize=7.5)
    ax = fig.add_axes([0.75, 0.57, 0.22, 0.32])
    style(ax, "Shaft power (kW)")
    ax.plot(rpm, [p.P_shaft / 1e3 for p in pts], color=C1, lw=1.8)
    if res.envelope is not None:
        ax.axvline(res.base_speed_rpm, color=INK2, lw=0.8, ls="--")
    ax.set_xlabel("rpm", fontsize=8, color=INK2)
    ax.set_ylim(bottom=0)
    ax = fig.add_axes([0.47, 0.08, 0.50, 0.38])
    cmap = matplotlib.colors.LinearSegmentedColormap.from_list("b", SEQ)
    if res.efficiency_map is not None:
        em = res.efficiency_map
        E = 100 * em.efficiency
        lv = [x for x in (50, 60, 70, 80, 85, 88, 90, 91, 92, 93, 94, 95, 96, 97) if np.nanmin(E) < x < np.nanmax(E)]
        style(ax, "Efficiency (%) over shaft torque and speed, minimum current")
        X = np.broadcast_to(em.rpm[None, :], E.shape)
        ax.contourf(X, em.T_grid, E, levels=[np.nanmin(E)] + lv + [np.nanmax(E) + 1e-9], cmap=cmap)
        cs = ax.contour(X, em.T_grid, E, levels=lv, colors=INK2, linewidths=0.5)
        ax.clabel(cs, fontsize=6.5, fmt="%g", colors=INK)
        ax.plot(rpm, [p.T_shaft for p in pts], color=INK, lw=1.2)
        ax.set_xlabel("rpm", fontsize=8, color=INK2)
        ax.set_ylabel("N m", fontsize=8, color=INK2)
        ax.grid(False)
    else:
        fm = res.flux_map
        I = res.info.get("Imax_A", fm.i_grid_A)
        Id, Iq = np.meshgrid(np.linspace(fm.id_A[0], 0, 80), np.linspace(0, fm.iq_A[-1], 80), indexing="ij")
        style(ax, "Torque contours on the flux map (N m), Imax circle")
        cs = ax.contour(Id, Iq, fm.torque(Id, Iq), levels=10, cmap=cmap)
        ax.clabel(cs, fontsize=6.5, fmt="%.3g", colors=INK)
        th = np.linspace(math.pi / 2, math.pi, 50)
        ax.plot(I * np.cos(th), I * np.sin(th), color=INK2, lw=0.8, ls="--")
        ax.set_xlabel("id (A peak)", fontsize=8, color=INK2)
        ax.set_ylabel("iq (A peak)", fontsize=8, color=INK2)
        ax.set_aspect("equal", adjustable="box")
    fig.savefig(path, format="pdf", facecolor=SURF)
    plt.close(fig)
    return path
