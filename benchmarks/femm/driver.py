"""Draw a :class:`benchmarks.femm.model.FemmModel` in FEMM 4.2 and solve point lists (WP07).

Everything goes through a ``femm`` module object: ``pyfemm`` on Paul's machine (``import femm``), or
:mod:`benchmarks.femm.fake` here. Only documented pyfemm functions of FEMM 4.2 are used.

CSV format (one row per solve; ``#`` comment lines at the top give the design, model and settings):

    stage, point, position, theta_r_deg, theta_e_deg, id_A, iq_A, ia_A, ib_A, ic_A,
    lambda_a_Wb, lambda_b_Wb, lambda_c_Wb, lambda_d_Wb, lambda_q_Wb, torque_dq_Nm, torque_gap_Nm, solve_s, nodes

(``nodes``, FEMM's mesh node count, from WP25; older files lack it.)

Currents are peak (amplitude-invariant Park, as the MEC); flux linkages are per phase from the 2-D model only
(no end-winding term; the reader adds the MEC's L_end when comparing). ``theta_r`` is the MEC's mechanical rotor
angle; ``torque_dq`` = 3/2 p (lambda_d iq - lambda_q id); ``torque_gap`` is FEMM's air-gap integral (Arkkio,
sign by FEMM's counter-clockwise convention).
"""

from __future__ import annotations

import csv
import math
import time
from pathlib import Path
from typing import Callable, Optional

import numpy as np

from .model import FemmModel, femm_rotor_angle

CSV_FIELDS = ["stage", "point", "position", "theta_r_deg", "theta_e_deg", "id_A", "iq_A", "ia_A", "ib_A", "ic_A",
              "lambda_a_Wb", "lambda_b_Wb", "lambda_c_Wb", "lambda_d_Wb", "lambda_q_Wb", "torque_dq_Nm",
              "torque_gap_Nm", "solve_s", "nodes"]
BDRY_PERIODIC_AIR_GAP = 6        # FEMM boundary format "periodic air gap" (full machine)
AGE_INNER_ANGLE = 10             # mi_modifyboundprop property number of the AGE inner angle


def draw(femm, m: FemmModel, path, precision: float = 1e-8, min_angle: float = 30.0) -> Path:
    """Create a new FEMM magnetics document holding the model and save it to ``path`` (.fem)."""
    femm.newdocument(0)
    femm.mi_probdef(0, "millimeters", "planar", precision, m.depth_mm, min_angle)
    if m.smartmesh is not None and hasattr(femm, "mi_smartmesh"):
        femm.mi_smartmesh(int(m.smartmesh))
    for mat in m.materials.values():
        nonlinear = bool(mat.bh)
        femm.mi_addmaterial(mat.name, mat.mu_x, mat.mu_y, mat.Hc, 0, 58.0 if mat.name == "Copper" else 0,
                            mat.lam_d, 0, mat.lam_fill, 0, 0, 0, 0, 0)
        if nonlinear:
            for b, h in mat.bh:
                femm.mi_addbhpoint(mat.name, b, h)
    for c in m.circuits:
        femm.mi_addcircprop(c, 0, 1)                         # series circuits
    femm.mi_addboundprop("A0", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)
    femm.mi_addboundprop("AGE", 0, 0, 0, 0, 0, 0, 0, 0, BDRY_PERIODIC_AIR_GAP, 0, 0)

    for x, y in m.nodes:
        femm.mi_addnode(x, y)
    for a, b, grp in m.segments:
        (xa, ya), (xb, yb) = m.nodes[a], m.nodes[b]
        femm.mi_addsegment(xa, ya, xb, yb)
        if grp:
            femm.mi_selectsegment(0.5 * (xa + xb), 0.5 * (ya + yb))
            femm.mi_setsegmentprop("", 0, 1, 0, grp)
            femm.mi_clearselected()
    for arc in m.arcs:
        (xa, ya), (xb, yb) = m.nodes[arc.a], m.nodes[arc.b]
        femm.mi_addarc(xa, ya, xb, yb, arc.angle_deg, arc.maxseg_deg)
        r = math.hypot(xa, ya)
        tm = math.atan2(ya, xa) + 0.5 * math.radians(arc.angle_deg)
        femm.mi_selectarcsegment(r * math.cos(tm), r * math.sin(tm))
        femm.mi_setarcsegmentprop(arc.maxseg_deg, arc.boundary, 0, arc.group)
        femm.mi_clearselected()
    for lb in m.labels:
        femm.mi_addblocklabel(lb.x, lb.y)
        femm.mi_selectlabel(lb.x, lb.y)
        automesh = 0 if lb.meshsize > 0 else 1
        femm.mi_setblockprop(lb.material, automesh, lb.meshsize, lb.circuit, lb.magdir, lb.group, lb.turns)
        femm.mi_clearselected()
    femm.mi_zoomnatural()
    path = Path(path).resolve()
    femm.mi_saveas(str(path))
    return path


