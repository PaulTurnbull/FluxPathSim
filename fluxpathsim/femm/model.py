"""MotorDesign -> FEMM model description (WP07). Pure Python; no FEMM needed.

Geometry comes from the same WP04 / WP05 objects as the MEC and the drawings, so FEMM and the MEC see identical
inputs (spec §7.2). The model is the **full machine** (no sector boundaries to pair up) with the rotor drawn at
rotor angle 0 (pole 0's d-axis on +y). Rotation uses FEMM's periodic air-gap element (AGE, boundary format 6): two
concentric arcs in the air gap carry the boundary ``AGE``; its inner angle turns the rotor without remeshing.

Conventions (shared with the MEC)
---------------------------------
* Coordinates in mm, x right, y up, z out of the screen (FEMM and the drawing frame are the same).
* Mechanical rotor angle theta_r (MEC, ``geometry.rotate``) is measured from +y towards +x, i.e. clockwise; FEMM
  angles are counter-clockwise, so the AGE inner angle is ``-degrees(theta_r)`` (:func:`femm_rotor_angle`).
* Winding: conductor matrix ``C[phase, slot, position]`` (WP08); a +1 position carries +z current for positive
  phase current, which drives flux outward through the teeth on the side of increasing angle, as in
  ``winding.tooth_turns``. Each winding region gets ``turns = C * conductors per coil side`` in its phase's series
  circuit; the circuit current is the phase current divided by the parallel paths, and the circuit flux linkage
  divided by the parallel paths is the phase flux linkage (2-D only: the end-winding term is added when comparing).
* Bar (hairpin) windings (WP33): each bar is drawn as its own copper block (``winding[slot][position]``, position 0
  nearest the opening) with turns = C = +-1 in its phase's circuit; the liner, enamel and any space round the bars
  stay slot air. As for round wire, the circuit current is the phase current / a.
* Double layer: radial layers split the winding region at half its area, position 0 (top) nearer the bore; tooth
  coils split it along the slot centreline, position 0 on the side of smaller angle.
* Magnets: linear, Hc = Br / (mu0 mu_r) and mu_r at Tm (as the MEC, D17); direction from
  ``rotor.magnetization``. Steel: the library B-H curve (with the MEC's saturation extension) and the stacking
  factor as FEMM's lamination fill. Shaft and slot openings are air.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

MU0 = 4e-7 * math.pi
NO_MESH = "<No Mesh>"           # FEMM's block type for a region that is not meshed (the AGE strip)
SNAP = 1e-4                    # mm: nodes closer than this are the same node
DP_TOL = 2e-3                  # mm: polyline simplification tolerance (arcs drawn at 0.1 deg in WP05/06)
GROUP_ROTOR, GROUP_STATOR = 1, 2


@dataclass
class Label:
    x: float
    y: float
    material: str
    region: str                      # e.g. "stator_iron", "winding[3][0]", "magnet[2][1]", "air_gap_rotor"
    meshsize: float = 0.0            # 0: automesh
    circuit: str = ""
    turns: int = 0
    magdir: float = 0.0              # deg, counter-clockwise from +x
    group: int = 0


@dataclass
class Material:
    name: str
    mu_x: float = 1.0
    mu_y: float = 1.0
    Hc: float = 0.0                  # A/m
    lam_fill: float = 1.0
    lam_d: float = 0.0               # mm (0: not laminated for FEMM's purposes)
    bh: tuple = ()                   # ((B, H), ...) for nonlinear materials


@dataclass
class Arc:
    a: int                           # node indices; arc runs counter-clockwise from a to b
    b: int
    angle_deg: float
    maxseg_deg: float = 1.0
    boundary: str = ""
    group: int = 0


@dataclass
class FemmModel:
    name: str
    depth_mm: float
    nodes: list = field(default_factory=list)            # (x, y) mm
    segments: list = field(default_factory=list)         # (i, j, group)
    arcs: list = field(default_factory=list)
    labels: list = field(default_factory=list)
    materials: dict = field(default_factory=dict)
    circuits: tuple = ("A", "B", "C")
    parallel_paths: int = 1
    poles: int = 2
    r_age_in: float = 0.0
    r_age_out: float = 0.0
    R_outer: float = 0.0
    smartmesh: Optional[int] = None                     # FEMM smart mesh: None = FEMM's default, 0 off, 1 on
    info: dict = field(default_factory=dict)

    # ---- queries used by the driver and the tests ------------------------------------------------------------
    def phase_turns(self) -> dict:
        """Signed conductors per phase circuit per winding label."""
        out = {c: [] for c in self.circuits}
        for lb in self.labels:
            if lb.circuit:
                out[lb.circuit].append(lb.turns)
        return out


# ---------------------------------------------------------------------------
# Planar graph helpers
# ---------------------------------------------------------------------------

def _dp(pts: np.ndarray, tol: float) -> np.ndarray:
    """Douglas-Peucker simplification of an open polyline (keeps both ends)."""
    if len(pts) < 3:
        return pts
    a, b = pts[0], pts[-1]
    ab = b - a
    L = math.hypot(*ab)
    if L == 0:
        d = np.hypot(*(pts - a).T)
    else:
        d = np.abs(ab[0] * (pts[:, 1] - a[1]) - ab[1] * (pts[:, 0] - a[0])) / L
    k = int(np.argmax(d))
    if d[k] <= tol:
        return np.array([a, b])
    left = _dp(pts[:k + 1], tol)
    right = _dp(pts[k:], tol)
    return np.vstack([left[:-1], right])


def simplify_polygon(poly: np.ndarray, tol: float = DP_TOL) -> np.ndarray:
    """Closed polygon with nearly collinear points removed (corners kept)."""
    P = np.asarray(poly, float)
    if np.allclose(P[0], P[-1]):
        P = P[:-1]
    # start at the sharpest corner so the split point is a true corner
    n = len(P)
    turn = []
    for i in range(n):
        u, v = P[i] - P[i - 1], P[(i + 1) % n] - P[i]
        cu, cv = math.hypot(*u), math.hypot(*v)
        turn.append(0.0 if cu * cv == 0 else abs(math.atan2(u[0] * v[1] - u[1] * v[0], u @ v)))
    s = int(np.argmax(turn))
    P = np.roll(P, -s, axis=0)
    closed = np.vstack([P, P[:1]])
    out = _dp(closed, tol)[:-1]
    return out


def point_in_polygon(x: float, y: float, poly) -> bool:
    P = np.asarray(poly, float)
    inside = False
    n = len(P)
    j = n - 1
    for i in range(n):
        xi, yi = P[i]
        xj, yj = P[j]
        if (yi > y) != (yj > y) and x < (xj - xi) * (y - yi) / (yj - yi + 1e-300) + xi:
            inside = not inside
        j = i
    return inside


def _dist_to_polygon(x, y, poly) -> float:
    P = np.asarray(poly, float)
    Q = np.roll(P, -1, axis=0)
    d = Q - P
    L2 = (d ** 2).sum(axis=1)
    t = np.clip(((x - P[:, 0]) * d[:, 0] + (y - P[:, 1]) * d[:, 1]) / np.where(L2 == 0, 1, L2), 0, 1)
    cx, cy = P[:, 0] + t * d[:, 0], P[:, 1] + t * d[:, 1]
    return float(np.min(np.hypot(x - cx, y - cy)))


def interior_point(poly, holes=()) -> tuple[float, float]:
    """A point well inside ``poly`` and outside every polygon in ``holes`` (largest clearance on a grid)."""
    P = np.asarray(poly, float)
    x0, y0 = P.min(axis=0)
    x1, y1 = P.max(axis=0)
    best, bd = None, -1.0
    for n in (24, 60):
        for x in np.linspace(x0, x1, n + 2)[1:-1]:
            for y in np.linspace(y0, y1, n + 2)[1:-1]:
                if not point_in_polygon(x, y, P) or any(point_in_polygon(x, y, h) for h in holes):
                    continue
                d = min([_dist_to_polygon(x, y, P)] + [_dist_to_polygon(x, y, h) for h in holes])
                if d > bd:
                    best, bd = (float(x), float(y)), d
        if best is not None:
            return best
    raise ValueError("No interior point found for a region (degenerate polygon).")


def region_points(outer, holes=(), cell: float = 0.04, min_cells: int = 2) -> list:
    """One interior point for every separate piece of ``outer`` minus ``holes`` (e.g. the end barriers and the
    V-vertex triangle of a pocket split by its magnets). Rasterised at ``cell`` mm; each piece's point is the cell
    farthest from its boundary. Returns [(x, y, area_mm2)]."""
    from matplotlib.path import Path as MplPath
    from scipy import ndimage

    P = np.asarray(outer, float)
    x0, y0 = P.min(axis=0) - cell
    x1, y1 = P.max(axis=0) + cell
    nx, ny = int(math.ceil((x1 - x0) / cell)) + 1, int(math.ceil((y1 - y0) / cell)) + 1
    X, Y = np.meshgrid(x0 + cell * np.arange(nx), y0 + cell * np.arange(ny))
    pts = np.column_stack([X.ravel(), Y.ravel()])
    mask = MplPath(P).contains_points(pts)
    for h in holes:
        mask &= ~MplPath(np.asarray(h, float)).contains_points(pts)
    mask = mask.reshape(ny, nx)
    lab, n = ndimage.label(mask)
    dist = ndimage.distance_transform_edt(mask)
    out = []
    for k in range(1, n + 1):
        sel = lab == k
        cnt = int(sel.sum())
        if cnt < min_cells:
            continue
        d = np.where(sel, dist, -1)
        iy, ix = np.unravel_index(int(np.argmax(d)), d.shape)
        out.append((float(X[iy, ix]), float(Y[iy, ix]), cnt * cell * cell))
    return out


class _Graph:
    """Nodes snapped to SNAP, segments deduplicated and split where a node lies on them (T-junctions)."""

    def __init__(self):
        self.nodes: list = []
        self._index: dict = {}
        self.segs: set = set()
        self.seg_group: dict = {}

    def node(self, x, y) -> int:
        key = (round(x / SNAP), round(y / SNAP))
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                k = self._index.get((key[0] + dx, key[1] + dy))
                if k is not None and math.hypot(self.nodes[k][0] - x, self.nodes[k][1] - y) < SNAP:
                    return k
        self.nodes.append((float(x), float(y)))
        self._index[key] = len(self.nodes) - 1
        return len(self.nodes) - 1

    def polygon(self, poly, group: int) -> list:
        idx = [self.node(*p) for p in poly]
        for i in range(len(idx)):
            a, b = idx[i], idx[(i + 1) % len(idx)]
            if a != b:
                s = (min(a, b), max(a, b))
                self.segs.add(s)
                self.seg_group.setdefault(s, group)
        return idx

    def split_t_junctions(self) -> None:
        N = np.array(self.nodes)
        changed = True
        while changed:
            changed = False
            for s in list(self.segs):
                a, b = s
                A, B = N[a], N[b]
                AB = B - A
                L = math.hypot(*AB)
                if L == 0:
                    continue
                lo, hi = np.minimum(A, B) - SNAP, np.maximum(A, B) + SNAP
                cand = np.where((N[:, 0] >= lo[0]) & (N[:, 0] <= hi[0]) & (N[:, 1] >= lo[1]) & (N[:, 1] <= hi[1]))[0]
                inner = []
                for k in cand:
                    if k in (a, b):
                        continue
                    t = ((N[k] - A) @ AB) / L ** 2
                    if 1e-9 < t < 1 - 1e-9:
                        d = abs(AB[0] * (N[k, 1] - A[1]) - AB[1] * (N[k, 0] - A[0])) / L
                        if d < SNAP:
                            inner.append((t, int(k)))
                if inner:
                    g = self.seg_group.pop(s, 0)
                    self.segs.discard(s)
                    chain = [a] + [k for _, k in sorted(inner)] + [b]
                    for u, v in zip(chain[:-1], chain[1:]):
                        t2 = (min(u, v), max(u, v))
                        self.segs.add(t2)
                        self.seg_group.setdefault(t2, g)
                    changed = True
                    break


def _ccw_angle(p) -> float:
    return math.atan2(p[1], p[0])


def _circle(g: _Graph, r: float, group: int, arcs: list, maxseg: float, boundary: str = "",
            through: Optional[list] = None, existing: Optional[set] = None) -> None:
    """Arcs making up the full circle of radius r. ``through``: node indices on the circle the arcs must pass
    through (gaps already joined by a segment are skipped); otherwise two half circles."""
    if through:
        idx = sorted(set(through), key=lambda k: _ccw_angle(g.nodes[k]) % (2 * math.pi))
    else:
        idx = [g.node(r, 0.0), g.node(-r, 0.0)]
    n = len(idx)
    for i in range(n):
        a, b = idx[i], idx[(i + 1) % n]
        if existing and (min(a, b), max(a, b)) in existing:
            continue
        ang = (_ccw_angle(g.nodes[b]) - _ccw_angle(g.nodes[a])) % (2 * math.pi)
        if n == 1:
            ang = 2 * math.pi
        if ang < 1e-9:
            continue
        # FEMM arcs must be at most 180 deg: split longer ones
        pieces = max(1, math.ceil(math.degrees(ang) / 179.0))
        prev = a
        a0 = _ccw_angle(g.nodes[a])
        for j in range(1, pieces + 1):
            if j == pieces:
                nxt = b
            else:
                t = a0 + ang * j / pieces
                nxt = g.node(r * math.cos(t), r * math.sin(t))
            arcs.append(Arc(prev, nxt, math.degrees(ang / pieces), maxseg, boundary, group))
            prev = nxt


# ---------------------------------------------------------------------------
# Materials
# ---------------------------------------------------------------------------

def steel_material(design, linear: bool = False, B_max: float = 3.0, n: int = 40) -> Material:
    from fluxpathsim import materials
    st = materials.library().steel(design.materials.steel)
    bh = st.bh
    name = f"{design.materials.steel}{' (linear)' if linear else ''}"
    if linear:
        mu = float(bh.mu_r(1.0))
        return Material(name, mu, mu, lam_fill=design.materials.kst, lam_d=0.35)
    B = np.concatenate([np.linspace(0, 1.0, 6)[1:], np.linspace(1.0, 2.0, 21)[1:], np.linspace(2.0, B_max, 11)[1:]])
    pts = tuple((float(b), float(bh.H(b))) for b in B)        # FEMM starts every curve at (0, 0) itself
    return Material(name, lam_fill=design.materials.kst, lam_d=0.35, bh=pts)


def magnet_material(design) -> Material:
    from fluxpathsim import materials
    ms = materials.library().magnet(design.materials.magnet).at(design.materials.Tm_C)
    return Material(f"{ms.name} at {design.materials.Tm_C:g} C", ms.mu_r, ms.mu_r, Hc=ms.Hc_A_per_m)


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------

def _split_winding(poly: np.ndarray, slot_angle: float, arrangement: str) -> list:
    """Winding region of one slot into conductor positions (see module docstring). Slot frame: +y along the
    slot centreline (angle slot_angle from +y towards +x)."""
    from fluxpathsim.geometry.stator import rotate
    if arrangement == "single":
        return [poly]
    loc = rotate(poly, -slot_angle)                   # into the slot frame

    def clip(P, keep):                                # Sutherland-Hodgman against a half plane
        out = []
        n = len(P)
        for i in range(n):
            cur, prv = P[i], P[i - 1]
            ic, ip = keep(cur) >= 0, keep(prv) >= 0
            if ic != ip:
                fa, fb = keep(prv), keep(cur)
                t = fa / (fa - fb)
                out.append(prv + t * (cur - prv))
            if ic:
                out.append(cur)
        return np.array(out)

    if arrangement == "side":
        parts = [clip(loc, lambda p: -p[0]), clip(loc, lambda p: p[0])]          # position 0: smaller angle (-x)
    else:
        def area(P):
            x, y = P[:, 0], P[:, 1]
            return 0.5 * abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1)))
        A = area(loc)
        lo, hi = loc[:, 1].min(), loc[:, 1].max()
        for _ in range(60):                            # height splitting the area in half
            mid = 0.5 * (lo + hi)
            if area(clip(loc, lambda p: mid - p[1])) < A / 2:
                lo = mid
            else:
                hi = mid
        ys = 0.5 * (lo + hi)
        parts = [clip(loc, lambda p: ys - p[1]), clip(loc, lambda p: p[1] - ys)]  # position 0: nearer the bore
    return [rotate(P, slot_angle) for P in parts]


def _bar_groups(C_slot) -> list:
    """Runs of radially adjacent positions with the same conductor column (phase and sign): [(first, last), ...],
    position 0 (nearest the opening) first. ``C_slot`` is C[:, slot, :]."""
    C_slot = np.asarray(C_slot)
    groups, start = [], 0
    for pos in range(1, C_slot.shape[1] + 1):
        if pos == C_slot.shape[1] or not np.array_equal(C_slot[:, pos], C_slot[:, start]):
            groups.append((start, pos - 1))
            start = pos
    return groups


def _lumped_bar_polygons(st, k: int, bars, groups) -> list:
    """Blocks tiling slot k's winding region (wedge line to slot bottom), one per group of bar positions; the
    boundaries between groups lie half way between their bars (pitch-cell edges). Global frame."""
    from fluxpathsim.geometry.stator import rotate
    (xw, yw), (xb, yb) = st.slot.wedge_corner, st.slot.bottom_corner
    n, pitch = bars.n_bars, bars.pitch_mm

    def x_at(y):                                       # half width of the winding region at height y (local frame)
        t = 0.0 if yb == yw else (y - yw) / (yb - yw)
        return xw + t * (xb - xw)

    out = []
    for p0, p1 in groups:
        y_top = yw if p0 == 0 else yb - bars.liner_mm - (n - p0) * pitch      # nearer the bore (smaller y)
        y_bot = yb if p1 == n - 1 else yb - bars.liner_mm - (n - 1 - p1) * pitch
        poly = np.array([(-x_at(y_top), y_top), (x_at(y_top), y_top), (x_at(y_bot), y_bot), (-x_at(y_bot), y_bot)])
        out.append(rotate(poly, (k + 0.5) * st.inputs.tau))
    return out


def build_model(design, linear: bool = False, gap_mesh_fraction: float = 1 / 3, age_maxseg_deg: float = 0.25,
                shaft_material: str = "Air", iron_mesh_mm: Optional[float] = None, smartmesh: Optional[int] = None,
                magnet_shift: float = 0.0, lump_bars: bool = False) -> FemmModel:
    """FEMM model description of the full machine at rotor angle 0. Raises ValueError for designs that do not
    pass ``check()`` geometry or winding.

    Mesh (WP25, ``benchmarks.femm.mesh``): ``gap_mesh_fraction`` x g in the gap air rings, ``age_maxseg_deg`` on the
    air-gap-element arcs, ``iron_mesh_mm`` in the stator and rotor iron (None: automesh), ``smartmesh`` for FEMM.
    ``magnet_shift`` in [-1, 1] moves each magnet along its slot by that fraction of its free travel
    ((1 - fill) wm / 2; the MEC always centres it, D30): + moves V-rotor magnets towards the bridge ends (away from
    the pole axis) and a bar magnet towards its pole's leading side (the rotor turns clockwise, towards +x for pole
    0). A check of the centred-magnet assumption; nothing else changes."""
    if not -1.0 <= magnet_shift <= 1.0:
        raise ValueError("magnet_shift must be between -1 and 1.")
    from fluxpathsim.model import derived

    der = derived(design)
    st, ro, w = der.stator, der.rotor, der.winding
    if st is None or ro is None or w is None:
        raise ValueError("The design's stator, rotor or winding is invalid; see check().")
    s = st.inputs
    Q, poles = s.Q, ro.inputs.poles
    Ri, Ro, Rr, Rsh = s.Ri, s.Ro, ro.inputs.Rr, ro.inputs.Rsh
    g = Ri - Rr
    r_in, r_out = Rr + g / 3, Ri - g / 3
    m = FemmModel(design.name, design.stator.L_mm, parallel_paths=design.winding.a, poles=poles,
                  r_age_in=r_in, r_age_out=r_out, R_outer=Ro, smartmesh=smartmesh)
    steel = steel_material(design, linear)
    mag = magnet_material(design)
    for mat in (steel, mag, Material("Air"), Material("Copper")):
        m.materials[mat.name] = mat
    G = _Graph()
    labels: list[Label] = []

    # ---- stator: slots (outline), conductor positions, iron -----------------------------------------------
    lay = w.layout
    Nc = w.turns_per_coil
    tau = 2 * math.pi / Q
    slot_polys, wind_polys = [], []
    for k in range(Q):
        sp = simplify_polygon(st.slot_polygon(k))
        G.polygon(sp, GROUP_STATOR)
        slot_polys.append(sp)
        if w.bars is not None and lump_bars:           # D118: same-phase neighbours as one block tiling the slot
            groups = _bar_groups(lay.C[:, k, :])
            parts = _lumped_bar_polygons(st, k, w.bars, groups)
        elif w.bars is not None:                       # bar winding (WP33): each bar its own block, the rest air
            parts = st.bar_polygons(k, w.bars)
            groups = [(pos, pos) for pos in range(len(parts))]
        else:
            parts = _split_winding(np.asarray(st.winding_polygon(k), float), (k + 0.5) * tau, lay.arrangement)
            groups = [(pos, pos) for pos in range(len(parts))]
        for (p0, p1), wp in zip(groups, parts):
            wp = simplify_polygon(wp)
            G.polygon(wp, GROUP_STATOR)
            wind_polys.append(wp)
            phases = sorted({ph for pos in range(p0, p1 + 1) for ph in range(3) if lay.C[ph, k, pos] != 0})
            if len(phases) > 1:
                raise ValueError(f"Slot {k} position {p0} holds more than one phase.")
            x, y = interior_point(wp)
            name = f"winding[{k}][{p0}]" if p0 == p1 else f"winding[{k}][{p0}-{p1}]"
            if phases:
                ph = phases[0]
                turns = sum(int(lay.C[ph, k, pos] * Nc) for pos in range(p0, p1 + 1))
                labels.append(Label(x, y, "Copper", name, circuit="ABC"[ph], turns=turns, group=GROUP_STATOR))
            else:
                labels.append(Label(x, y, "Copper", name, group=GROUP_STATOR))
    # slot air (opening and wedge, outside the winding) is labelled from the exact regions at the end

    # ---- rotor: pockets (air) and magnets ------------------------------------------------------------------
    pockets, magnets = [], []
    for k in range(poles):
        pk = [simplify_polygon(p) for p in ro.pocket_polygons(k)]
        blocks = ro.magnet_blocks(k)                   # radial surface magnets: slices (WP36)
        mg = [simplify_polygon(p) for p, _ in blocks]
        if magnet_shift and ro.spm is None:
            travel = 0.5 * (1.0 - float(design.rotor.magnet_fill)) * float(design.rotor.wm_mm)
            mg = [shift_magnet(p, magnet_shift * travel, ro.pole_angle(k)) for p in mg]
        dirs = [v for _, v in blocks]
        for p in pk:
            G.polygon(p, GROUP_ROTOR)
        for i, (p, v) in enumerate(zip(mg, dirs)):
            G.polygon(p, GROUP_ROTOR)
            x, y = interior_point(p)
            labels.append(Label(x, y, mag.name, f"magnet[{k}][{i}]", magdir=math.degrees(math.atan2(v[1], v[0])),
                                group=GROUP_ROTOR))
        pockets += pk
        magnets += mg
    # pocket air (end barriers, V-vertex triangle, slot air beside a part-width magnet): exact regions, at the end

    G.split_t_junctions()

    # ---- circles: stator outside, bore (through the slot mouths), rotor surface, shaft, AGE ----------------
    arcs: list[Arc] = []
    bore_nodes = [i for i, (x, y) in enumerate(G.nodes) if abs(math.hypot(x, y) - Ri) < 1e-3]
    _circle(G, Ro, GROUP_STATOR, arcs, 1.0, boundary="A0")
    _circle(G, Ri, GROUP_STATOR, arcs, 0.5, through=bore_nodes, existing=G.segs)
    if ro.spm is None:                                     # surface magnets: the magnets and the air between them
        _circle(G, Rr, GROUP_ROTOR, arcs, 0.5)             # bound the back iron; the sleeve is gap air (WP36)
    _circle(G, Rsh, GROUP_ROTOR, arcs, 2.0)
    _circle(G, r_in, GROUP_ROTOR, arcs, age_maxseg_deg, boundary="AGE")
    _circle(G, r_out, GROUP_STATOR, arcs, age_maxseg_deg, boundary="AGE")

    # ---- region labels for iron, gap air and shaft ----------------------------------------------------------
    hy = design.stator.hy_mm if design.stator.hy_mm is not None else der.hy_mm
    iron_mesh = float(iron_mesh_mm) if iron_mesh_mm else 0.0
    labels.append(Label(0.0, Ro - 0.5 * hy, steel.name, "stator_iron", meshsize=iron_mesh, group=GROUP_STATOR))
    q_ang = math.pi / poles                               # q-axis between poles 0 and 1 (drawing frame)
    rr = Rsh + 0.5 * (ro.R_iron_mm - Rsh)
    xq, yq = rr * math.sin(q_ang), rr * math.cos(q_ang)
    if any(point_in_polygon(xq, yq, p) for p in pockets):
        xq, yq = interior_point(_disc(Rr - 0.1), pockets + [_disc(Rsh + 0.1)])
    labels.append(Label(xq, yq, steel.name, "rotor_iron", meshsize=iron_mesh, group=GROUP_ROTOR))
    mesh_gap = g * gap_mesh_fraction
    labels.append(Label(0.0, 0.5 * (Rr + r_in), "Air", "air_gap_rotor", meshsize=mesh_gap, group=GROUP_ROTOR))
    labels.append(Label(0.0, 0.5 * (r_out + Ri), "Air", "air_gap_stator", meshsize=mesh_gap, group=GROUP_STATOR))
    labels.append(Label(0.0, 0.0, shaft_material, "shaft", group=GROUP_ROTOR))
    # the strip between the two AGE arcs is FEMM's unmeshed air-gap element region: it must carry a "<No Mesh>"
    # label (an unlabelled region is meshed as undefined material and the solver stops)
    labels.append(Label(0.0, -0.5 * (r_in + r_out), NO_MESH, "age_strip", group=GROUP_ROTOR))

    m.nodes = G.nodes
    m.segments = [(a, b, G.seg_group.get((a, b), 0)) for a, b in sorted(G.segs)]
    m.arcs = arcs
    m.labels = labels
    m.labels = labels + _air_piece_labels(m, slot_polys, pockets)
    m.info = {"Q": Q, "poles": poles, "Ri": Ri, "Ro": Ro, "Rr": Rr, "Rsh": Rsh, "g": g, "turns_per_coil": Nc,
              "arrangement": lay.arrangement, "L_end_H": w.L_end_H, "Rs_ohm": w.Rs_ohm, "linear": linear,
              "steel": steel.name, "magnet": mag.name, "gap_mesh_fraction": gap_mesh_fraction,
              "age_maxseg_deg": age_maxseg_deg, "iron_mesh_mm": iron_mesh_mm, "smartmesh": smartmesh,
              "magnet_shift": magnet_shift}
    return m


def shift_magnet(P, dist: float, pole_angle: float) -> np.ndarray:
    """Move magnet polygon P (mm) by ``dist`` along its longest edge: away from the pole axis (V-rotor arms), or
    towards the pole's +x side in the pole's own frame for a magnet centred on the axis (bar)."""
    from fluxpathsim.geometry.stator import rotate
    P = np.asarray(P, float)
    E = np.roll(P, -1, axis=0) - P
    e = E[int(np.argmax(np.hypot(E[:, 0], E[:, 1])))]
    u = e / np.hypot(*e)
    ex = rotate(np.array([[1.0, 0.0]]), pole_angle)[0]
    side = float(np.dot(P.mean(axis=0), ex))
    sgn = 1.0 if abs(side) < 1e-6 * max(1.0, float(np.abs(P).max())) else math.copysign(1.0, side)
    if np.dot(u, ex) * sgn < 0:
        u = -u
    return P + dist * u


def _area(P) -> float:
    P = np.asarray(P, float)
    x, y = P[:, 0], P[:, 1]
    return 0.5 * abs(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1)))


def _disc(r: float, n: int = 360) -> np.ndarray:
    t = np.linspace(0, 2 * math.pi, n, endpoint=False)
    return np.column_stack([r * np.sin(t), r * np.cos(t)])


def femm_rotor_angle(theta_r: float) -> float:
    """AGE inner angle (deg, counter-clockwise) for MEC rotor angle theta_r (rad, clockwise)."""
    return -math.degrees(theta_r)


# ---------------------------------------------------------------------------
# Checks and drawing (for tests and for review before Paul runs FEMM)
# ---------------------------------------------------------------------------

def _seg_cross(p1, p2, p3, p4) -> bool:
    """True if segments p1p2 and p3p4 cross at a point that is not a shared end."""
    def orient(a, b, c):
        return (b[0] - a[0]) * (c[1] - a[1]) - (b[1] - a[1]) * (c[0] - a[0])
    d1, d2 = orient(p3, p4, p1), orient(p3, p4, p2)
    d3, d4 = orient(p1, p2, p3), orient(p1, p2, p4)
    eps = 1e-9
    return ((d1 > eps and d2 < -eps) or (d1 < -eps and d2 > eps)) and ((d3 > eps and d4 < -eps) or
                                                                        (d3 < -eps and d4 > eps))


def faces(m: FemmModel, arc_step_deg: float = 1.0) -> list:
    """Every bounded region of the drawing, found exactly from the planar graph of segments and arcs (as FEMM's
    mesher sees it): a list of (outline polygon, area, boundary node indices). A region with islands (the rotor
    iron round its pockets) is given by its outer outline; the islands are regions of their own."""
    N = np.asarray(m.nodes, float)
    edges = []                                            # (u, v, polyline u -> v, tangent at u, tangent at v)
    for a, b, _ in m.segments:
        d = N[b] - N[a]
        edges.append((a, b, np.array([N[a], N[b]]), d, -d))
    for arc in m.arcs:
        t0 = math.atan2(N[arc.a][1], N[arc.a][0])
        r = math.hypot(*N[arc.a])
        n = max(2, int(math.ceil(arc.angle_deg / arc_step_deg)) + 1)
        t = t0 + np.radians(np.linspace(0.0, arc.angle_deg, n))
        pts = np.column_stack([r * np.cos(t), r * np.sin(t)])
        pts[0], pts[-1] = N[arc.a], N[arc.b]
        ta = np.array([-N[arc.a][1], N[arc.a][0]])        # counter-clockwise tangent at a
        tb = np.array([N[arc.b][1], -N[arc.b][0]])        # clockwise tangent at b (leaving b back along the arc)
        edges.append((arc.a, arc.b, pts, ta, tb))
    out_at: dict = {}
    for e, (u, v, _, tu, tv) in enumerate(edges):
        out_at.setdefault(u, []).append((math.atan2(tu[1], tu[0]), e, 0))
        out_at.setdefault(v, []).append((math.atan2(tv[1], tv[0]), e, 1))
    pos = {}
    for k in out_at:
        out_at[k].sort()
        for i, (_, e, d) in enumerate(out_at[k]):
            pos[(e, d)] = (k, i)

    def head(e, d):
        return edges[e][1] if d == 0 else edges[e][0]

    seen, result = set(), []
    for start in pos:
        if start in seen:
            continue
        cyc, he, poly = [], start, []
        while he not in seen:
            seen.add(he)
            e, d = he
            pl = edges[e][2] if d == 0 else edges[e][2][::-1]
            poly.append(pl[:-1])
            v = head(e, d)
            cyc.append(v)
            k, i = pos[(e, 1 - d)]                        # the twin leaves v; take its clockwise neighbour
            _, e2, d2 = out_at[k][i - 1]
            he = (e2, d2)
        P = np.vstack(poly)
        x, y = P[:, 0], P[:, 1]
        area = 0.5 * (np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))
        if area > 0:
            result.append((P, area, cyc))
    return result


def label_regions(m: FemmModel, F: Optional[list] = None) -> np.ndarray:
    """Index into ``faces(m)`` of the region holding each label (the smallest outline containing it; -1: none)."""
    from matplotlib.path import Path as _MPath
    F = faces(m) if F is None else F
    L = np.array([[lb.x, lb.y] for lb in m.labels]) if m.labels else np.zeros((0, 2))
    best = np.full(len(L), -1)
    best_area = np.full(len(L), np.inf)
    for i, (P, area, _) in enumerate(F):
        inside = _MPath(P).contains_points(L) if len(L) else np.zeros(0, bool)
        upd = inside & (area < best_area)
        best[upd], best_area[upd] = i, area
    return best


def _air_piece_labels(m: FemmModel, slot_polys: list, pockets: list) -> list:
    """An "Air" label for every region still without one that lies in a slot (opening, wedge) or a pocket (end
    barriers, V-vertex triangle, slot air of a part-width magnet). The regions come from the exact planar graph,
    and the label sits at the point of largest clearance, so it cannot land on an outline. A region elsewhere is
    left unlabelled for :func:`check_model` to report."""
    from matplotlib.path import Path as _MPath
    F = faces(m)
    has = np.bincount(label_regions(m, F)[label_regions(m, F) >= 0] if m.labels else np.zeros(0, int),
                      minlength=len(F))
    hosts = [("slot_air", k, GROUP_STATOR, _MPath(np.asarray(p, float))) for k, p in enumerate(slot_polys)]
    hosts += [("pocket", k, GROUP_ROTOR, _MPath(np.asarray(p, float))) for k, p in enumerate(pockets)]
    count: dict = {}
    out = []
    for i, (P, area, _) in enumerate(F):
        if has[i]:
            continue
        mp = _MPath(P)
        holes = [Q for j, (Q, a2, _) in enumerate(F) if j != i and a2 < area and mp.contains_point(Q[0])
                 and mp.contains_point(Q.mean(axis=0))]
        try:
            x, y = interior_point(P, holes)
        except ValueError:
            continue
        for name, k, grp, hp in hosts:
            if hp.contains_point((x, y)):
                j = count.get((name, k), 0)
                count[(name, k)] = j + 1
                out.append(Label(x, y, "Air", f"{name}[{k}][{j}]", group=grp))
                break
    return out


def unlabelled_regions(m: FemmModel) -> list:
    """Regions with no block label, and regions with more than one label (FEMM needs exactly one per region;
    the air-gap element's strip carries the "<No Mesh>" label). Each label belongs to the smallest region outline
    containing it."""
    F = faces(m)
    best = label_regions(m, F)
    count = np.bincount(best[best >= 0], minlength=len(F))
    problems = []
    for i, (P, area, cyc) in enumerate(F):
        if count[i] == 1:
            continue
        c = P.mean(axis=0)
        problems.append({"labels": int(count[i]), "area_mm2": float(area), "x": float(c[0]), "y": float(c[1]),
                         "r": float(math.hypot(*c)), "nodes": [int(k) for k in cyc]})
    return problems


def check_model(m: FemmModel) -> list[str]:
    """Problems that would make FEMM fail or mislabel regions ([] when the model is sound)."""
    out = []
    N = np.array(m.nodes)
    # duplicate nodes
    from collections import Counter
    keys = Counter((round(x / SNAP), round(y / SNAP)) for x, y in m.nodes)
    if any(c > 1 for c in keys.values()):
        out.append("duplicate nodes")
    # crossing segments (sampled: bounding-box prefilter)
    segs = [(N[a], N[b]) for a, b, _ in m.segments]
    bb = np.array([[min(p[0], q[0]), max(p[0], q[0]), min(p[1], q[1]), max(p[1], q[1])] for p, q in segs])
    for i, (p, q) in enumerate(segs):
        cand = np.where((bb[:, 0] <= bb[i, 1]) & (bb[:, 1] >= bb[i, 0]) & (bb[:, 2] <= bb[i, 3]) &
                        (bb[:, 3] >= bb[i, 2]))[0]
        for j in cand:
            if j > i and _seg_cross(p, q, *segs[j]):
                out.append(f"segments cross: {m.segments[i][:2]} and {m.segments[j][:2]}")
                break
    # arcs: end points on a common circle about the origin
    for a in m.arcs:
        ra, rb = math.hypot(*N[a.a]), math.hypot(*N[a.b])
        if abs(ra - rb) > 1e-6 or not 0 < a.angle_deg <= 180.0 + 1e-9:
            out.append(f"bad arc {a.a}->{a.b}")
    # every region labelled once (FEMM: "Material properties have not been defined for all regions")
    for f in unlabelled_regions(m):
        what = "no block label" if f["labels"] == 0 else f"{f['labels']} block labels"
        out.append(f"region with {what}: area {f['area_mm2']:.3g} mm2 near ({f['x']:.3f}, {f['y']:.3f}) mm, "
                   f"r = {f['r']:.3f} mm")
    # winding: every phase balanced, conductors match the winding
    pt = m.phase_turns()
    tot = [sum(abs(t) for t in v) for v in pt.values()]
    if len(set(tot)) != 1 or any(sum(v) != 0 for v in pt.values()):
        out.append(f"unbalanced winding turns {tot}")
    return out


def draw_model(m: FemmModel, ax=None, labels: bool = True):
    """Matplotlib drawing of the FEMM geometry (segments, arcs, labels) for review."""
    import matplotlib.pyplot as plt
    if ax is None:
        _, ax = plt.subplots(figsize=(8, 8))
    N = np.array(m.nodes)
    for a, b, grp in m.segments:
        ax.plot(N[[a, b], 0], N[[a, b], 1], color="#52514e" if grp == GROUP_STATOR else "#2a78d6", lw=0.5)
    for arc in m.arcs:
        r = math.hypot(*N[arc.a])
        t0 = math.atan2(N[arc.a][1], N[arc.a][0])
        t = np.linspace(t0, t0 + math.radians(arc.angle_deg), 40)
        col = "#1baf7a" if arc.boundary == "AGE" else ("#e34948" if arc.boundary == "A0" else "#52514e")
        ax.plot(r * np.cos(t), r * np.sin(t), color=col, lw=0.6)
    if labels:
        cols = {"Air": "#9a9893", "Copper": "#eda100"}
        for lb in m.labels:
            c = cols.get(lb.material, "#e87ba4" if lb.region.startswith("magnet") else "#0b0b0b")
            ax.plot(lb.x, lb.y, "+", color=c, ms=4)
            if lb.circuit and lb.region.endswith("[0]"):
                ax.text(lb.x, lb.y, f"{lb.circuit}{'+' if lb.turns > 0 else '-'}", fontsize=5, ha="center",
                        va="bottom", color="#5c4400", clip_on=True)
            if lb.region.startswith("magnet"):
                d = math.radians(lb.magdir)
                ax.annotate("", (lb.x + 3 * math.cos(d), lb.y + 3 * math.sin(d)), (lb.x, lb.y),
                            arrowprops=dict(arrowstyle="->", color="#e34948", lw=0.8))
    ax.set_aspect("equal")
    ax.set_xlabel("x (mm)")
    ax.set_ylabel("y (mm)")
    ax.set_title(f"FEMM model: {m.name} ({len(m.nodes)} nodes, {len(m.segments)} segments, {len(m.arcs)} arcs, "
                 f"{len(m.labels)} labels)", fontsize=9)
    return ax
