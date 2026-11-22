"""DXF export of the lamination outlines (WP29b, D98/D99).

For importing a design into a CAD program (extruded there into stacks; fillets, keyway, interlocks and
weight-reducing holes added there) and for lamination cutting by laser or waterjet, where DXF is the usual input.

* ASCII DXF, AutoCAD R12 (AC1009) entities only: LINE, ARC, CIRCLE. No new dependency. Units mm, 1:1
  (``$INSUNITS`` = 4, ``$MEASUREMENT`` = 1). Arcs counter-clockwise, as the DXF standard requires.
* Layers: ``STATOR_LAMINATION`` (outer circle; bore and slots as one closed outline), ``ROTOR_LAMINATION`` (outer
  circle, pockets as inner outlines, shaft bore), ``MAGNETS``, ``WINDING`` (coil-side areas, optional), ``AXES``
  (d-axis of pole 0 and the phase-A axis, optional). Every outline is closed and the outlines of a layer do not
  overlap, so a CAD program can extrude them.
* **True arcs.** The geometry modules store outlines as sampled polylines (stator arcs 24 points, rotor arcs every
  0.1 deg). :func:`fit_loop` fits circles back to runs of at least 4 points (3 when the circle is concentric with
  the shaft) that lie on a common circle within ``tol`` (1 um), evenly spaced in angle (steps within 1.5 : 1, at
  most 5 deg), and keeps straight runs as lines; anything else stays short lines. Each arc passes exactly through its end points, so consecutive entities join exactly.
* Views: the full machine, or one segment for a polar array in CAD: the stator over one slot pitch (tooth centreline
  to tooth centreline) and the rotor over one pole pitch (q-axis to q-axis, pole 0).
* Coordinates as the drawing (``geometry/draw.py``): x right, y up, stator tooth 0 and rotor pole 0 on +y at rotor
  angle 0; the rotor angle is the MEC's mechanical angle (degrees, clockwise).

Outlines come from the same geometry objects as the drawing, the MEC and the FEMM model (stator slot polygons,
rotor pocket and magnet polygons), so new slot shapes and rotor topologies are exported once they supply those.
The outline is the magnetic design as modelled, not a manufacturing drawing (see the side note).
"""

from __future__ import annotations

import datetime as _dt
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Optional

import numpy as np

from fluxpathsim.geometry.stator import rotate

TOL_MM = 1e-3                    # arc / line fitting tolerance (1 um)
ON_CIRCLE_MM = 1e-6              # a polygon point this close to a circle lies on it
ARC_STEP = math.radians(0.1)     # sampling of the arcs this module adds (bore between slots, segment edges)
MAX_ARC_STEP = math.radians(5.0)  # a fitted arc's samples are at most this far apart (corners of a rectangle or an
                                  # isosceles trapezoid lie on a circle too, but far apart: they stay lines)
EVEN_STEP = 1.5                   # largest / smallest angular step of a fitted arc's samples

LAYERS = {                       # name: AutoCAD colour index
    "STATOR_LAMINATION": 7,      # white / black
    "ROTOR_LAMINATION": 5,       # blue
    "MAGNETS": 1,                # red
    "WINDING": 30,               # orange
    "AXES": 8,                   # grey
}
PARTS = ("stator", "rotor", "magnets", "winding", "axes")
DEFAULT_PARTS = ("stator", "rotor", "magnets")
VIEWS = ("full", "segment")
PART_LAYER = {"stator": "STATOR_LAMINATION", "rotor": "ROTOR_LAMINATION", "magnets": "MAGNETS",
              "winding": "WINDING", "axes": "AXES"}


class DxfExportError(ValueError):
    """A message for the user (bad design or option)."""


# ---------------------------------------------------------------------------
# Entities
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Line:
    p0: tuple
    p1: tuple
    layer: str = "0"

    def points(self, step_deg: float = 0.0) -> np.ndarray:
        return np.array([self.p0, self.p1], float)


@dataclass(frozen=True)
class Arc:
    """Counter-clockwise from ``start_deg`` to ``end_deg`` (degrees from +x), as DXF."""
    center: tuple
    r: float
    start_deg: float
    end_deg: float
    layer: str = "0"

    @property
    def sweep_deg(self) -> float:
        return (self.end_deg - self.start_deg) % 360.0 or 360.0

    def endpoints(self) -> tuple:
        cx, cy = self.center
        a0, a1 = math.radians(self.start_deg), math.radians(self.end_deg)
        return ((cx + self.r * math.cos(a0), cy + self.r * math.sin(a0)),
                (cx + self.r * math.cos(a1), cy + self.r * math.sin(a1)))

    def points(self, step_deg: float = 0.05) -> np.ndarray:
        n = max(2, int(math.ceil(self.sweep_deg / step_deg)) + 1)
        t = np.radians(self.start_deg + np.linspace(0.0, self.sweep_deg, n))
        return np.column_stack([self.center[0] + self.r * np.cos(t), self.center[1] + self.r * np.sin(t)])


