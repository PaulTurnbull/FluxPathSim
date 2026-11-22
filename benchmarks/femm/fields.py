"""Read a FEMM magnetostatic solution (``.ans``) and compare its field with the MEC network, branch by branch.

Used at P5 to locate MEC error sources (spec §7.2): for each MEC branch with a cross-section, the FEMM flux through
the same cross-section, a straight cut through the branch's midpoint, perpendicular to the branch, as wide as the
branch's iron (area / (L kst)), is ``L (A(p1) - A(p2))`` with A FEMM's vector potential. That is compared with the
branch's flux. Rotor nodes of the ``.ans`` are in the rotor's own frame (FEMM turns the rotor with the air-gap
element); they are turned to the MEC's frame with the rotor angle of the solved point.

Only planar magnetostatic solutions in mm are read; the air-gap element's own data at the end of the file is skipped.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from pathlib import Path

import numpy as np


@dataclass
class FemmSolution:
    xy: np.ndarray            # (n, 2) mm, rotor nodes in the rotor's frame
    A: np.ndarray             # (n,) Wb/m
    tri: np.ndarray           # (m, 3) node indices
    label: np.ndarray         # (m,) block label index per element
    label_material: list      # block label index -> material name
    depth_mm: float

    def rotor_nodes(self, r_split: float) -> np.ndarray:
        return np.hypot(self.xy[:, 0], self.xy[:, 1]) < r_split


def read_ans(path) -> FemmSolution:
    lines = Path(path).read_text(encoding="utf-8", errors="replace").splitlines()
    depth = 1.0
    blocks, labels = [], []
    i = 0
    while i < len(lines):
        s = lines[i].strip()
        if s.startswith("[Depth]"):
            depth = float(s.split("=")[1])
        elif s.startswith("<BlockName>"):
            blocks.append(s.split("=", 1)[1].strip().strip('"'))
        elif s.startswith("[NumBlockLabels]"):
            n = int(s.split("=")[1])
            for j in range(n):
                labels.append(int(lines[i + 1 + j].split()[2]))
            i += n
        elif s == "[Solution]":
            break
        i += 1
    else:
        raise ValueError(f"{path}: no [Solution] section")
    n = int(lines[i + 1])
    nodes = np.array([[float(v) for v in lines[i + 2 + k].split()[:3]] for k in range(n)])
    j = i + 2 + n
    m = int(lines[j])
    el = np.array([[int(v) for v in lines[j + 1 + k].split()[:4]] for k in range(m)])
    names = ["<None>"] + blocks
    label_material = [names[t] if 0 <= t < len(names) else "<No Mesh>" for t in labels]
    return FemmSolution(nodes[:, :2], nodes[:, 2], el[:, :3], el[:, 3], label_material, depth)


def to_mec_frame(sol: FemmSolution, theta_r: float, r_split: float) -> np.ndarray:
    """Node coordinates in the MEC's (stator) frame: rotor nodes turned clockwise by theta_r (rad), as the MEC
    turns its rotor (``mec.plot._rot``) and as FEMM's air-gap element was set (``model.femm_rotor_angle``)."""
    xy = sol.xy.copy()
    rot = sol.rotor_nodes(r_split)
    c, s = math.cos(theta_r), math.sin(theta_r)
    x, y = xy[rot, 0], xy[rot, 1]
    xy[rot, 0], xy[rot, 1] = x * c + y * s, -x * s + y * c
    return xy


