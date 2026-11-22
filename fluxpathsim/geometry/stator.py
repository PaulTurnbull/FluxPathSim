"""Stator geometry: slot profile, tooth and yoke regions for the MEC (WP04).

Slot shape v1 (decision D5): parallel-sided teeth, trapezoidal slot, flat
bottom, tooth tip of height ``hto`` with a fixed 30 degree wedge.

Coordinates
-----------
*Slot frame*: origin at the machine centre, +y along the slot centreline,
+x tangential. *Tooth frame*: the same with +y along a tooth centreline.
Slot k and tooth k are centred at angles (k + 1/2) tau and k tau from the
global +y axis (tau = 2 pi / Q), measured towards +x. All lengths in mm.

Slot profile (slot frame, symmetric in x)
------------------------------------------
1. Opening: x = +-bso/2 from the bore circle up to y_t = R_i + hto.
2. Wedge: faces rise from (+-bso/2, y_t) at 30 degrees from tangential until
   they meet the tooth sides at (+-x_w, y_w).
3. Winding region: between the tooth sides, from y_w up to the flat bottom at
   y_b = R_o - hy (so ``hy`` is the minimum yoke thickness, at the slot centre).

The tooth side facing slot k is the line at distance wt/2 from the tooth
centreline; in the slot frame its half-width is x(y) = y tan(a) - wt / (2 cos a),
a = tau / 2.

MEC regions (per tooth / per slot pitch)
----------------------------------------
* Tooth tip: from the bore to the wedge corners (at least hto along the tooth
  centreline, which matters only for very wide teeth on a small bore). Radial reluctance uses the
  equivalent width w_eq = l / integral(ds / w(s)) along the tooth centreline,
  so l / (mu w_eq L) is the exact 1-D reluctance of the tapered tip.
* Tooth body: width wt, from the wedge corners to the slot-bottom corners.
* Yoke segment: tangential, between adjacent tooth centrelines, length
  tau * r_ym with r_ym the mean yoke radius at the slot centre. ``hy`` is the
  yoke thickness at the slot centre (spec §3.2); a flat bottom makes the yoke
  thinner towards the slot corners, so the branch width is the exact 1-D
  equivalent (harmonic mean of the radial thickness over the slot pitch) and
  the corner thickness is reported as ``yoke_min_mm``.
* Iron areas per slot pitch: teeth (tip + body) and yoke (the rest), for iron
  loss and mass.

The slot shape sits behind :class:`SlotShape`; a round-bottom shape (FUTURE.md)
only has to return a :class:`SlotProfile`.

Bar (hairpin) slot, WP31 (D108): :class:`ParallelSlot`, a parallel-sided slot of width ``bs`` with the same opening,
tip and 30 degree wedge, so the teeth taper outwards. The tooth body is then not of constant width: its equivalent
width is the exact 1-D series value l / integral(ds / w(s)) along the tooth centreline (as the tip), and it is also
given as ``BODY_SEGMENTS`` series segments of equal length (each with its own equivalent width) so that the MEC can
saturate the narrow top of the tooth first. The narrowest tooth width (top of the body) is reported as ``wt_min_mm``.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, replace

import numpy as np

from fluxpathsim._issues import Issue

WEDGE_ANGLE_DEG = 30.0      # fixed tooth-tip wedge angle (D5 / S2)
MIN_TIP_MM = 0.3            # thinner tooth-tip edge is flagged as not manufacturable
_ARC_POINTS = 24            # points per arc in drawing / area polygons
BODY_SEGMENTS = 3           # series segments of a tapered tooth body (bar slots, D108)


# ---------------------------------------------------------------------------
# Small geometry helpers
# ---------------------------------------------------------------------------

def polygon_area(pts: np.ndarray) -> float:
    """Signed shoelace area (positive for counter-clockwise)."""
    x, y = pts[:, 0], pts[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def rotate(pts: np.ndarray, phi: float) -> np.ndarray:
    """Rotate so that the frame's +y axis points at angle phi (from +y towards +x)."""
    c, s = math.cos(phi), math.sin(phi)
    pts = np.asarray(pts, float)
    return np.column_stack([pts[:, 0] * c + pts[:, 1] * s, -pts[:, 0] * s + pts[:, 1] * c])