@dataclass(frozen=True)
class Circle:
    center: tuple
    r: float
    layer: str = "0"

    def points(self, step_deg: float = 0.05) -> np.ndarray:
        n = int(math.ceil(360.0 / step_deg))
        t = np.linspace(0.0, 2 * math.pi, n, endpoint=False)
        return np.column_stack([self.center[0] + self.r * np.cos(t), self.center[1] + self.r * np.sin(t)])


def _with_layer(e, layer):
    return type(e)(**{**e.__dict__, "layer": layer})


# ---------------------------------------------------------------------------
# Arc fitting
# ---------------------------------------------------------------------------

def circle_through(a, b, c) -> Optional[tuple]:
    """Centre and radius of the circle through three points (None if they are collinear)."""
    ax, ay = a
    bx, by = b
    cx, cy = c
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if d == 0.0:
        return None
    a2, b2, c2 = ax * ax + ay * ay, bx * bx + by * by, cx * cx + cy * cy
    ux = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
    uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
    return (ux, uy), math.hypot(ax - ux, ay - uy)


def _line_ok(Q: np.ndarray, tol: float) -> bool:
    a, b = Q[0], Q[-1]
    d = b - a
    L = math.hypot(*d)
    if L == 0.0:
        return False
    if len(Q) == 2:
        return True
    off = np.abs(d[0] * (Q[1:-1, 1] - a[1]) - d[1] * (Q[1:-1, 0] - a[0])) / L
    t = ((Q[1:-1] - a) @ d) / (L * L)
    return bool(np.all(off <= tol) and np.all((t > 0) & (t < 1)))