def solve_point(femm, m: FemmModel, theta_r: float, i_abc, p: int) -> dict:
    """Set the rotor angle and phase currents, solve, and read flux linkages and torque."""
    femm.mi_modifyboundprop("AGE", AGE_INNER_ANGLE, femm_rotor_angle(theta_r))
    for c, i in zip(m.circuits, i_abc):
        femm.mi_modifycircprop(c, 1, float(i) / m.parallel_paths)
    t0 = time.perf_counter()
    femm.mi_analyze(1)
    femm.mi_loadsolution()
    lam = []
    for c in m.circuits:
        props = femm.mo_getcircuitproperties(c)
        lam.append(float(np.real(props[2])) / m.parallel_paths)
    # FEMM gives the torque counter-clockwise positive; the MEC's rotor turns clockwise (femm_rotor_angle), so
    # the motoring torque in the MEC's sense is the negative (first Prius run: -416.6 vs +417.1 N m from lambda)
    T_gap = -float(np.real(femm.mo_gapintegral("AGE", 0)))
    nodes = int(femm.mo_numnodes()) if hasattr(femm, "mo_numnodes") else 0
    femm.mo_close()
    return {"lambda_abc": lam, "torque_gap": T_gap, "solve_s": time.perf_counter() - t0, "nodes": nodes}


def run_points(femm, m: FemmModel, sp, points: list, csv_path, stage: str, header: Optional[list] = None,
               progress: Optional[Callable[[int, int, dict], None]] = None, append: bool = False,
               keep_ans=None, fem_path=None, keep_points=None) -> Path:
    """Solve ``points`` (dicts with point, position, theta_r, id, iq) and write / append CSV rows.
    ``sp`` is the MEC stator part (phase-A axis and pole pairs for the Park transform). With ``keep_ans`` (a folder)
    and ``fem_path``, FEMM's solution of every point is kept as ``<stage>_<point>_pos<position>.ans`` (FEMM
    overwrites ``<model>.ans`` on each solve); ``keep_points`` (a set of ``"<point>@<position>"``) keeps only those."""
    import shutil
    from fluxpathsim.mec.builder import park, park_currents

    path = Path(csv_path)
    new = not (append and path.exists())
    with path.open("a" if not new else "w", newline="", encoding="utf-8") as fh:
        if new:
            for line in header or []:
                fh.write(f"# {line}\n")
        w = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        if new:
            w.writeheader()
        for k, pt in enumerate(points):
            th = float(pt["theta_r"])
            te = sp.p * (th - sp.phi_A)
            i_abc = park_currents(pt["id"], pt["iq"], te)
            r = solve_point(femm, m, th, i_abc, sp.p)
            ld, lq = park(np.asarray(r["lambda_abc"]), te)
            row = {"stage": stage, "point": pt.get("point", k), "position": pt.get("position", 0),
                   "theta_r_deg": math.degrees(th), "theta_e_deg": math.degrees(te), "id_A": pt["id"],
                   "iq_A": pt["iq"], "ia_A": i_abc[0], "ib_A": i_abc[1], "ic_A": i_abc[2],
                   "lambda_a_Wb": r["lambda_abc"][0], "lambda_b_Wb": r["lambda_abc"][1],
                   "lambda_c_Wb": r["lambda_abc"][2], "lambda_d_Wb": ld, "lambda_q_Wb": lq,
                   "torque_dq_Nm": 1.5 * sp.p * (ld * pt["iq"] - lq * pt["id"]), "torque_gap_Nm": r["torque_gap"],
                   "solve_s": r["solve_s"], "nodes": r.get("nodes", 0)}
            w.writerow({k2: (f"{v:.9g}" if isinstance(v, float) else v) for k2, v in row.items()})
            fh.flush()
            if keep_ans is not None and fem_path is not None and (keep_points is None or
                                                                  f"{row['point']}@{row['position']}" in keep_points):
                ans = Path(fem_path).with_suffix(".ans")
                if ans.exists():
                    Path(keep_ans).mkdir(parents=True, exist_ok=True)
                    shutil.copyfile(ans, Path(keep_ans) / f"{stage}_{row['point']}_pos{row['position']}.ans")
            if progress:
                progress(k + 1, len(points), row)
    return path


