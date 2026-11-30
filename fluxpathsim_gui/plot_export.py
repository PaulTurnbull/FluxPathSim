"""Plot export (WP24, spec §6.2: all plots can be zoomed, panned, exported as PNG / SVG and their data copied to the
clipboard). Qt-free.

* :func:`save_figure` writes a Matplotlib figure as PNG (200 dpi), SVG or PDF, chosen by the file suffix.
* ``data_*`` functions give the numbers behind each results plot as CSV text (comma separated, one header row,
  SI or display units named in the header; currents in the dq plane are peak, other currents rms, D69). The Qt
  layer copies the text to the clipboard; it pastes straight into a spreadsheet.
"""

from __future__ import annotations

import csv
import io
import math
from pathlib import Path

import numpy as np

FORMATS = {".png": "PNG image", ".svg": "SVG vector image", ".pdf": "PDF"}
FILE_FILTER = "PNG image (*.png);;SVG vector image (*.svg);;PDF (*.pdf)"


def save_figure(fig, path) -> Path:
    """Save ``fig`` to ``path`` (format from the suffix; no suffix gives PNG). Returns the path written."""
    p = Path(path)
    suffix = p.suffix.lower()
    if suffix not in FORMATS:
        if suffix:
            raise ValueError(f"Plots can be saved as {', '.join(FORMATS)} (not {suffix}).")
        p = p.with_suffix(".png")
        suffix = ".png"
    fig.savefig(p, dpi=200 if suffix == ".png" else None, bbox_inches="tight", facecolor="white")
    return p


def _csv(header, rows, comment: str = "") -> str:
    buf = io.StringIO()
    if comment:
        buf.write(f"# {comment}\n")
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(header)
    for r in rows:
        w.writerow([f"{x:.6g}" if isinstance(x, float) else x for x in r])
    return buf.getvalue()


def data_torque_speed(res) -> str:
    if res is None:
        return ""
    pts = [p for p in res.points if p is not None]
    rows = [(float(p.rpm), float(p.T_shaft), float(p.T_em), float(p.P_shaft / 1e3), float(p.I_rms),
             float(p.gamma_deg), float(p.V_LL_rms), float(p.power_factor), float(100 * p.efficiency),
             float(p.losses.get("total", math.nan)), p.region or "") for p in pts]
    return _csv(["speed_rpm", "shaft_torque_Nm", "em_torque_Nm", "shaft_power_kW", "current_A_rms",
                 "current_angle_deg", "voltage_LL_V_rms", "power_factor", "efficiency_pct", "total_loss_W",
                 "region"], rows, f"{res.design_name}: torque-speed ({res.mode})")


def data_flux_maps(res) -> str:
    if res is None or res.flux_map is None:
        return ""
    fm = res.flux_map
    T = fm.torque_grid()
    rows = []
    for a, i_d in enumerate(fm.id_A):
        for b, i_q in enumerate(fm.iq_A):
            if i_q < 0:
                continue
            rows.append((float(i_d), float(i_q), float(fm.lambda_d[a, b] * 1e3), float(fm.lambda_q[a, b] * 1e3),
                         float(T[a, b])))
    return _csv(["id_A_peak", "iq_A_peak", "lambda_d_mWb", "lambda_q_mWb", "torque_Nm"], rows,
                f"{res.design_name}: flux maps (position averaged)")


def data_losses(res) -> str:
    if res is None or res.efficiency_map is None:
        return ""
    em = res.efficiency_map
    keys = list(em.losses)
    rows = []
    TG = em.T_grid
    for a in range(TG.shape[0]):
        for b, n in enumerate(em.rpm):
            T = TG[a, b]
            e = em.efficiency[a, b]
            if not np.isfinite(e):
                continue
            rows.append((float(n), float(T), float(100 * e), float(em.I[a, b] / math.sqrt(2)),
                         *[float(em.losses[k][a, b]) for k in keys]))
    return _csv(["speed_rpm", "shaft_torque_Nm", "efficiency_pct", "current_A_rms"] + [f"{k}_loss_W" for k in keys],
                rows, f"{res.design_name}: efficiency and loss map (minimum current)")


DATA_FUNCTIONS = {"Torque-speed": data_torque_speed, "Flux maps": data_flux_maps, "Losses": data_losses}