def arc(r: float, phi0: float, phi1: float, n: int = _ARC_POINTS) -> np.ndarray:
    """Points on a circle of radius r from angle phi0 to phi1 (angles from +y towards +x)."""
    t = np.linspace(phi0, phi1, n)
    return np.column_stack([r * np.sin(t), r * np.cos(t)])


def carter_exact(slot_pitch: float, bso: float, g: float) -> float:
    """Carter coefficient from the conformal-mapping solution for an open slot
    facing a smooth surface: gamma = (4/pi) [u atan(u) - ln sqrt(1 + u^2)], u = bso / (2 g);
    kc = tau / (tau - gamma g)."""
    u = bso / (2 * g)
    gamma = 4 / math.pi * (u * math.atan(u) - 0.5 * math.log1p(u * u))
    return slot_pitch / (slot_pitch - gamma * g)


# ---------------------------------------------------------------------------
# Slot shape interface
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class StatorInputs:
    Dso: float
    Dsi: float
    L: float
    Q: int
    wt: float
    hy: float
    bso: float
    hto: float
    bs: float | None = None      # parallel slot width (bar slots, D108); None = parallel teeth of width wt

    @property
    def Ri(self) -> float:
        return self.Dsi / 2

    @property
    def Ro(self) -> float:
        return self.Dso / 2

    @property
    def tau(self) -> float:
        """Slot pitch angle (rad)."""
        return 2 * math.pi / self.Q

    def half_width(self, y):
        """Slot half-width at height y (slot frame): between the parallel tooth sides, or bs / 2 for a
        parallel-sided (bar) slot."""
        if self.bs is not None:
            return np.full_like(np.asarray(y, float), self.bs / 2)
        a = self.tau / 2
        return np.asarray(y, float) * math.tan(a) - self.wt / (2 * math.cos(a))

    def tooth_width_at(self, y):
        """Tooth width (perpendicular to its centreline) where the slot side is at height y (slot frame)."""
        a = self.tau / 2
        return 2 * np.asarray(y, float) * math.sin(a) - 2 * self.half_width(y) * math.cos(a)


@dataclass(frozen=True)
class SlotProfile:
    """Everything callers need about one slot, in the slot frame.

    ``tooth_side`` is the polyline of the slot's right (+x) boundary from the
    bore up to the bottom corner; the tooth regions are built from it.
    """

    shape: str
    outline: np.ndarray        # closed polygon (CCW) of the slot air region incl. opening
    tooth_side: np.ndarray     # right boundary, bore -> bottom corner
    opening_width: float       # effective opening at the bore (= bso unless the slot is open)
    y_tip: float               # top of the opening (R_i + hto)
    wedge_corner: tuple        # (x_w, y_w) right wedge corner
    bottom_corner: tuple       # (x_b, y_b) right bottom corner
    y_bottom: float            # slot bottom at the slot centre
    area_opening: float
    area_wedge: float
    area_winding: float

    @property
    def area_total(self) -> float:
        return self.area_opening + self.area_wedge + self.area_winding

    @property
    def h_wedge(self) -> float:
        return self.wedge_corner[1] - self.y_tip

    @property
    def h_winding(self) -> float:
        return self.y_bottom - self.wedge_corner[1]

    @property
    def width_wedge_top(self) -> float:
        return 2 * self.wedge_corner[0]

    @property
    def width_bottom(self) -> float:
        return 2 * self.bottom_corner[0]


class SlotShape(ABC):
    name: str = ""

    @abstractmethod
    def issues(self, s: StatorInputs) -> list[Issue]:
        """Problems that prevent (errors) or question (warnings) building the profile."""

    @abstractmethod
    def profile(self, s: StatorInputs) -> SlotProfile:
        """Build the slot profile. Only called when :meth:`issues` has no errors."""