def _arc_fit(Q: np.ndarray, tol: float, r_max: float, min_points: int) -> Optional[tuple]:
    """(centre, r, sweep in rad, signed) if all points of Q lie on one circular arc within tol, else None.
    The circle passes exactly through Q[0] and Q[-1]; a centre within 1e-6 mm of the origin is snapped to it
    when both end points are at the same radius (the arcs concentric with the shaft)."""
    n = len(Q)
    if n < 3:
        return None
    fit = circle_through(Q[0], Q[n // 2], Q[-1])
    if fit is None:
        return None
    (cx, cy), r = fit
    if not r <= r_max:
        return None
    r0, r1 = math.hypot(*Q[0]), math.hypot(*Q[-1])
    concentric = math.hypot(cx, cy) < 1e-6 and abs(r0 - r1) < 1e-9
    if concentric:
        cx, cy, r = 0.0, 0.0, 0.5 * (r0 + r1)
    if n < (3 if concentric else min_points):
        return None
    rel = Q - (cx, cy)
    if np.max(np.abs(np.hypot(rel[:, 0], rel[:, 1]) - r)) > tol:
        return None
    ang = np.unwrap(np.arctan2(rel[:, 1], rel[:, 0]))
    step = np.diff(ang)
    a_step = np.abs(step)
    if not (np.all(step > 0) or np.all(step < 0)) or a_step.max() > MAX_ARC_STEP:
        return None
    if a_step.max() > EVEN_STEP * a_step.min():     # sampled arcs are evenly spaced in angle; a shallow kinked
        return None                                 # polyline can pass through a circle at uneven steps
    sweep = float(ang[-1] - ang[0])
    if abs(sweep) >= 2 * math.pi - 1e-9:
        return None
    return (cx, cy), r, sweep


def _grow(ok, i: int, m: int, first: int) -> int:
    """Largest j in [first, m - 1] with ok(i, j) true, assuming ok is (nearly) monotone in j; i if none."""
    if first > m - 1 or not ok(i, first):
        return i
    lo, step = first, 1
    while True:
        hi = min(m - 1, lo + step)
        if hi == lo:
            return lo
        if ok(i, hi):
            lo, step = hi, step * 2
        else:
            break
    while hi - lo > 1:                               # ok(lo) true, ok(hi) false
        mid = (lo + hi) // 2
        if ok(i, mid):
            lo = mid
        else:
            hi = mid
    return lo


def fit_chain(Q, tol: float = TOL_MM, r_max: float = 1e4, min_arc_points: int = 4) -> list:
    """Entities (Line / Arc, layer "0") along the open polyline Q, in order, joined end to end exactly."""
    Q = np.asarray(Q, float)
    m = len(Q)
    out = []
    i = 0
    line_ok = lambda a, b: _line_ok(Q[a:b + 1], tol)
    arc_ok = lambda a, b: _arc_fit(Q[a:b + 1], tol, r_max, min_arc_points) is not None
    while i < m - 1:
        j_line = _grow(line_ok, i, m, i + 1)
        j_arc = _grow(arc_ok, i, m, i + max(2, min_arc_points - 1))
        if j_arc == i and i + 2 < m and arc_ok(i, i + 2):          # three points: concentric arcs only
            j_arc = i + 2
        if j_arc >= j_line and j_arc > i:          # tie: a short sampled arc is also a line within tol
            (cx, cy), r, sweep = _arc_fit(Q[i:j_arc + 1], tol, r_max, min_arc_points)
            a0 = math.degrees(math.atan2(Q[i][1] - cy, Q[i][0] - cx))
            a1 = math.degrees(math.atan2(Q[j_arc][1] - cy, Q[j_arc][0] - cx))
            if sweep < 0:
                a0, a1 = a1, a0
            out.append(Arc((cx, cy), r, a0 % 360.0, a1 % 360.0))
            i = j_arc
        else:
            j = max(j_line, i + 1)
            out.append(Line(tuple(Q[i]), tuple(Q[j])))
            i = j
    return out


def _corner_index(P: np.ndarray) -> int:
    """Index of the sharpest corner of a closed polygon (a natural place to start fitting)."""
    u = P - np.roll(P, 1, axis=0)
    v = np.roll(P, -1, axis=0) - P
    cross = u[:, 0] * v[:, 1] - u[:, 1] * v[:, 0]
    dot = (u * v).sum(axis=1)
    return int(np.argmax(np.abs(np.arctan2(cross, dot))))


def fit_loop(P, tol: float = TOL_MM, r_max: float = 1e4, min_arc_points: int = 4) -> list:
    """Entities for the closed polygon P (last point not repeated): a CIRCLE if every point lies on one circle,
    otherwise lines and arcs starting at the sharpest corner."""
    P = np.asarray(P, float)
    if len(P) > 1 and np.allclose(P[0], P[-1], atol=1e-12, rtol=0):
        P = P[:-1]
    keep = np.r_[True, np.hypot(*np.diff(P, axis=0).T) > 1e-9]          # drop repeated points
    P = P[keep]
    n = len(P)
    if n >= 4:
        fit = circle_through(P[0], P[n // 3], P[(2 * n) // 3])
        if fit is not None and fit[1] <= r_max:
            (cx, cy), r = fit
            if math.hypot(cx, cy) < 1e-6:
                cx, cy, r = 0.0, 0.0, float(np.mean(np.hypot(P[:, 0], P[:, 1])))
            ang = np.arctan2(P[:, 1] - cy, P[:, 0] - cx)
            gaps = np.diff(np.sort(ang), append=np.sort(ang)[0] + 2 * math.pi)
            if (np.max(np.abs(np.hypot(P[:, 0] - cx, P[:, 1] - cy) - r)) <= tol
                    and np.max(gaps) <= MAX_ARC_STEP):
                return [Circle((cx, cy), r)]
    s = _corner_index(P)
    P = np.roll(P, -s, axis=0)
    return fit_chain(np.vstack([P, P[:1]]), tol, r_max, min_arc_points)


# ---------------------------------------------------------------------------
# Outlines
# ---------------------------------------------------------------------------

def _ang(p) -> float:
    """Angle from +y towards +x (the geometry modules' convention)."""
    return math.atan2(p[0], p[1])


def _arc_pts(r: float, t0: float, t1: float) -> np.ndarray:
    """Points from angle t0 to t1 (from +y towards +x), both ends included, about every 0.1 deg."""
    n = max(4, int(math.ceil(abs(t1 - t0) / ARC_STEP)) + 1)
    t = np.linspace(t0, t1, n)
    return np.column_stack([r * np.sin(t), r * np.cos(t)])


def _wrap(a: float, ref: float) -> float:
    """a shifted by whole turns to lie within pi of ref."""
    return ref + (a - ref + math.pi) % (2 * math.pi) - math.pi


@dataclass
class _Mouth:
    t_first: float          # angle where the outline leaves the circle (smaller angle)
    t_last: float           # angle where it returns
    chain: np.ndarray       # off-circle chain from the first corner to the last corner


def _mouth(poly, R: float) -> Optional[_Mouth]:
    """The part of a cut-out polygon that opens onto the circle of radius R (slot mouth), or None if it does
    not touch the circle (an inner hole)."""
    P = np.asarray(poly, float)
    if np.allclose(P[0], P[-1]):
        P = P[:-1]
    on = np.abs(np.hypot(P[:, 0], P[:, 1]) - R) < ON_CIRCLE_MM
    if on.sum() < 2:
        return None
    if on.all():
        raise DxfExportError("A cut-out lies entirely on a circle.")
    n = len(P)
    s = int(np.argmin(on))                     # an off-circle point: start there so the on-run is contiguous
    P, on = np.roll(P, -s, axis=0), np.roll(on, -s)
    idx = np.flatnonzero(on)
    if np.any(np.diff(idx) != 1):
        raise DxfExportError("A cut-out touches a circle in more than one place.")
    a, b = int(idx[0]), int(idx[-1])           # the run on the circle is P[a..b]
    chain = np.vstack([P[b:], P[:a + 1]])      # off the circle: from P[b] round to P[a]
    tb, ta = _ang(P[b]), _ang(P[a])
    ta = _wrap(ta, tb)
    if ta < tb:                                # chain must start at the smaller angle
        chain = chain[::-1]
        ta, tb = tb, ta
    return _Mouth(tb, ta, chain)


def ring_with_mouths(R: float, cutouts: Iterable, t0: Optional[float] = None,
                     t1: Optional[float] = None) -> tuple[np.ndarray, list]:
    """The circle of radius R with every cut-out that opens onto it merged in (stator bore and slots), as one
    point loop; cut-outs that do not touch the circle are returned as holes. With t0, t1: only the open chain from
    angle t0 to t1 (a segment), taking the cut-outs whose mouths lie inside."""
    mouths, holes = [], []
    for c in cutouts:
        mo = _mouth(c, R)
        if mo is None:
            holes.append(np.asarray(c, float))
        else:
            mouths.append(mo)
    if t0 is None:
        mouths.sort(key=lambda m: m.t_first % (2 * math.pi))
        if not mouths:
            return _arc_pts(R, 0.0, 2 * math.pi)[:-1], holes
        pts = []
        for i, mo in enumerate(mouths):
            nxt = mouths[(i + 1) % len(mouths)]
            pts.append(mo.chain[:-1])
            t_a = mo.t_last
            t_b = _wrap(nxt.t_first, t_a + math.pi)        # next mouth, going on in increasing angle
            if t_b <= t_a:
                t_b += 2 * math.pi
            pts.append(_arc_pts(R, t_a, t_b)[:-1])
        return np.vstack(pts), holes
    mid = 0.5 * (t0 + t1)
    inside = []
    for mo in mouths:
        tf = _wrap(mo.t_first, mid)
        tl = tf + (mo.t_last - mo.t_first)
        if t0 - 1e-12 <= tf and tl <= t1 + 1e-12:
            inside.append((tf, tl, mo))
        elif tl > t0 and tf < t1:
            raise DxfExportError("A slot or pocket crosses the segment edge.")
    inside.sort(key=lambda x: x[0])
    pts, t = [], t0
    for tf, tl, mo in inside:
        pts.append(_arc_pts(R, t, tf)[:-1])
        pts.append(mo.chain[:-1])
        t = tl
    pts.append(_arc_pts(R, t, t1))
    return np.vstack(pts), holes


@dataclass
class Outlines:
    """Closed point loops per layer (each loop: an (n, 2) array, last point not repeated) and open axis lines."""
    loops: dict = field(default_factory=dict)          # layer -> [loop]
    lines: dict = field(default_factory=dict)          # layer -> [(p0, p1)]
    info: dict = field(default_factory=dict)

    def add(self, layer: str, loop) -> None:
        self.loops.setdefault(layer, []).append(np.asarray(loop, float))


def _segment_loop(R_out: float, R_in: float, t0: float, t1: float, inner_chain: Optional[np.ndarray] = None
                  ) -> np.ndarray:
    """Annular segment from angle t0 to t1: inner chain (or arc R_in) from t0 to t1, out along the edge, outer arc
    back from t1 to t0."""
    inner = _arc_pts(R_in, t0, t1) if inner_chain is None else inner_chain
    return np.vstack([inner, _arc_pts(R_out, t1, t0)])


def lamination_outlines(design, parts: Iterable[str] = DEFAULT_PARTS, view: str = "full",
                        rotor_angle_deg: float = 0.0) -> Outlines:
    """Outline loops of the chosen parts (see module docstring). Raises :class:`DxfExportError`."""
    from fluxpathsim.model import derived

    parts = tuple(parts)
    bad = [p for p in parts if p not in PARTS]
    if bad:
        raise DxfExportError(f"Unknown part(s) {bad}; choose from {list(PARTS)}.")
    if not parts:
        raise DxfExportError("Choose at least one part to export.")
    if view not in VIEWS:
        raise DxfExportError(f"Unknown view '{view}' (use 'full' or 'segment').")
    der = derived(design)
    st, ro = der.stator, der.rotor
    need_st = any(p in parts for p in ("stator", "winding"))
    need_ro = any(p in parts for p in ("rotor", "magnets"))
    if need_st and st is None:
        raise DxfExportError("The stator geometry is invalid; fix the stator inputs first (see the errors list).")
    if (need_ro or "axes" in parts) and ro is None:
        raise DxfExportError("The rotor geometry is invalid; fix the rotor inputs first (see the errors list).")
    th = math.radians(float(rotor_angle_deg))
    out = Outlines()
    seg = view == "segment"

    if need_st:
        s = st.inputs
        Q, tau = s.Q, s.tau
        slots = range(1) if seg else range(Q)
        if "stator" in parts:
            cut = [st.slot_polygon(k) for k in range(Q)]
            if seg:
                chain, holes = ring_with_mouths(s.Ri, cut[:1], 0.0, tau)
                out.add("STATOR_LAMINATION", _segment_loop(s.Ro, s.Ri, 0.0, tau, chain))
            else:
                inner, holes = ring_with_mouths(s.Ri, cut)
                out.add("STATOR_LAMINATION", _arc_pts(s.Ro, 0.0, 2 * math.pi)[:-1])
                out.add("STATOR_LAMINATION", inner)
            for h in holes:                                   # closed slots (not used by v1 slot shapes)
                if not seg or _ang(h.mean(axis=0)) % (2 * math.pi) < tau:
                    out.add("STATOR_LAMINATION", h)
        if "winding" in parts:
            bars = getattr(der.winding, "bars", None)               # bar slots: each bar's copper outline (D108)
            for k in slots:
                for poly in (st.bar_polygons(k, bars) if bars is not None else [st.winding_polygon(k)]):
                    out.add("WINDING", poly)
        out.info["stator_window_deg"] = (0.0, math.degrees(tau)) if seg else None

    if need_ro:
        r = ro.inputs
        pitch = 2 * math.pi / r.poles
        poles = range(1) if seg else range(r.poles)
        R = lambda p: rotate(p, th)
        R_lam = ro.R_iron_mm                         # surface magnets (WP36): the lamination ends under the magnets
        if "rotor" in parts:
            if seg:
                t0, t1 = th - pitch / 2, th + pitch / 2
                out.add("ROTOR_LAMINATION", _segment_loop(R_lam, r.Rsh, t0, t1))
            else:
                out.add("ROTOR_LAMINATION", _arc_pts(R_lam, 0.0, 2 * math.pi)[:-1])
                out.add("ROTOR_LAMINATION", _arc_pts(r.Rsh, 0.0, 2 * math.pi)[:-1])
            for k in (() if ro.spm is not None else poles):   # SPM: no pockets (the air between magnets is outside)
                for p in ro.pocket_polygons(k):
                    p = R(p)
                    if np.max(np.hypot(p[:, 0], p[:, 1])) > r.Rr - ON_CIRCLE_MM:
                        raise DxfExportError("A rotor pocket reaches the rotor surface; not supported by the DXF "
                                             "export yet.")
                    if seg:
                        ang = np.array([_wrap(_ang(q), th) for q in p])
                        if ang.min() < th - pitch / 2 - 1e-12 or ang.max() > th + pitch / 2 + 1e-12:
                            raise DxfExportError("A rotor pocket crosses the pole-pitch edge.")
                    out.add("ROTOR_LAMINATION", p)
        if "magnets" in parts:
            for k in poles:
                for p in ro.magnet_polygons(k):
                    out.add("MAGNETS", R(p))
        out.info["rotor_window_deg"] = ((math.degrees(th - pitch / 2), math.degrees(th + pitch / 2))
                                        if seg else None)

    if "axes" in parts:
        R_out = st.inputs.Ro if st is not None else ro.inputs.Rr
        d = (R_out * math.sin(th), R_out * math.cos(th))
        out.lines.setdefault("AXES", []).append(((0.0, 0.0), d))
        out.info["d_axis_deg"] = math.degrees(th)
        try:
            from fluxpathsim.mec.builder import build_stator_part
            phi_A = build_stator_part(design).phi_A
        except Exception:                                    # pragma: no cover - winding invalid: d-axis only
            phi_A = None
        if phi_A is not None:
            out.lines["AXES"].append(((0.0, 0.0), (R_out * math.sin(phi_A), R_out * math.cos(phi_A))))
            out.info["phase_A_axis_deg"] = math.degrees(phi_A)
    out.info.update(view=view, rotor_angle_deg=float(rotor_angle_deg), parts=parts)
    return out


def outline_entities(outl: Outlines, tol: float = TOL_MM) -> list:
    """DXF entities (with layers) for the outline loops and axis lines."""
    ents = []
    for layer, loops in outl.loops.items():
        for P in loops:
            ents += [_with_layer(e, layer) for e in fit_loop(P, tol)]
    for layer, lines in outl.lines.items():
        ents += [Line(tuple(map(float, a)), tuple(map(float, b)), layer) for a, b in lines]
    return ents


# ---------------------------------------------------------------------------
# DXF writer and reader
# ---------------------------------------------------------------------------

def _f(v: float) -> str:
    s = f"{float(v):.10f}".rstrip("0")
    return s + "0" if s.endswith(".") else s


def dxf_text(entities: list, layers: Optional[dict] = None, comment: str = "") -> str:
    """ASCII DXF (AutoCAD R12) with the given entities. ``layers``: name -> colour (default :data:`LAYERS`).
    ``comment``: optional 999 comment lines at the top (not used by :func:`export_dxf`)."""
    layers = dict(LAYERS if layers is None else layers)
    for e in entities:
        layers.setdefault(e.layer, 7)
    pts = [p for e in entities for p in e.points(1.0)] or [(0.0, 0.0)]
    P = np.asarray(pts, float)
    lo, hi = P.min(axis=0), P.max(axis=0)
    L: list[str] = []

    def g(code, value):
        L.append(f"{code:>3}")
        L.append(value if isinstance(value, str) else _f(value) if isinstance(value, float) else str(value))

    if comment:
        for line in comment.splitlines():
            g(999, line)
    g(0, "SECTION"); g(2, "HEADER")
    g(9, "$ACADVER"); g(1, "AC1009")
    g(9, "$INSUNITS"); g(70, 4)
    g(9, "$MEASUREMENT"); g(70, 1)
    g(9, "$EXTMIN"); g(10, float(lo[0])); g(20, float(lo[1])); g(30, 0.0)
    g(9, "$EXTMAX"); g(10, float(hi[0])); g(20, float(hi[1])); g(30, 0.0)
    g(0, "ENDSEC")
    g(0, "SECTION"); g(2, "TABLES")
    g(0, "TABLE"); g(2, "LTYPE"); g(70, 1)
    g(0, "LTYPE"); g(2, "CONTINUOUS"); g(70, 0); g(3, "Solid line"); g(72, 65); g(73, 0); g(40, 0.0)
    g(0, "ENDTAB")
    g(0, "TABLE"); g(2, "LAYER"); g(70, len(layers) + 1)
    for name, col in [("0", 7)] + [(k, v) for k, v in layers.items() if k != "0"]:
        g(0, "LAYER"); g(2, name); g(70, 0); g(62, int(col)); g(6, "CONTINUOUS")
    g(0, "ENDTAB")
    g(0, "ENDSEC")
    g(0, "SECTION"); g(2, "ENTITIES")
    for e in entities:
        if isinstance(e, Line):
            g(0, "LINE"); g(8, e.layer)
            g(10, float(e.p0[0])); g(20, float(e.p0[1])); g(30, 0.0)
            g(11, float(e.p1[0])); g(21, float(e.p1[1])); g(31, 0.0)
        elif isinstance(e, Arc):
            g(0, "ARC"); g(8, e.layer)
            g(10, float(e.center[0])); g(20, float(e.center[1])); g(30, 0.0)
            g(40, float(e.r)); g(50, float(e.start_deg)); g(51, float(e.end_deg))
        elif isinstance(e, Circle):
            g(0, "CIRCLE"); g(8, e.layer)
            g(10, float(e.center[0])); g(20, float(e.center[1])); g(30, 0.0)
            g(40, float(e.r))
        else:                                                   # pragma: no cover
            raise TypeError(type(e))
    g(0, "ENDSEC")
    g(0, "EOF")
    return "\n".join(L) + "\n"


def read_dxf(path_or_text) -> dict:
    """Small reader for the entities this module writes (LINE, ARC, CIRCLE): {"header": {...}, "layers": {name:
    colour}, "entities": [...]}. Not a general DXF reader."""
    text = str(path_or_text)
    if "\n" not in text:
        text = Path(text).read_text(encoding="utf-8")
    raw = text.splitlines()
    pairs = [(int(raw[i].strip()), raw[i + 1].strip()) for i in range(0, len(raw) - 1, 2)]
    header, layers, ents = {}, {}, []
    section, cur, var = None, None, None

    def flush():
        if cur is None:
            return
        kind, d = cur
        lay = d.get(8, "0")
        num = lambda c: float(d[c])
        if kind == "LINE":
            ents.append(Line((num(10), num(20)), (num(11), num(21)), lay))
        elif kind == "ARC":
            ents.append(Arc((num(10), num(20)), num(40), num(50), num(51), lay))
        elif kind == "CIRCLE":
            ents.append(Circle((num(10), num(20)), num(40), lay))
        elif kind == "LAYER":
            layers[d.get(2)] = int(d.get(62, 7))

    for code, val in pairs:
        if code == 0:
            flush()
            cur = None
            if val == "SECTION":
                section = "?"
                continue
            if val == "ENDSEC":
                section = None
                continue
            if section in ("ENTITIES", "TABLES") and val in ("LINE", "ARC", "CIRCLE", "LAYER"):
                cur = (val, {})
            elif section == "ENTITIES" and val not in ("ENDSEC", "EOF"):
                raise ValueError(f"Unsupported DXF entity {val}")
            continue
        if code == 2 and section == "?":
            section = val
            continue
        if section == "HEADER":
            if code == 9:
                var = val
            elif var is not None:
                header.setdefault(var, {})[code] = val
            continue
        if cur is not None and code not in cur[1]:
            cur[1][code] = val
    flush()
    return {"header": header, "layers": layers, "entities": ents}


def _endpoints(e) -> Optional[tuple]:
    if isinstance(e, Line):
        return e.p0, e.p1
    if isinstance(e, Arc):
        return e.endpoints()
    return None


def chain_loops(entities: list, tol: float = 1e-6) -> tuple[list, list]:
    """Join entities end to end into closed loops. Returns (loops, open_chains); each loop is a dense point loop
    (arcs sampled at 0.05 deg) and a CIRCLE is a loop of its own."""
    loops, pending = [], []
    for e in entities:
        if isinstance(e, Circle):
            loops.append(e.points())
        else:
            pending.append(e)
    used = [False] * len(pending)
    ends = [np.asarray(_endpoints(e), float) for e in pending]
    open_chains = []
    for i0 in range(len(pending)):
        if used[i0]:
            continue
        used[i0] = True
        pts = [pending[i0].points()]
        start, cur = ends[i0][0], ends[i0][1]
        closed = False
        while True:
            if np.hypot(*(cur - start)) < tol and len(pts) > 1:
                closed = True
                break
            nxt = None
            for j in range(len(pending)):
                if used[j]:
                    continue
                if np.hypot(*(ends[j][0] - cur)) < tol:
                    nxt, rev = j, False
                    break
                if np.hypot(*(ends[j][1] - cur)) < tol:
                    nxt, rev = j, True
                    break
            if nxt is None:
                break
            used[nxt] = True
            q = pending[nxt].points()
            pts.append(q[::-1] if rev else q)
            cur = ends[nxt][0] if rev else ends[nxt][1]
        P = np.vstack([p[:-1] for p in pts])
        (loops if closed else open_chains).append(P)
    return loops, open_chains


def loop_area(P) -> float:
    P = np.asarray(P, float)
    x, y = P[:, 0], P[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


# ---------------------------------------------------------------------------
# Export
# ---------------------------------------------------------------------------

@dataclass
class DxfExportResult:
    dxf_path: Path
    note_path: Optional[Path]
    view: str
    rotor_angle_deg: float
    parts: tuple
    counts: dict                  # layer -> {"LINE": n, "ARC": n, "CIRCLE": n, "outlines": n}
    info: dict = field(default_factory=dict)

    @property
    def n_entities(self) -> int:
        return sum(c["LINE"] + c["ARC"] + c["CIRCLE"] for c in self.counts.values())


def export_dxf(design, path, parts: Iterable[str] = DEFAULT_PARTS, view: str = "full",
               rotor_angle_deg: float = 0.0, note: bool = True, tol: float = TOL_MM) -> DxfExportResult:
    """Write the lamination outlines of ``design`` to ``path`` (``.dxf`` added if missing) and, with ``note``, a side
    note ``<name>.dxf.txt``. ``parts``: any of "stator", "rotor", "magnets", "winding", "axes". ``view``: "full" or
    "segment" (stator one slot pitch, rotor one pole pitch). Raises :class:`DxfExportError` with a message for the
    user."""
    from fluxpathsim.model import check

    errors = [i for i in check(design) if getattr(i, "level", "") == "error"]
    geo_errors = [e for e in errors if str(getattr(e, "field", "")).split(".")[0] in ("stator", "rotor")]
    if geo_errors:
        raise DxfExportError("The design has geometry errors: " +
                             "; ".join(getattr(e, "message", str(e)) for e in geo_errors))
    path = Path(path)
    if path.suffix.lower() != ".dxf":
        path = path.with_name(path.name + ".dxf")
    outl = lamination_outlines(design, parts, view, rotor_angle_deg)
    ents = outline_entities(outl, tol)
    counts = {}
    for layer in [l for l in LAYERS if l in outl.loops or l in outl.lines]:
        c = {"LINE": 0, "ARC": 0, "CIRCLE": 0, "outlines": len(outl.loops.get(layer, []))}
        for e in ents:
            if e.layer == layer:
                c[type(e).__name__.upper()] += 1
        counts[layer] = c
    # no 999 comment line: standard, but some older importers stop on it; the side note carries the provenance
    path.write_text(dxf_text(ents, {k: LAYERS[k] for k in counts}), encoding="ascii", errors="replace")
    res = DxfExportResult(path, None, view, float(rotor_angle_deg), tuple(parts), counts, dict(outl.info))
    if note:
        res.note_path = path.with_name(path.name + ".txt")
        res.note_path.write_text(side_note(design, res), encoding="utf-8")
    return res


def key_dimensions(design) -> list:
    """(label, value, unit) rows for the side note."""
    from fluxpathsim.model import derived
    s, r = design.stator, design.rotor
    der = derived(design)
    rows = [("Stator outer diameter Dso", s.Dso_mm, "mm"), ("Stator bore diameter Dsi", s.Dsi_mm, "mm"),
            ("Rotor outer diameter Dr", s.Dsi_mm - 2 * s.g_mm, "mm"), ("Shaft (rotor bore) diameter", r.Dsh_mm, "mm"),
            ("Air gap g", s.g_mm, "mm"), ("Stack length", s.L_mm, "mm"), ("Slots Q", s.Q, ""),
            ("Poles", design.winding.poles, ""), ("Tooth width wt", s.wt_mm, "mm"),
            ("Slot opening bso", s.bso_mm, "mm"), ("Tooth-tip height hto", s.hto_mm, "mm")]
    hy = s.hy_mm if s.hy_mm is not None else getattr(der, "hy_mm", None)
    if hy is not None:
        rows.append(("Stator yoke hy", hy, "mm"))
    ro = der.rotor
    if ro is not None and ro.magnets:
        m = ro.magnets[0]
        rows.append(("Magnet (each piece)", f"{m.lm:.6g} x {m.wm:.6g}", "mm"))
        rows.append(("Magnet pieces", f"{len(ro.magnets)} per pole, {len(ro.magnets) * design.winding.poles} in all",
                     ""))
    if ro is not None and ro.spm is not None:                  # surface magnets (WP36)
        sm = ro.spm
        rows[2] = ("Rotor outer diameter Dr (over the sleeve)", s.Dsi_mm - 2 * s.g_mm, "mm")
        rows.append(("Rotor lamination outer diameter", 2 * sm.Rbi, "mm"))
        rows.append(("Magnet arc (each)", f"{math.degrees(2 * sm.theta_m):.6g} deg, {sm.magnetization}", ""))
        rows.append(("Retaining sleeve", sm.sleeve, "mm"))
    elif ro is not None:
        rows.append(("Bridge thickness tb", r.tb_mm, "mm"))
    return rows


def side_note(design, res: DxfExportResult) -> str:
    from fluxpathsim import __version__
    L: list[str] = []
    w = L.append
    w(f"DXF outlines exported by FluxPathSim {__version__} on {_dt.datetime.now():%Y-%m-%d %H:%M}")
    w("")
    w(f"Design       {design.name}")
    w(f"DXF file     {res.dxf_path.name}  (ASCII DXF, AutoCAD R12 entities LINE / ARC / CIRCLE; units mm, scale 1:1)")
    if res.view == "full":
        w("View         full machine")
    else:
        w("View         one segment for a polar array in CAD:")
        if res.info.get("stator_window_deg"):
            a, b = res.info["stator_window_deg"]
            w(f"               stator: one slot pitch, tooth centreline to tooth centreline ({a:g} to {b:.6g} deg); "
              f"array {design.stator.Q} times")
        if res.info.get("rotor_window_deg"):
            a, b = res.info["rotor_window_deg"]
            w(f"               rotor: one pole pitch, q-axis to q-axis ({a:.6g} to {b:.6g} deg); array "
              f"{design.winding.poles} times (magnetization alternates; the outline does not)")
        w("               (angles from +y towards +x, i.e. clockwise)")
    w(f"Rotor angle  {res.rotor_angle_deg:g} deg mechanical (pole 0's d-axis from +y towards +x)")
    w("Frame        x right, y up, origin on the shaft axis; stator tooth 0 and rotor pole 0 on +y at rotor angle 0")
    w("")
    w("Layers")
    desc = {"STATOR_LAMINATION": "outer circle; bore with the slots as one closed outline",
            "ROTOR_LAMINATION": "outer circle, magnet pockets as inner outlines, shaft bore",
            "MAGNETS": "magnet cross-sections (inside the pockets)",
            "WINDING": "coil-side (winding) areas of the slots",
            "AXES": "d-axis of pole 0 and the phase-A axis (lines from the centre)"}
    for layer, c in res.counts.items():
        ent = ", ".join(f"{c[k]} {k.lower()}{'s' if c[k] != 1 else ''}" for k in ("LINE", "ARC", "CIRCLE") if c[k])
        w(f"  {layer:<19} {desc[layer]}")
        w(f"  {'':<19} {c['outlines']} closed outline(s); {ent}")
    if "AXES" in res.counts:
        ax = f"d-axis {res.info.get('d_axis_deg', 0):.6g} deg"
        if "phase_A_axis_deg" in res.info:
            ax += f", phase-A axis {res.info['phase_A_axis_deg']:.6g} deg"
        w(f"  {'':<19} {ax}")
    w("")
    w("Key dimensions")
    for label, v, unit in key_dimensions(design):
        vs = f"{v:.6g}" if isinstance(v, (int, float)) else str(v)
        w(f"  {label:<30} {vs} {unit}".rstrip())
    w("")
    w("Important")
    w("  This is the magnetic design as modelled, not a manufacturing drawing. Corners are sharp where tooling")
    w("  needs radii; there is no keyway, interlock, rivet or bolt hole, weld groove, weight-reducing hole,")
    w("  tolerance or kerf allowance. Magnets are drawn at their nominal size, without clearance to the pocket.")
    w("  Add these in the CAD program before cutting laminations.")
    w("")
    w(f"Outlines are fitted to true arcs and lines within {TOL_MM * 1000:g} um of the program's geometry.")
    return "\n".join(L) + "\n"