# ---------------------------------------------------------------------------
# Set-up check: a C-core with a closed-form inductance
# ---------------------------------------------------------------------------

def check_setup(femm, folder) -> dict:
    """Draw and solve a small C-core (gapped square core, 100 turns, 1 A) and compare its inductance with
    mu0 N^2 A / g. Proves that pyfemm drives FEMM, solves, and that circuit results can be read."""
    femm.newdocument(0)
    depth, g, w_core, N = 20.0, 1.0, 10.0, 100
    femm.mi_probdef(0, "millimeters", "planar", 1e-8, depth, 30)
    femm.mi_addmaterial("Air", 1, 1, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0)
    femm.mi_addmaterial("Core", 5000, 5000, 0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0)
    femm.mi_addmaterial("Copper", 1, 1, 0, 0, 58, 0, 0, 1, 0, 0, 0, 0, 0)
    femm.mi_addcircprop("coil", 1, 1)
    femm.mi_addboundprop("A0", 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0)

    def rect(x0, y0, x1, y1):
        # all four corners first: FEMM's mi_addsegment joins the existing nodes nearest its end points
        corners = [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]
        for x, y in corners:
            femm.mi_addnode(x, y)
        for k in range(4):
            (xa, ya), (xb, yb) = corners[k], corners[(k + 1) % 4]
            femm.mi_addsegment(xa, ya, xb, yb)
    # core: outer 50 x 50, window 30 x 30, coil round the left leg, gap g in the right leg at mid height (the gap
    # opens to the outside air; the segment at x = 40 separates it from the window)
    outer = [(0, 0), (50, 0), (50, 25 - g / 2), (40, 25 - g / 2), (40, 10), (10, 10), (10, 40), (40, 40),
             (40, 25 + g / 2), (50, 25 + g / 2), (50, 50), (0, 50)]
    for i, (x, y) in enumerate(outer):
        femm.mi_addnode(x, y)
    for i in range(len(outer)):
        (xa, ya), (xb, yb) = outer[i], outer[(i + 1) % len(outer)]
        femm.mi_addsegment(xa, ya, xb, yb)
    femm.mi_addsegment(40, 25 - g / 2, 40, 25 + g / 2)
    rect(12, 12, 18, 38)                                     # coil sides in the window
    rect(-18, 12, -12, 38)
    rect(-60, -60, 110, 110)                                 # outer boundary, A = 0
    femm.mi_selectsegment(25, -60)
    femm.mi_selectsegment(25, 110)
    femm.mi_selectsegment(-60, 25)
    femm.mi_selectsegment(110, 25)
    femm.mi_setsegmentprop("A0", 0, 1, 0, 0)
    femm.mi_clearselected()
    for x, y, mat, circ, turns in ((5, 25, "Core", "", 0), (25, 25, "Air", "", 0),
                                   (15, 25, "Copper", "coil", N), (-15, 25, "Copper", "coil", -N),
                                   (80, 80, "Air", "", 0)):
        femm.mi_addblocklabel(x, y)
        femm.mi_selectlabel(x, y)
        femm.mi_setblockprop(mat, 1, 0, circ, 0, 0, turns)
        femm.mi_clearselected()
    path = Path(folder).resolve() / "femm_check.fem"
    femm.mi_saveas(str(path))
    t0 = time.perf_counter()
    femm.mi_analyze(1)
    femm.mi_loadsolution()
    props = femm.mo_getcircuitproperties("coil")
    femm.mo_close()
    L = float(np.real(props[2])) / 1.0
    L_ideal = 4e-7 * math.pi * N ** 2 * (w_core * depth * 1e-6) / (g * 1e-3)
    return {"L_H": L, "L_ideal_H": L_ideal, "ratio": L / L_ideal, "solve_s": time.perf_counter() - t0,
            "file": str(path)}