class FlatBottomSlot(SlotShape):
    """Parallel teeth, trapezoidal slot, flat bottom, 30 degree tooth-tip wedge (D5)."""

    name = "flat-bottom trapezoidal"

    def __init__(self, wedge_angle_deg: float = WEDGE_ANGLE_DEG):
        self.k = math.tan(math.radians(wedge_angle_deg))   # dy/dx of the wedge face

    # -- key levels ------------------------------------------------------------
    def _levels(self, s: StatorInputs):
        a = s.tau / 2
        y_t = s.Ri + s.hto
        x_t = float(s.half_width(y_t))
        if s.bso / 2 >= x_t:          # open slot: no wedge
            y_w = y_t
        else:                          # bso/2 + (y - y_t)/k = y tan a - wt/(2 cos a)
            y_w = (s.bso / 2 - y_t / self.k + s.wt / (2 * math.cos(a))) / (math.tan(a) - 1 / self.k)
        x_w = float(s.half_width(y_w))
        y_b = s.Ro - s.hy
        x_b = float(s.half_width(y_b))
        return y_t, x_t, y_w, x_w, y_b, x_b

    def issues(self, s: StatorInputs) -> list[Issue]:
        out: list[Issue] = []
        E = lambda f, m, rel=(): out.append(Issue("error", f, m, related=rel))
        W = lambda f, m: out.append(Issue("warning", f, m))
        if s.Dsi >= s.Dso:
            E("stator.Dsi_mm", "Bore diameter must be smaller than outer diameter.", ("stator.Dso_mm",))
            return out
        pitch = s.tau * s.Ri
        if s.wt >= pitch:
            E("stator.wt_mm", "Tooth width must be smaller than the slot pitch at the bore.",
              ("stator.Dsi_mm", "stator.Q"))
            return out
        if s.bso >= pitch - 0.1:
            E("stator.bso_mm", "Slot opening leaves no tooth tip at the bore.", ("stator.Dsi_mm", "stator.Q"))
        y_t, x_t, y_w, x_w, y_b, x_b = self._levels(s)
        if not y_b > s.Ri:
            E("stator.hy_mm", "Yoke height leaves no room for the slot (negative slot depth).",
              ("stator.Dso_mm", "stator.Dsi_mm"))
            return out
        if not y_b > y_t:
            E("stator.hy_mm", "Yoke height plus tooth-tip height leaves no room for the slot (negative slot depth).",
              ("stator.hto_mm", "stator.Dso_mm"))
            return out
        if x_t <= 0:
            E("stator.wt_mm", "Tooth width leaves no slot width at the top of the slot.", ("stator.Q", "stator.Dsi_mm"))
            return out
        if s.bso / 2 >= x_t:
            W("stator.bso_mm", "Slot opening is not narrower than the slot itself (open slot): the opening is "
                               "taken as the slot width at the bore and the teeth have no tip overhang.")
        if not y_b - y_w > 0.05 * (y_b - s.Ri):
            E("stator.hto_mm", "Tooth tip and 30 degree wedge leave less than 5 % of the slot depth for the "
                               "winding; reduce the tooth-tip height or the slot opening, or deepen the slot.",
                               ("stator.bso_mm", "stator.hy_mm", "stator.Dso_mm"))
        a_ = s.tau / 2
        s_c = x_b * math.sin(a_) + y_b * math.cos(a_)        # bottom corner on the tooth centreline
        s_w = x_w * math.sin(a_) + y_w * math.cos(a_)
        if not s_c - max(s_w, s.Ri + s.hto) > 0:
            E("stator.hy_mm", "The tooth body has no length between the tooth tip and the yoke; reduce the "
                              "yoke height or the tooth-tip height.", ("stator.hto_mm", "stator.Dso_mm"))
        if not s.Ro - math.hypot(x_b, y_b) > 0.1 * s.hy:
            E("stator.hy_mm", "The flat slot bottom comes within 10 % of hy of the outer surface at the slot "
                              "corners; increase the yoke height.", ("stator.wt_mm", "stator.Dso_mm"))
        if s.hto < MIN_TIP_MM:
            W("stator.hto_mm", f"Tooth-tip height below {MIN_TIP_MM} mm is hard to punch.")
        return out

    def profile(self, s: StatorInputs) -> SlotProfile:
        y_t, x_t, y_w, x_w, y_b, x_b = self._levels(s)
        open_slot = s.bso / 2 >= x_t
        if not open_slot:                             # normal slot with tooth-tip overhang
            h = s.bso / 2
            y_o = math.sqrt(s.Ri ** 2 - h ** 2)      # opening edge on the bore circle
        else:                                         # open slot: tooth sides run down to the bore
            a = s.tau / 2
            c = s.wt / (2 * math.cos(a))             # side: x = y tan a - c, meet x^2 + y^2 = Ri^2
            t = math.tan(a)
            y_o = (c * t + math.sqrt((c * t) ** 2 - (1 + t * t) * (c * c - s.Ri ** 2))) / (1 + t * t)
            h = y_o * t - c
        phi_o = math.asin(h / s.Ri)
        x_top = x_t if open_slot else h               # opening side at the tip level
        right = np.array([(h, y_o), (x_top, y_t), (x_w, y_w), (x_b, y_b)])
        # Outline: right side down, bore arc right -> left, left side up (bottom edge closes it).
        bore = arc(s.Ri, phi_o, -phi_o)
        outline = np.vstack([right[::-1], bore[1:-1], right * [-1, 1]])
        outline = outline[::-1] if polygon_area(outline) < 0 else outline

        opening = np.vstack([[(x_top, y_t)], [(h, y_o)], bore[1:-1], [(-h, y_o)], [(-x_top, y_t)]])
        wedge = np.array([(-x_top, y_t), (x_top, y_t), (x_w, y_w), (-x_w, y_w)])
        winding = np.array([(-x_w, y_w), (x_w, y_w), (x_b, y_b), (-x_b, y_b)])
        return SlotProfile(
            shape=self.name, outline=outline, opening_width=2 * h, tooth_side=right, y_tip=y_t,
            wedge_corner=(x_w, y_w), bottom_corner=(x_b, y_b), y_bottom=y_b,
            area_opening=abs(polygon_area(opening)), area_wedge=abs(polygon_area(wedge)),
            area_winding=abs(polygon_area(winding)))