class Field:
    """Linear interpolation of A on FEMM's mesh (in the MEC's frame) and element |B|."""

    def __init__(self, sol: FemmSolution, theta_r: float, r_split: float):
        import matplotlib.tri as mtri
        self.sol = sol
        self.xy = to_mec_frame(sol, theta_r, r_split)
        self.T = mtri.Triangulation(self.xy[:, 0], self.xy[:, 1], sol.tri)
        self.A_at = mtri.LinearTriInterpolator(self.T, sol.A)
        p = self.xy[sol.tri]                                          # (m, 3, 2) mm
        a = sol.A[sol.tri]
        x1, y1 = p[:, 1, 0] - p[:, 0, 0], p[:, 1, 1] - p[:, 0, 1]
        x2, y2 = p[:, 2, 0] - p[:, 0, 0], p[:, 2, 1] - p[:, 0, 1]
        det = x1 * y2 - x2 * y1
        dAx = ((a[:, 1] - a[:, 0]) * y2 - (a[:, 2] - a[:, 0]) * y1) / det * 1e3      # per m
        dAy = (-(a[:, 1] - a[:, 0]) * x2 + (a[:, 2] - a[:, 0]) * x1) / det * 1e3
        self.B = np.column_stack([dAy, -dAx])                         # T (average over the lamination stack)
        self.centroid = p.mean(axis=1)
        self.area = 0.5 * np.abs(det)

    def A(self, pts) -> np.ndarray:
        pts = np.atleast_2d(np.asarray(pts, float))
        v = self.A_at(pts[:, 0], pts[:, 1])
        return np.ma.filled(v, np.nan)

    def flux_through(self, p1, p2, depth_mm: float) -> float:
        """Flux (Wb) through the straight cut p1 -> p2 (mm), positive to the left of p1 -> p2 ... as FEMM's
        convention gives it: L (A(p1) - A(p2))."""
        a = self.A([p1, p2])
        return float(depth_mm * 1e-3 * (a[0] - a[1]))


def branch_cuts(snapshot, kst: float, L_mm: float):
    """For each MEC branch with an area: (branch info, cut end 1, cut end 2) in mm. The cut crosses the branch's
    drawn segment at its midpoint, perpendicular, as wide as the branch's iron cross-section."""
    out = []
    for b in snapshot.branches:
        if not math.isfinite(b.area_mm2) or b.kind == "gap" or b.area_mm2 <= 0:
            continue
        a, c = np.array(b.a, float), np.array(b.b, float)
        d = c - a
        n = float(np.hypot(*d))
        if n < 1e-9:
            continue
        mid = 0.5 * (a + c)
        nrm = np.array([-d[1], d[0]]) / n                             # left of a -> b
        w = b.area_mm2 / (L_mm * kst)
        out.append((b, mid - 0.5 * w * nrm, mid + 0.5 * w * nrm))
    return out


def compare_branches(snapshot, field: Field, kst: float, L_mm: float) -> list[dict]:
    """MEC branch flux vs FEMM flux through the branch's cross-section (both Wb; iron B = flux / (w L kst))."""
    rows = []
    for b, p1, p2 in branch_cuts(snapshot, kst, L_mm):
        # flux a -> b crosses the cut from its right to its left side: A(right) - A(left), right = p1
        phi_f = field.flux_through(p1, p2, field.sol.depth_mm)
        if not math.isfinite(phi_f):
            continue
        area_m2 = b.area_mm2 * 1e-6
        rows.append({"branch": b.name, "key": b.key, "kind": b.kind, "saturable": b.saturable,
                     "phi_mec_mWb": b.flux_Wb * 1e3, "phi_femm_mWb": phi_f * 1e3,
                     "B_mec_T": abs(b.flux_Wb) / area_m2, "B_femm_T": abs(phi_f) / area_m2,
                     "width_mm": b.area_mm2 / (L_mm * kst), "length_mm": b.length_mm,
                     "x": 0.5 * (p1[0] + p2[0]), "y": 0.5 * (p1[1] + p2[1])})
    return rows


def mec_snapshot(design, sp, rp, theta_r: float, i_d: float, i_q: float, k: int = 0, n: int = 1):
    """The MEC network solved at one point as a ``NetworkSnapshot`` (branches with drawn end points), for
    :func:`compare_branches`."""
    from fluxpathsim.mec import builder
    from fluxpathsim.mec.plot import network_segments
    from fluxpathsim_gui.network_view import BranchInfo, NetworkSnapshot

    fl = builder.flux_linkage(sp, rp, theta_r, i_d, i_q)
    sol, net = fl.solution, fl.solution.network
    segs = {kk: (a, b, kind) for kk, a, b, kind in network_segments(sp, rp, theta_r, net)}
    br = []
    for kk, b in enumerate(net.branches):
        if kk not in segs:
            continue
        a, c, kind = segs[kk]
        br.append(BranchInfo(kk, b.name, b.key or "", kind, b.bh is not None, float(sol.phi[kk]),
                             float(sol.drop[kk]), float(sol.phi[kk] / b.area_m2) if b.area_m2 else float("nan"),
                             (b.length_m or float("nan")) * 1e3, (b.area_m2 or float("nan")) * 1e6, a, c))
    return NetworkSnapshot(design, sp, rp, theta_r, k, n, "rated", i_d, i_q, float(fl.lambda_d),
                           float(fl.lambda_q), br)