class ParallelSlot(SlotShape):
    """Parallel-sided slot of width bs for bar (hairpin) windings (WP31, D108): tapered teeth, flat bottom, the same
    opening of width bso and height hto and 30 degree wedge as the D5 slot; bso >= bs gives an open slot."""

    name = "parallel-sided (bar)"
    tapered_teeth = True

    def __init__(self, wedge_angle_deg: float = WEDGE_ANGLE_DEG):
        self.k = math.tan(math.radians(wedge_angle_deg))

    def _levels(self, s: StatorInputs):
        y_t = s.Ri + s.hto
        x = s.bs / 2
        y_w = y_t if s.bso / 2 >= x else y_t + (x - s.bso / 2) * self.k
        y_b = s.Ro - s.hy
        return y_t, x, y_w, x, y_b, x

    def wt_min(self, s: StatorInputs) -> float:
        """Narrowest tooth width: at the wedge corner (top of the tooth body)."""
        return float(s.tooth_width_at(self._levels(s)[2]))

    def issues(self, s: StatorInputs) -> list[Issue]:
        out: list[Issue] = []
        E = lambda f, m, rel=(): out.append(Issue("error", f, m, related=rel))
        W = lambda f, m: out.append(Issue("warning", f, m))
        if s.Dsi >= s.Dso:
            E("stator.Dsi_mm", "Bore diameter must be smaller than outer diameter.", ("stator.Dso_mm",))
            return out
        if s.bs is None or s.bs <= 0:
            E("stator.bs_mm", "Enter the slot width.")
            return out
        pitch = s.tau * s.Ri
        if s.bs >= pitch:
            E("stator.bs_mm", f"Slot width must be smaller than the slot pitch at the bore ({pitch:.2f} mm).",
              ("stator.Dsi_mm", "stator.Q"))
            return out
        if s.bso >= pitch - 0.1:
            E("stator.bso_mm", "Slot opening leaves no tooth tip at the bore.", ("stator.Dsi_mm", "stator.Q"))
        y_t, x_t, y_w, x_w, y_b, x_b = self._levels(s)
        wmin = self.wt_min(s)
        if wmin <= MIN_TIP_MM:
            E("stator.bs_mm", f"Slot width leaves a tooth only {wmin:.2f} mm wide at the top of the slot; "
                              f"reduce the slot width.", ("stator.Dsi_mm", "stator.Q"))
            return out
        if not y_b > y_t:
            E("stator.hy_mm", "Yoke height plus tooth-tip height leaves no room for the slot (negative slot depth).",
              ("stator.hto_mm", "stator.Dso_mm"))
            return out
        if s.bso / 2 >= x_t:
            W("stator.bso_mm", "Slot opening is not narrower than the slot (open slot): the teeth have no tip "
                               "overhang.")
        if not y_b - y_w > 0.05 * (y_b - s.Ri):
            E("stator.hto_mm", "Tooth tip and 30 degree wedge leave less than 5 % of the slot depth for the "
                               "winding; reduce the tooth-tip height or the slot opening, or deepen the slot.",
                               ("stator.bso_mm", "stator.hy_mm", "stator.Dso_mm"))
        if not s.Ro - math.hypot(x_b, y_b) > 0.1 * s.hy:
            E("stator.hy_mm", "The flat slot bottom comes within 10 % of hy of the outer surface at the slot "
                              "corners; increase the yoke height.", ("stator.bs_mm", "stator.Dso_mm"))
        if s.hto < MIN_TIP_MM:
            W("stator.hto_mm", f"Tooth-tip height below {MIN_TIP_MM} mm is hard to punch.")
        return out

    def profile(self, s: StatorInputs) -> SlotProfile:
        y_t, x_t, y_w, x_w, y_b, x_b = self._levels(s)
        open_slot = s.bso / 2 >= x_t
        h = x_t if open_slot else s.bso / 2
        y_o = math.sqrt(s.Ri ** 2 - h ** 2)
        phi_o = math.asin(h / s.Ri)
        right = np.array([(h, y_o), (h, y_t), (x_w, y_w), (x_b, y_b)])
        bore = arc(s.Ri, phi_o, -phi_o)
        outline = np.vstack([right[::-1], bore[1:-1], right * [-1, 1]])
        outline = outline[::-1] if polygon_area(outline) < 0 else outline
        opening = np.vstack([[(h, y_t)], [(h, y_o)], bore[1:-1], [(-h, y_o)], [(-h, y_t)]])
        wedge = np.array([(-h, y_t), (h, y_t), (x_w, y_w), (-x_w, y_w)])
        winding = np.array([(-x_w, y_w), (x_w, y_w), (x_b, y_b), (-x_b, y_b)])
        return SlotProfile(
            shape=self.name, outline=outline, opening_width=2 * h, tooth_side=right, y_tip=y_t,
            wedge_corner=(x_w, y_w), bottom_corner=(x_b, y_b), y_bottom=y_b,
            area_opening=abs(polygon_area(opening)), area_wedge=abs(polygon_area(wedge)),
            area_winding=abs(polygon_area(winding)))


def slot_shape(s: StatorInputs) -> SlotShape:
    """The slot shape for the inputs: parallel-sided when a slot width bs is given (bar slots), else D5."""
    return ParallelSlot() if s.bs is not None else FlatBottomSlot()


# ---------------------------------------------------------------------------
# Stator geometry and MEC regions
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Region:
    """A lumped MEC branch: flux travels along ``length`` through ``width`` x stack length."""

    name: str
    length_mm: float          # mean flux path length
    width_mm: float           # equivalent width normal to the flux (per unit stack length)
    area_mm2: float           # face area in the lamination plane (for loss / mass)

    def section_mm2(self, L_mm: float, kst: float = 1.0) -> float:
        """Iron cross-section carrying the flux: width x stack length x stacking factor."""
        return self.width_mm * L_mm * kst


@dataclass(frozen=True)
class StatorGeometry:
    inputs: StatorInputs
    slot: SlotProfile
    tooth_tip: Region
    tooth_body: Region
    yoke: Region
    r_tooth_root_mm: float     # tooth-frame radius where the tooth body meets the yoke
    r_yoke_mean_mm: float      # mean yoke radius at the slot centre
    yoke_min_mm: float         # thinnest yoke: radial, at the slot-bottom corners
    tip_width_bore_mm: float   # tooth-tip width at the bore (chord between slot openings)
    slot_pitch_mm: float       # arc at the bore
    tooth_side_local: np.ndarray = field(repr=False, default=None)  # tooth frame, right side
    issues: tuple = field(default=())
    tip_local: np.ndarray = field(repr=False, default=None)    # tooth-tip polygon, tooth frame (WP06)
    body_local: np.ndarray = field(repr=False, default=None)   # tooth-body polygon, tooth frame (WP06)
    body_segments: tuple = field(default=())   # tapered teeth (bar slots): series Regions, tip end first (D108)
    wt_min_mm: float = float("nan")            # narrowest tooth-body width (= wt for parallel teeth)

    # -- whole-stator quantities -------------------------------------------------
    @property
    def area_teeth_mm2(self) -> float:
        """Lamination area of all teeth (tips + bodies)."""
        return self.inputs.Q * (self.tooth_tip.area_mm2 + self.tooth_body.area_mm2)

    @property
    def area_yoke_mm2(self) -> float:
        return self.inputs.Q * self.yoke.area_mm2

    @property
    def area_slots_mm2(self) -> float:
        return self.inputs.Q * self.slot.area_total

    def iron_mass_kg(self, density_kg_m3: float, kst: float) -> dict:
        f = self.inputs.L * kst * density_kg_m3 * 1e-9
        return {"teeth": self.area_teeth_mm2 * f, "yoke": self.area_yoke_mm2 * f}

    def carter(self, g_mm: float) -> float:
        """Exact Carter coefficient with the effective slot opening."""
        return carter_exact(self.slot_pitch_mm, self.slot.opening_width, g_mm)

    # -- drawing polygons (global frame) --------------------------------------------
    def slot_polygon(self, k: int = 0) -> np.ndarray:
        return rotate(self.slot.outline, (k + 0.5) * self.inputs.tau)

    def tooth_polygon(self, k: int = 0) -> np.ndarray:
        """Tooth k (tip + body) up to the tooth-root line, global frame."""
        return rotate(self._tooth_local(), k * self.inputs.tau)

    def outline_circles(self) -> tuple[float, float]:
        return self.inputs.Ri, self.inputs.Ro

    def tooth_tip_polygon(self, k: int = 0) -> np.ndarray:
        return rotate(self.tip_local, k * self.inputs.tau)

    def tooth_body_polygon(self, k: int = 0) -> np.ndarray:
        return rotate(self.body_local, k * self.inputs.tau)

    def winding_polygon(self, k: int = 0) -> np.ndarray:
        """Winding region of slot k (above the wedge), global frame."""
        (xw, yw), (xb, yb) = self.slot.wedge_corner, self.slot.bottom_corner
        return rotate(np.array([(-xw, yw), (xw, yw), (xb, yb), (-xb, yb)]), (k + 0.5) * self.inputs.tau)

    def bar_polygons(self, k: int, bars) -> list:
        """Copper outlines of the bars in slot k (bar windings, D108), position 0 (nearest the opening) first,
        global frame. ``bars`` is the winding's :class:`fluxpathsim.winding.BarStack`."""
        yb = self.slot.y_bottom
        w, h = bars.width_mm / 2, bars.height_mm / 2
        out = []
        for i in range(bars.n_bars):
            yc = yb - bars.centre_depth_mm(i)
            out.append(rotate(np.array([(-w, yc - h), (w, yc - h), (w, yc + h), (-w, yc + h)]),
                              (k + 0.5) * self.inputs.tau))
        return out

    def yoke_polygon(self, k: int = 0) -> np.ndarray:
        """Yoke segment k: between the centrelines of teeth k and k + 1 (centred on slot k), global frame.

        Bounded by the outer circle, the two tooth centrelines, the tooth-root chords and the slot bottom,
        so teeth + slots + yoke segments tile the stator annulus exactly."""
        s, tau = self.inputs, self.inputs.tau
        root = self.r_tooth_root_mm
        corner_k = rotate(self.tooth_side_local[3:4], k * tau)[0]                  # right root corner, tooth k
        corner_k1 = rotate(self.tooth_side_local[3:4] * [-1, 1], (k + 1) * tau)[0]  # left root corner, tooth k+1
        c0 = rotate(np.array([(0.0, root)]), k * tau)[0]
        c1 = rotate(np.array([(0.0, root)]), (k + 1) * tau)[0]
        outer = arc(s.Ro, (k + 1) * tau, k * tau, int(tau / math.radians(0.1)) + 2)   # area to ~1e-6
        return np.vstack([[c0, corner_k, corner_k1, c1], outer])

    def _tooth_local(self) -> np.ndarray:
        """Tooth polygon in the tooth frame (CCW): right side up, across the root, left side down, bore arc."""
        right = self.tooth_side_local                       # opening bottom -> bottom corner, x > 0
        left = right[::-1] * [-1, 1]
        phi = math.atan2(right[0, 0], right[0, 1])
        bore = arc(self.inputs.Ri, -phi, phi)[1:-1]
        return np.vstack([right, left, bore])


def stator_inputs(Dso, Dsi, L, Q, wt, hy, bso, hto, bs=None) -> StatorInputs:
    return StatorInputs(float(Dso), float(Dsi), float(L), int(Q), float(wt), float(hy), float(bso), float(hto),
                        None if bs is None else float(bs))


def check_stator(s: StatorInputs, shape: SlotShape | None = None) -> list[Issue]:
    """Stator geometry issues; errors are tagged ``part="stator"`` (they stop the stator from being drawn)."""
    return [replace(i, part="stator") if i.level == "error" else i for i in (shape or slot_shape(s)).issues(s)]


def build_stator(s: StatorInputs, shape: SlotShape | None = None) -> StatorGeometry:
    """Build the stator geometry; raises ValueError listing the errors if the inputs are invalid."""
    shape = shape or slot_shape(s)
    issues = shape.issues(s)
    errors = [i for i in issues if i.level == "error"]
    if errors:
        raise ValueError("Invalid stator geometry: " + "; ".join(f"{i.field}: {i.message}" for i in errors))
    sp = shape.profile(s)
    a = s.tau / 2

    # Tooth-frame boundary of the slot on the tooth's right: mirror the slot's right
    # side to its left side, then rotate the slot centre to +a.
    side = rotate(sp.tooth_side * [-1, 1], a)            # points with x > 0 in the tooth frame
    x_side, y_side = side[:, 0], side[:, 1]
    s_w = float(y_side[2])                                # wedge corner level (tooth frame)
    s_c = float(y_side[3])                                # bottom corner level (tooth frame)

    # Tooth tip: from the bore up to the wedge corners, but at least hto above the bore on the
    # centreline (for very wide teeth the wedge corners can sit below the bore radius there).
    s_tip = max(s_w, s.Ri + s.hto)
    order = np.argsort(y_side)
    half_at = lambda yy: np.interp(yy, y_side[order], x_side[order])   # piecewise-linear boundary
    phi_o = math.atan2(x_side[0], y_side[0])
    bore = arc(s.Ri, phi_o, -phi_o)
    right = np.vstack([side[:3][y_side[:3] < s_tip], [(float(half_at(s_tip)), s_tip)]])
    tip_poly = np.vstack([bore, right * [-1, 1], right[::-1]])
    tip_area = abs(polygon_area(tip_poly))
    body_right = np.vstack([[(float(half_at(s_tip)), s_tip)], side[3:4]])
    body_poly = np.vstack([body_right, body_right[::-1] * [-1, 1]])

    # Equivalent width: integrate ds / w(s) along the tooth centreline from the bore.
    s_grid = np.linspace(s.Ri, s_tip, 401)
    l_tip = s_tip - s.Ri
    inv = np.trapezoid(1.0 / (2 * half_at(s_grid)), s_grid)
    tip = Region("tooth tip", float(l_tip), float(l_tip / inv), float(tip_area))

    segments: tuple = ()
    if getattr(shape, "tapered_teeth", False):            # bar slot (D108): width varies along the body
        l_body = s_c - s_tip
        width = lambda a_, b_: (b_ - a_) / np.trapezoid(1.0 / (2 * half_at(np.linspace(a_, b_, 401))),
                                                         np.linspace(a_, b_, 401))
        body = Region("tooth body", l_body, float(width(s_tip, s_c)), float(abs(polygon_area(body_poly))))
        cuts = np.linspace(s_tip, s_c, BODY_SEGMENTS + 1)
        segments = tuple(Region(f"tooth body {i + 1}/{BODY_SEGMENTS}", float(b_ - a_), float(width(a_, b_)),
                                float((b_ - a_) * (half_at(a_) + half_at(b_))))
                         for i, (a_, b_) in enumerate(zip(cuts[:-1], cuts[1:])))
        wt_min = float(2 * half_at(s_tip))
    else:
        body = Region("tooth body", s_c - s_tip, s.wt, s.wt * (s_c - s_tip))
        wt_min = s.wt

    # Yoke segment: tangential path between tooth centrelines. Radial iron thickness at angle phi
    # from the slot centre: above the flat bottom Ro - y_b / cos(phi); above the tooth root
    # Ro - s_c / cos(a - |phi|). Equivalent width = exact 1-D series value (harmonic mean).
    r_ym = (sp.y_bottom + s.Ro) / 2
    x_b, y_b = sp.bottom_corner
    phi_c = math.atan2(x_b, y_b)
    phi = np.linspace(0.0, a, 801)
    t = np.where(phi <= phi_c, s.Ro - y_b / np.cos(phi), s.Ro - s_c / np.cos(a - phi))
    w_yoke = a / np.trapezoid(1.0 / t, phi)
    per_pitch = math.pi * (s.Ro ** 2 - s.Ri ** 2) / s.Q
    yoke_area = per_pitch - sp.area_total - tip.area_mm2 - body.area_mm2
    yoke = Region("yoke segment", s.tau * r_ym, float(w_yoke), yoke_area)

    return StatorGeometry(
        inputs=s, slot=sp, tooth_tip=tip, tooth_body=body, yoke=yoke,
        r_tooth_root_mm=s_c, r_yoke_mean_mm=r_ym, yoke_min_mm=s.Ro - math.hypot(x_b, y_b), tip_width_bore_mm=2 * float(x_side[0]),
        slot_pitch_mm=s.tau * s.Ri, tooth_side_local=side, issues=tuple(issues),
        tip_local=tip_poly, body_local=body_poly, body_segments=segments, wt_min_mm=wt_min)
