"""Rotor geometry: magnet placement, pockets, bridges and MEC regions (WP05).

v1 topologies: single flat magnet per pole ("I" / bar) and single V of two
magnets per pole. Both share one plug-in interface (:class:`RotorTopology`);
v1.1 adds the double V ("VV", WP34) and surface magnets ("SPM", WP36,
:class:`SurfaceTopology`); a delta rotor (FUTURE.md) would add a subclass.

Parameter definitions (spec issue S4, decision D27)
---------------------------------------------------
Pole frame: origin at the rotor centre, +y along the pole's d-axis, +x
tangential. Angles phi are measured from +y towards +x. The half-pole angle is
psi = pi / poles (the q-axis). Rr = Dr / 2, Rsh = Dsh / 2.

* Magnet slots are rectangles, ``lm`` thick (along the magnetization) and
  ``wm`` long (bar: the whole slot; V: each of the two slots). The magnet fills
  the slot thickness and a fraction ``fill`` of its length, centred in the slot
  (D30); fill = 1 is a full slot, fill = 0 an empty slot (synchronous
  reluctance rotor). All corners below are slot corners, so the barrier
  geometry does not change with fill.
* **V angle** ``alpha`` is the angle between the two magnets' long axes,
  opening towards the rotor surface. Each piece is tilted by
  theta = (180 deg - alpha) / 2 from the tangential direction; alpha = 180 deg
  is a flat bar. A bar rotor is the case theta = 0 with one piece.
* **Center post** ``tc`` (V only): the inner top corners of the two magnets lie
  on the lines x = +-tc/2. tc = 0: the magnets touch at the d-axis (no post).
  With alpha = 180 deg and tc = 0 the V rotor is exactly a bar rotor of width
  2 wm.
* **Magnet depth** ``dm``: radial distance from the rotor surface to the
  magnet's *outer top corner* OT (the corner farthest from the d-axis on the
  face towards the air gap): |OT| = Rr - dm. This fixes the radial position.
* **Pocket (fixed rule)**: the magnet, plus at its outer end an air barrier
  bounded by the magnet end face and two radial lines from the end-face corners
  OT and OB up to the circle r = Rr - tb, plus (V) the air triangle between the
  tilted inner end face and the post line x = tc/2. The material between that
  circle and the rotor surface is the tangential **bridge**, of uniform
  thickness ``tb``, spanning phi_OT .. phi_OB.

Corner names (right half of the pole, x > 0)
--------------------------------------------
IT inner top, IB inner bottom, OT outer top, OB outer bottom (magnet);
P0 = (tc/2, IB.y) bottom of the post line; D, C = OT, OB projected radially to
r = Rr - tb (bridge underside).

MEC regions (per pole)
----------------------
Each is a :class:`~fluxpathsim.geometry.stator.Region` (mean flux path length,
equivalent width, area in the lamination plane). ``counts`` gives how many
of each a pole has.

* ``magnet``: length lm, width fill x wm (per piece); absent when fill = 0.
* ``slot_air``: unfilled part of the magnet slot(s), crossed in the
  magnetization direction (parallel to the magnet): length lm, width
  (1 - fill) x total slot width per pole; absent when fill = 1.
* ``pole_cap``: iron above the magnet(s) between the rays at +-phi_OT, radial
  (d-axis) branch: width = arc 2 phi_OT Rr at the rotor surface, length =
  mean thickness = area / width.
* ``pole_cap_q``: the same iron, tangential (q-axis) branch: length = arc
  2 phi_OT (Rr - t/2) at mid-thickness, width = mean thickness t.
* ``bridge``: annular sector Rr - tb .. Rr over phi_OT .. phi_OB; flux runs
  tangentially, length = span x (Rr - tb/2), width tb.
* ``barrier``: end air pocket; width = radial height (Rr - tb) - (|OT| + |OB|)/2,
  length = area / height (mean tangential air path).
* ``q_rib``: iron between the barriers of adjacent poles, radially from |OB| to
  Rr. Its width grows linearly with radius along the barrier side, so the
  equivalent width is the log-mean of the end widths
  2 r sin(psi - phi_OB) at r = |OB| and r = Rr. One full rib per pole.
* ``center_post`` (V with tc > 0): width tc, length lm cos(theta).
* ``rotor_yoke``: tangential path between adjacent pole centres at the mean
  radius (Rsh + IB.y) / 2. Equivalent width = harmonic mean over 0..psi of the
  radial iron from the shaft to the pocket's lower boundary (the line y = IB.y
  under the post, then the magnet bottom face, then |OB| beyond the pocket).

Iron areas for loss and mass come from an exact partition of the pole sector
(cap, bridges, q-rib, post, yoke; :attr:`RotorGeometry.iron_areas`).
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from dataclasses import dataclass, field, replace

import numpy as np

from fluxpathsim._issues import Issue
from fluxpathsim.geometry.stator import Region, polygon_area, rotate
from fluxpathsim.geometry.stator import arc as _arc_n

MIN_IRON_MM = 0.3          # thinnest manufacturable iron web (bridge, post, q-rib, yoke); spec §4
STAMPING_MIN_LAMINATIONS = 3.0   # below this many lamination thicknesses a stamped web is unreliable (Paul, D121)
_ARC_STEP = math.radians(0.1)    # arc polylines: one point per 0.1 deg (area error ~1e-6 relative)


def arc(r: float, phi0: float, phi1: float, n: int | None = None) -> np.ndarray:
    """Arc polyline with points spaced by angle, so region areas are accurate to about 1e-6."""
    return _arc_n(r, phi0, phi1, max(3, int(abs(phi1 - phi0) / _ARC_STEP) + 2))


# ---------------------------------------------------------------------------
# Inputs
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class RotorInputs:
    topology: str          # "I" (bar) or "V"
    Dr: float              # rotor outer diameter
    Dsh: float             # shaft diameter
    L: float               # stack length
    poles: int
    lm: float
    wm: float              # bar: whole magnet; V: per piece
    dm: float
    tb: float
    alpha_deg: float = 180.0
    tc: float = 0.0
    fill: float = 1.0      # magnet width / slot width, magnet centred in the slot (D30)
    inner: "RotorInputs | None" = None   # double V ("VV", WP34): the inner layer as a V; the fields above are the outer
    # surface magnets ("SPM", WP36): lm is the radial magnet thickness hm; wm, dm, tb, alpha, tc are unused
    pole_arc: float = 1.0                # magnet arc / pole pitch
    sleeve: float = 0.0                  # non-magnetic retaining sleeve thickness (mm)
    magnetization: str = "radial"        # "radial" or "parallel"

    @property
    def Rr(self) -> float:
        return self.Dr / 2

    @property
    def Rsh(self) -> float:
        return self.Dsh / 2

    @property
    def psi(self) -> float:
        """Half-pole angle (rad): the q-axis of the pole frame."""
        return math.pi / self.poles

    @property
    def theta(self) -> float:
        """Tilt of each magnet from the tangential direction (rad); 0 for a bar."""
        return math.radians(180.0 - self.alpha_deg) / 2 if self.topology in ("V", "VV") else 0.0

    def outer(self) -> "RotorInputs":
        """The outer layer of a double V as a single-V input set (a V or bar rotor returns itself)."""
        return replace(self, topology="V", inner=None) if self.topology == "VV" else self


def rotor_inputs(topology, Dr, Dsh, L, poles, lm, wm, dm, tb, alpha_deg=180.0, tc=0.0, fill=1.0) -> RotorInputs:
    return RotorInputs(str(topology), float(Dr), float(Dsh), float(L), int(poles), float(lm), float(wm),
                       float(dm), float(tb), float(alpha_deg), float(tc), float(fill))


def spm_inputs(Dr, Dsh, L, poles, hm, pole_arc, sleeve=0.0, magnetization="radial") -> RotorInputs:
    """Surface-magnet rotor inputs (WP36): Dr is the rotor outer diameter (over the sleeve, = Dsi - 2 g)."""
    return RotorInputs("SPM", float(Dr), float(Dsh), float(L), int(poles), float(hm), 0.0, 0.0, 0.0,
                       pole_arc=float(pole_arc), sleeve=float(sleeve), magnetization=str(magnetization))


def double_v_inputs(Dr, Dsh, L, poles, outer: dict, inner: dict, tb, fill=1.0, tb2=None, fill2=None) -> RotorInputs:
    """Double-V rotor inputs (WP34). ``outer`` / ``inner``: dicts with lm, wm, alpha_deg, dm, tc of each layer;
    tb and fill are shared unless tb2 / fill2 are given (Q6, D93)."""
    o = rotor_inputs("VV", Dr, Dsh, L, poles, outer["lm"], outer["wm"], outer["dm"], tb, outer["alpha_deg"],
                     outer.get("tc", 0.0), fill)
    i = rotor_inputs("V", Dr, Dsh, L, poles, inner["lm"], inner["wm"], inner["dm"], tb if tb2 is None else tb2,
                     inner["alpha_deg"], inner.get("tc", 0.0), fill if fill2 is None else fill2)
    return replace(o, inner=i)


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Magnet:
    """One magnet piece in the pole frame of a north pole (pole 0)."""

    polygon: np.ndarray        # CCW rectangle (an annular sector for a surface magnet)
    direction: tuple           # unit magnetization vector (towards the air gap for pole 0); radial: at the centre
    lm: float
    wm: float                  # width (surface magnet: arc length at mid-thickness)
    radial: bool = False       # surface magnet magnetized radially (direction varies along the arc, WP36)

    @property
    def area_mm2(self) -> float:
        return self.lm * self.wm


@dataclass(frozen=True)
class Corners:
    """Key points of the right half of the pole (pole frame)."""

    IT: tuple
    IB: tuple
    OT: tuple
    OB: tuple
    P0: tuple                  # bottom of the post line (tc/2, IB.y)
    D: tuple                   # OT projected radially to r = Rr - tb
    C: tuple                   # OB projected radially to r = Rr - tb


@dataclass(frozen=True)
class SpmShape:
    """Radii (mm) and magnet half-arc (rad) of a surface-magnet rotor (WP36)."""

    Rbi: float                 # back-iron (lamination) surface = magnet inner radius
    Rm: float                  # magnet outer radius (under the sleeve)
    theta_m: float             # magnet half-arc = pole_arc x pi / poles
    hm: float
    sleeve: float
    magnetization: str
    interpole_mm: float        # gap between neighbouring magnets at their outer radius (chord; 0 for a full ring)
    back_iron_mm: float        # radial back-iron thickness Rbi - Rsh


@dataclass(frozen=True)
class RotorGeometry:
    inputs: RotorInputs
    topology: str              # display name
    corners: Corners
    phi_OT: float              # rad, inner edge of the bridge
    phi_OB: float              # rad, outer edge of the bridge (pocket extent)
    magnets: tuple             # Magnet pieces of pole 0
    pockets: tuple             # pocket outlines (air + magnet), pole 0, CCW
    regions: dict              # name -> Region (MEC branches)
    counts: dict               # name -> number per pole
    iron_polygons: dict        # name -> list of polygons (exact partition of the pole iron)
    rib_min_mm: float          # narrowest q-axis rib between adjacent pockets
    yoke_min_mm: float         # rotor iron on the d-axis between shaft and pocket bottom level
    issues: tuple = field(default=())
    # double V (WP34): the inner layer's key points and bridge span, and the thinnest inter-layer iron channel
    inner_corners: Corners | None = None
    phi_OT2: float = float("nan")
    phi_OB2: float = float("nan")
    channel_min_mm: float = float("nan")
    # surface magnets (WP36): radii and magnet half-arc
    spm: "SpmShape | None" = None

    @property
    def R_iron_mm(self) -> float:
        """Outer radius of the rotor lamination: the rotor surface, or the back-iron surface under surface
        magnets."""
        return self.spm.Rbi if self.spm is not None else self.inputs.Rr

    def sleeve_polygons(self, k: int = 0) -> list:
        """Pole k's sector of a surface-magnet rotor's retaining sleeve (drawing only; none without a sleeve)."""
        if self.spm is None or self.spm.sleeve <= 0:
            return []
        psi, s_ = self.inputs.psi, self.spm
        P = _clean(np.vstack([arc(s_.Rm, -psi, psi), arc(self.inputs.Rr, psi, -psi)]))
        return [rotate(P, self.pole_angle(k))]

    def magnet_blocks(self, k: int = 0, max_step_deg: float = 2.0) -> list:
        """(polygon, unit magnetization) of pole k for a field solver (FEMM): one block per magnet, except that a
        radially magnetized surface magnet is cut into slices of at most ``max_step_deg`` (mechanical), each
        magnetized along the radius through its centre."""
        out = []
        sgn = -1.0 if k % 2 else 1.0
        for m, poly, d in zip(self.magnets, self.magnet_polygons(k), self.magnetization(k)):
            if not m.radial or self.spm is None:
                out.append((poly, d))
                continue
            s_ = self.spm
            n = max(4, int(math.ceil(math.degrees(2 * s_.theta_m) / max_step_deg)))
            edges = np.linspace(-s_.theta_m, s_.theta_m, n + 1)
            c0 = self.pole_angle(k)
            for a, b in zip(edges[:-1], edges[1:]):
                P = _clean(np.vstack([arc(s_.Rbi, a, b), arc(s_.Rm, b, a)]))
                ph = c0 + 0.5 * (a + b)
                out.append((rotate(P, c0), (sgn * math.sin(ph), sgn * math.cos(ph))))
        return out

    # -- per pole --------------------------------------------------------------------
    @property
    def magnet_area_mm2(self) -> float:
        """Magnet cross-section per pole (lamination plane)."""
        return sum(m.area_mm2 for m in self.magnets)

    @property
    def magnet_face_mm(self) -> float:
        """Total magnet width per pole (pole face width; x stack length = Am)."""
        return sum(m.wm for m in self.magnets)

    @property
    def slot_width_mm(self) -> float:
        """Total magnet-slot width per pole (fill = 1 equivalent)."""
        r = self.inputs
        if r.topology == "VV":
            return 2 * r.wm + 2 * r.inner.wm
        return r.wm if r.topology == "I" else 2 * r.wm

    @property
    def pocket_area_mm2(self) -> float:
        return sum(abs(polygon_area(p)) for p in self.pockets)

    @property
    def air_area_mm2(self) -> float:
        """Pocket air (pocket minus magnets) per pole."""
        return self.pocket_area_mm2 - self.magnet_area_mm2

    @property
    def sector_area_mm2(self) -> float:
        r = self.inputs
        return math.pi * (r.Rr ** 2 - r.Rsh ** 2) / r.poles

    @property
    def iron_areas(self) -> dict:
        """Iron area per pole by region (exact partition of the pole iron)."""
        return {k: sum(abs(polygon_area(p)) for p in v) for k, v in self.iron_polygons.items()}

    # -- whole rotor -----------------------------------------------------------------
    @property
    def iron_area_mm2(self) -> float:
        return self.inputs.poles * sum(self.iron_areas.values())

    def iron_mass_kg(self, density_kg_m3: float, kst: float) -> float:
        return self.iron_area_mm2 * self.inputs.L * kst * density_kg_m3 * 1e-9

    def magnet_mass_kg(self, density_kg_m3: float) -> float:
        return self.inputs.poles * self.magnet_area_mm2 * self.inputs.L * density_kg_m3 * 1e-9

    # -- drawing (global frame; pole k centred at k * 2 pi / poles) ------------------
    def pole_angle(self, k: int) -> float:
        return 2 * math.pi * k / self.inputs.poles

    def magnet_polygons(self, k: int = 0) -> list:
        return [rotate(m.polygon, self.pole_angle(k)) for m in self.magnets]

    def magnetization(self, k: int = 0) -> list:
        """Unit magnetization vectors of pole k's pieces (polarity alternates with k)."""
        sgn = -1.0 if k % 2 else 1.0
        return [tuple(sgn * rotate(np.array([m.direction]), self.pole_angle(k))[0]) for m in self.magnets]

    def pocket_polygons(self, k: int = 0) -> list:
        return [rotate(p, self.pole_angle(k)) for p in self.pockets]

    def region_polygons(self, k: int = 0) -> dict:
        """Iron region polygons of pole k (for B colouring)."""
        return {n: [rotate(p, self.pole_angle(k)) for p in ps] for n, ps in self.iron_polygons.items()}

    def outline_circles(self) -> tuple[float, float]:
        return self.inputs.Rsh, self.inputs.Rr


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _phi(p) -> float:
    return math.atan2(p[0], p[1])


def _ray(r: float, phi: float) -> tuple:
    return (r * math.sin(phi), r * math.cos(phi))


def _clean(pts) -> np.ndarray:
    """Drop consecutive duplicate points and orient CCW."""
    pts = np.asarray(pts, float)
    keep = [0] + [i for i in range(1, len(pts)) if np.hypot(*(pts[i] - pts[i - 1])) > 1e-12]
    pts = pts[keep]
    if len(pts) > 1 and np.hypot(*(pts[0] - pts[-1])) <= 1e-12:
        pts = pts[:-1]
    return pts[::-1] if polygon_area(pts) < 0 else pts


def _mirror(pts) -> np.ndarray:
    return np.asarray(pts, float)[::-1] * [-1, 1]


def _ray_hit(phi: float, a, b) -> float | None:
    """Radius where the ray at angle phi meets segment a-b, or None."""
    d = np.array([math.sin(phi), math.cos(phi)])
    a, b = np.asarray(a, float), np.asarray(b, float)
    e = b - a
    den = d[0] * (-e[1]) - d[1] * (-e[0])
    if abs(den) < 1e-15:
        return None
    r = (a[0] * (-e[1]) - a[1] * (-e[0])) / den
    t = (d[0] * a[1] - d[1] * a[0]) / den
    return r if -1e-12 <= t <= 1 + 1e-12 and r > 0 else None


# ---------------------------------------------------------------------------
# Topology interface
# ---------------------------------------------------------------------------

class RotorTopology(ABC):
    code: str = ""
    name: str = ""

    @abstractmethod
    def issues(self, r: RotorInputs) -> list[Issue]:
        """Problems that prevent (errors) or question (warnings) building the rotor."""

    @abstractmethod
    def build(self, r: RotorInputs) -> RotorGeometry:
        """Build the geometry. Only called when :meth:`issues` has no errors."""


class SingleLayerRotor(RotorTopology):
    """Common geometry of one magnet layer per pole: a bar is a V with theta = 0.

    Subclasses give the layout of the right half: post half-width x0, tilt
    theta, piece width w along the tilted axis and the number of pieces.
    """

    @abstractmethod
    def layout(self, r: RotorInputs) -> tuple[float, float, float, int]:
        """(x0, theta, w_half, pieces)."""

    # -- corners ---------------------------------------------------------------------
    def corners(self, r: RotorInputs) -> Corners:
        x0, th, w, _ = self.layout(r)
        u = np.array([math.cos(th), math.sin(th)])
        n = np.array([-math.sin(th), math.cos(th)])
        ro = r.Rr - r.dm
        x_ot = x0 + w * u[0]
        y_it = math.sqrt(ro ** 2 - x_ot ** 2) - w * u[1]
        IT = np.array([x0, y_it])
        OT = IT + w * u
        IB = IT - r.lm * n
        OB = IB + w * u
        rb = r.Rr - r.tb
        return Corners(IT=tuple(IT), IB=tuple(IB), OT=tuple(OT), OB=tuple(OB), P0=(x0, float(IB[1])),
                       D=_ray(rb, _phi(OT)), C=_ray(rb, _phi(OB)))

    # -- validation ------------------------------------------------------------------
    def _field_wm(self) -> str:
        return "rotor.wm_mm"

    def issues(self, r: RotorInputs) -> list[Issue]:
        return self.layer_issues(r)

    def layer_issues(self, r: RotorInputs, fields: dict | None = None, yoke: bool = True,
                     rib: bool = True) -> list[Issue]:
        """Checks of one magnet layer. ``fields`` renames the input fields in the messages (double V, WP34);
        ``yoke`` / ``rib`` switch off the shaft / q-rib checks (the outer layer of a double V)."""
        out: list[Issue] = []
        fm = fields or {}
        E = lambda f, m, rel=(): out.append(Issue("error", fm.get(f, f), m,
                                                    related=tuple(fm.get(x, x) for x in rel)))
        if r.Dsh >= r.Dr:
            E("rotor.Dsh_mm", "Shaft diameter must be smaller than rotor diameter.", ("stator.Dsi_mm", "stator.g_mm"))
            return out
        if not 0 <= r.fill <= 1:
            E("rotor.magnet_fill", "Magnet fill fraction must be between 0 (empty slot) and 1 (full slot).")
            return out
        if r.tb < MIN_IRON_MM:
            E("rotor.tb_mm", f"Bridge thinner than {MIN_IRON_MM} mm is not manufacturable.")
        if r.topology == "V" and 0 < r.tc < MIN_IRON_MM:
            E("rotor.tc_mm", f"Center post thinner than {MIN_IRON_MM} mm is not manufacturable "
                             "(use 0 for no post).")
        if r.dm < r.tb - 1e-9:      # dm = tb allowed (D102): the outer top corner then sits on the bridge
            E("rotor.dm_mm", "Magnet depth must be at least the bridge thickness: the pocket rises "
                             "from the magnet's outer corner to the bridge.", ("rotor.tb_mm",))
            return out
        x0, th, w, _ = self.layout(r)
        if x0 + w * math.cos(th) >= r.Rr - r.dm:
            E(self._field_wm(), "Magnet too wide to fit inside the rotor at depth dm.",
              ("rotor.dm_mm", "rotor.alpha_deg", "rotor.tc_mm", "stator.Dsi_mm"))
            return out
        c = self.corners(r)
        if math.hypot(*c.OB) >= r.Rr - r.tb:
            E("rotor.alpha_deg", "The magnet's outer bottom corner comes closer to the rotor surface than the "
                                 "bridge; increase the V angle or the magnet depth.",
                                 ("rotor.dm_mm", "rotor.wm_mm", "rotor.lm_mm", "rotor.tb_mm"))
            return out
        if not yoke:
            return out
        yoke = c.IB[1] - r.Rsh
        if yoke <= 0:
            E("rotor.dm_mm", "Magnet pocket overlaps the shaft; reduce the magnet depth or thickness, or the "
                             "shaft diameter.", ("rotor.lm_mm", "rotor.alpha_deg", "rotor.wm_mm", "rotor.Dsh_mm"))
            return out
        if yoke < MIN_IRON_MM:
            E("rotor.dm_mm", f"Rotor iron between the magnet pocket and the shaft is thinner than "
                             f"{MIN_IRON_MM} mm.", ("rotor.lm_mm", "rotor.alpha_deg", "rotor.wm_mm", "rotor.Dsh_mm"))
        if not rib:
            return out
        rib = self._rib_min(r, c)
        if rib <= 0:
            E(self._field_wm(), "Magnet pockets of adjacent poles overlap at the q-axis; reduce the magnet "
                                "width or increase the magnet depth.",
                                ("rotor.dm_mm", "rotor.alpha_deg", "rotor.lm_mm", "rotor.tc_mm", "winding.poles"))
        elif rib < MIN_IRON_MM:
            E(self._field_wm(), f"The q-axis rib between pockets of adjacent poles is thinner than "
                                f"{MIN_IRON_MM} mm; reduce the magnet width.",
                                ("rotor.dm_mm", "rotor.alpha_deg", "rotor.lm_mm", "rotor.tc_mm", "winding.poles"))
        return out

    def _rib_min(self, r: RotorInputs, c: Corners) -> float:
        """2 x min distance of the right pocket from the q-axis line (exact for the polygon)."""
        m = np.array([-math.cos(r.psi), math.sin(r.psi)])     # unit normal of the q-line, towards the pole
        pts = np.vstack([self._pocket_right(r, c)])
        return 2 * float(np.min(pts @ m))

    # -- polygons --------------------------------------------------------------------
    def _bridge_arc(self, r: RotorInputs, c: Corners, radius: float) -> np.ndarray:
        return arc(radius, _phi(c.OT), _phi(c.OB))

    def _pocket_right(self, r: RotorInputs, c: Corners) -> np.ndarray:
        """Right-half pocket, from the post top round the outside to the post bottom (open polyline)."""
        return np.vstack([[c.IT, c.OT], self._bridge_arc(r, c, r.Rr - r.tb), [c.OB, c.IB, c.P0]])

    def pocket_outlines(self, r: RotorInputs, c: Corners) -> tuple:
        """Closed pocket outlines of pole 0 (two, or one when the pockets meet on the d-axis)."""
        right = self._pocket_right(r, c)
        if self.layout(r)[0] > 0:
            return (_clean(right), _clean(_mirror(right)))
        return (_clean(np.vstack([right, _mirror(right)])),)

    # -- build -----------------------------------------------------------------------
    def build(self, r: RotorInputs) -> RotorGeometry:
        issues = self.issues(r)
        errors = [i for i in issues if i.level == "error"]
        if errors:
            raise ValueError("Invalid rotor geometry: " + "; ".join(f"{i.field}: {i.message}" for i in errors))
        x0, th, w, pieces = self.layout(r)
        c = self.corners(r)
        Rr, Rsh, tb, psi = r.Rr, r.Rsh, r.tb, r.psi
        p_ot, p_ob = _phi(c.OT), _phi(c.OB)
        r_ot, r_ob = math.hypot(*c.OT), math.hypot(*c.OB)
        n = (-math.sin(th), math.cos(th))

        # Magnets (pole 0 is a north pole: magnetization towards the air gap), centred in the slot.
        f = r.fill
        uu = np.array([math.cos(th), math.sin(th)])
        IB, IT = np.array(c.IB), np.array(c.IT)
        if f <= 0:
            mags = ()
        elif pieces == 1:        # bar: one rectangle across the d-axis, width f x wm
            h = f * w
            mags = (Magnet(_clean([(-h, c.IB[1]), (h, c.IB[1]), (h, c.IT[1]), (-h, c.IT[1])]), (0.0, 1.0),
                           r.lm, 2 * h),)
        else:
            s0, s1 = (1 - f) * w / 2, (1 + f) * w / 2
            right_mag = np.array([IB + s0 * uu, IB + s1 * uu, IT + s1 * uu, IT + s0 * uu])
            mags = (Magnet(_clean(right_mag), n, r.lm, f * w),
                    Magnet(_clean(_mirror(right_mag)), (-n[0], n[1]), r.lm, f * w))

        # Pockets.
        pockets = self.pocket_outlines(r, c)

        # Iron partition of the pole sector.
        top = np.vstack([[c.IT, c.OT], arc(Rr, p_ot, -p_ot)[:], [_mirror([c.OT])[0],
                         _mirror([c.IT])[0]]])
        cap = _clean(top)
        bridge = _clean(np.vstack([arc(Rr - tb, p_ot, p_ob), arc(Rr, p_ob, p_ot)]))
        rib_half = _clean(np.vstack([[c.OB], arc(Rr, p_ob, psi), arc(r_ob, psi, p_ob)]))
        low = np.vstack([arc(Rsh, psi, 0.0), [(0.0, c.IB[1]), c.P0, c.IB, c.OB], arc(r_ob, p_ob, psi)])
        yoke_half = _clean(low)
        iron = {"pole_cap": [cap], "bridge": [bridge, _mirror(bridge)],
                "q_rib": [rib_half, _mirror(rib_half)], "rotor_yoke": [yoke_half, _mirror(yoke_half)]}
        if x0 > 0:
            iron["center_post"] = [_clean([(-x0, c.IB[1]), (x0, c.IB[1]), (x0, c.IT[1]), (-x0, c.IT[1])])]
        barrier = _clean(np.vstack([[c.OT], self._bridge_arc(r, c, Rr - tb), [c.OB]]))

        # MEC regions.
        a_cap = abs(polygon_area(cap))
        w_cap = 2 * p_ot * Rr
        t_cap = a_cap / w_cap
        span = p_ob - p_ot
        a_bar = abs(polygon_area(barrier))
        h_bar = (Rr - tb) - (r_ot + r_ob) / 2
        s = math.sin(psi - p_ob)
        w_rib = 2 * s * (Rr - r_ob) / math.log(Rr / r_ob)
        a_rib = 2 * abs(polygon_area(rib_half))
        y_ib = c.IB[1]
        lower = [(0.0, y_ib), c.P0, c.IB, c.OB]
        phis = np.linspace(0.0, psi, 801)
        r_low = np.array([self._r_low(ph, lower, p_ob, r_ob) for ph in phis])
        w_yoke = psi / np.trapezoid(1.0 / (r_low - Rsh), phis)
        w_piece = 2 * w if pieces == 1 else w                 # slot width per piece
        regions = {
            "magnet": Region("magnet", r.lm, f * w_piece, r.lm * f * w_piece),
            "slot_air": Region("slot air (beside magnet)", r.lm, (1 - f) * w_piece * pieces,
                               r.lm * (1 - f) * w_piece * pieces),
            "pole_cap": Region("pole cap (radial)", t_cap, w_cap, a_cap),
            "pole_cap_q": Region("pole cap (tangential)", 2 * p_ot * (Rr - t_cap / 2), t_cap, a_cap),
            "bridge": Region("bridge", span * (Rr - tb / 2), tb, abs(polygon_area(bridge))),
            "barrier": Region("barrier (air)", a_bar / h_bar, h_bar, a_bar),
            "q_rib": Region("q-axis rib", Rr - r_ob, w_rib, a_rib),
            "rotor_yoke": Region("rotor yoke", 2 * psi * (Rsh + y_ib) / 2, float(w_yoke),
                                 2 * abs(polygon_area(yoke_half))),
        }
        counts = {"magnet": pieces, "slot_air": 1, "pole_cap": 1, "pole_cap_q": 1, "bridge": 2, "barrier": 2, "q_rib": 1,
                  "rotor_yoke": 1}
        if f <= 0:
            del regions["magnet"], counts["magnet"]
        if f >= 1:
            del regions["slot_air"], counts["slot_air"]
        if x0 > 0:
            h_post = c.IT[1] - c.IB[1]
            regions["center_post"] = Region("center post", h_post, 2 * x0, 2 * x0 * h_post)
            counts["center_post"] = 1

        return RotorGeometry(
            inputs=r, topology=self.name, corners=c, phi_OT=p_ot, phi_OB=p_ob, magnets=mags, pockets=pockets,
            regions=regions, counts=counts, iron_polygons=iron, rib_min_mm=self._rib_min(r, c),
            yoke_min_mm=y_ib - Rsh, issues=tuple(issues))

    @staticmethod
    def _r_low(ph, lower, p_ob, r_ob) -> float:
        """Radius of the pocket's lower boundary (or its continuation) along the ray at ph."""
        if ph >= p_ob:
            return r_ob
        for a, b in zip(lower[:-1], lower[1:]):
            hit = _ray_hit(ph, a, b)
            if hit is not None:
                return hit
        return lower[0][1] / math.cos(ph)


class BarTopology(SingleLayerRotor):
    code, name = "I", "bar (I)"

    def layout(self, r):
        return 0.0, 0.0, r.wm / 2, 1


class VTopology(SingleLayerRotor):
    code, name = "V", "single V"

    def layout(self, r):
        return r.tc / 2, r.theta, r.wm, 2


# ---------------------------------------------------------------------------
# Double V (WP34)
# ---------------------------------------------------------------------------

#: input field of each inner-layer quantity (double V); tb / fill map to the shared field unless tb2 / fill2 are set
INNER_FIELDS = {"rotor.lm_mm": "rotor.lm2_mm", "rotor.wm_mm": "rotor.wm2_mm", "rotor.alpha_deg": "rotor.alpha2_deg",
                "rotor.dm_mm": "rotor.dm2_mm", "rotor.tc_mm": "rotor.tc2_mm"}


def _seg_point_dist(P: np.ndarray, A: np.ndarray, B: np.ndarray) -> float:
    """Smallest distance from the points P (n, 2) to the segments A-B (m, 2)."""
    d = B - A
    L2 = np.maximum((d * d).sum(1), 1e-30)
    t = np.clip(((P[:, None, :] - A[None]) * d[None]).sum(2) / L2[None], 0.0, 1.0)
    Q = A[None] + t[..., None] * d[None]
    return float(np.sqrt(((P[:, None, :] - Q) ** 2).sum(2)).min())


def _segments(poly) -> tuple[np.ndarray, np.ndarray]:
    P = np.asarray(poly, float)
    return P, np.roll(P, -1, axis=0)


def _polygons_cross(p1, p2) -> bool:
    """True if an edge of closed polygon p1 properly crosses an edge of p2, or one lies inside the other."""
    a, b = _segments(p1)
    c, d = _segments(p2)
    cr = lambda o, u, v: (u[..., 0] - o[..., 0]) * (v[..., 1] - o[..., 1]) - (u[..., 1] - o[..., 1]) * (v[..., 0] - o[..., 0])
    A, B, C, D = a[:, None], b[:, None], c[None], d[None]
    d1, d2 = cr(C, D, A), cr(C, D, B)
    d3, d4 = cr(A, B, C), cr(A, B, D)
    if np.any((d1 * d2 < 0) & (d3 * d4 < 0)):       # proper crossings; touching shows as a zero gap
        return True
    return _inside(p2, np.asarray(p1, float)[0]) or _inside(p1, np.asarray(p2, float)[0])


def _inside(poly, pt) -> bool:
    """Point in polygon (even-odd rule)."""
    P = np.asarray(poly, float)
    x, y = pt
    xi, yi = P[:, 0], P[:, 1]
    xj, yj = np.roll(xi, 1), np.roll(yi, 1)
    hit = ((yi > y) != (yj > y)) & (x < (xj - xi) * (y - yi) / np.where(yj - yi == 0, 1e-30, yj - yi) + xi)
    return bool(np.count_nonzero(hit) % 2)


def polygon_gap(p1, p2) -> float:
    """Smallest distance between two closed polygons; 0 if they touch, cross or nest."""
    if _polygons_cross(p1, p2):
        return 0.0
    a, b = _segments(p1)
    c, d = _segments(p2)
    return min(_seg_point_dist(np.asarray(p1, float), c, d), _seg_point_dist(np.asarray(p2, float), a, b))


def _path_length(pts) -> float:
    P = np.asarray(pts, float)
    return float(np.hypot(*np.diff(P, axis=0).T).sum())


class DoubleVTopology(RotorTopology):
    """Two V layers per pole (topology "VV", WP34).

    Each layer follows the single-V rule (S4, D27) with its own lm, wm, alpha, dm and tc; dm of the inner layer
    is again the radial depth of *its* outer top corner below the rotor surface, so both layers rise to their
    own bridges (thickness tb, shared unless tb2 is set; Q6, D93). The outer layer sits in the cup of the inner
    one: its bridges lie nearer the d-axis than the inner layer's, and the iron **channel** between the layers
    (from the d-axis up both sides to the rotor surface between the two bridge spans) must be at least
    MIN_IRON_MM thick everywhere. The outer layer alone is exactly the single V of the same inputs.

    Regions: outer layer - magnet, slot_air, pole_cap, pole_cap_q, bridge, barrier, center_post (as the single
    V); channel (radial: across the channel, d flux from the inner to the outer layer) and channel_q (along it
    to the surface, one per side: q flux); inner layer - magnet_inner, slot_air_inner, bridge_inner,
    barrier_inner, center_post_inner; q_rib and rotor_yoke from the inner layer as in the single V.
    """

    code, name = "VV", "double V"
    _v = VTopology()

    def _layers(self, r: RotorInputs) -> tuple[RotorInputs, RotorInputs]:
        if r.inner is None:
            raise ValueError("A double-V rotor needs its inner layer (RotorInputs.inner).")
        return r.outer(), r.inner

    def _inner_fields(self, r: RotorInputs) -> dict:
        o, i = self._layers(r)
        f = dict(INNER_FIELDS)
        if i.tb != o.tb:
            f["rotor.tb_mm"] = "rotor.tb2_mm"
        if i.fill != o.fill:
            f["rotor.magnet_fill"] = "rotor.magnet_fill2"
        return f

    def issues(self, r: RotorInputs) -> list[Issue]:
        o, i = self._layers(r)
        out = self._v.layer_issues(o, yoke=False, rib=False)
        for iss in self._v.layer_issues(i, self._inner_fields(r)):
            if (iss.field, iss.message) not in {(x.field, x.message) for x in out}:
                out.append(iss)
        if any(x.level == "error" for x in out):
            return out
        E = lambda f, m, rel=(): out.append(Issue("error", f, m, related=rel))
        c1, c2 = self._v.corners(o), self._v.corners(i)
        if _phi(c2.OT) <= _phi(c1.OB):
            E("rotor.wm2_mm", "The inner magnet layer must reach the rotor surface outside the outer layer's "
                              "bridges: widen the inner layer or open its V angle less, or make the outer layer "
                              "narrower.", ("rotor.alpha2_deg", "rotor.dm2_mm", "rotor.wm_mm", "rotor.alpha_deg"))
            return out
        gap = self.channel_min(o, i)
        if gap <= 0:
            E("rotor.dm2_mm", "The two magnet layers overlap; place the inner layer deeper (dm2) or make the outer "
                              "layer thinner.", ("rotor.alpha2_deg", "rotor.lm_mm", "rotor.lm2_mm", "rotor.dm_mm"))
        elif gap < MIN_IRON_MM:
            E("rotor.dm2_mm", f"The iron channel between the two magnet layers is thinner than {MIN_IRON_MM} mm "
                              f"(thinnest {gap:.2f} mm); place the inner layer deeper (dm2) or change its V angle.",
                              ("rotor.alpha2_deg", "rotor.lm_mm", "rotor.lm2_mm", "rotor.dm_mm"))
        return out

    def channel_min(self, o: RotorInputs, i: RotorInputs) -> float:
        """Thinnest iron between the outer and the inner pockets (mm), including the channel height on the
        d-axis; <= 0 if the layers touch, cross or the outer layer is not above the inner one."""
        c1, c2 = self._v.corners(o), self._v.corners(i)
        d_axis = c1.IB[1] - c2.IT[1]                  # channel height on the d-axis (outer bottom - inner top)
        if d_axis <= 0:
            return d_axis
        gaps = [polygon_gap(a, b) for a in self._v.pocket_outlines(o, c1) for b in self._v.pocket_outlines(i, c2)]
        return min([d_axis] + gaps)

    def build(self, r: RotorInputs) -> RotorGeometry:
        issues = self.issues(r)
        errors = [x for x in issues if x.level == "error"]
        if errors:
            raise ValueError("Invalid rotor geometry: " + "; ".join(f"{x.field}: {x.message}" for x in errors))
        o, i = self._layers(r)
        g1, g2 = self._v.build(o), self._v.build(i)
        c1, c2 = g1.corners, g2.corners
        Rr = r.Rr
        p_ot2, p_ob1 = g2.phi_OT, g1.phi_OB

        # Channel, right half: inner top (d-axis -> IT2 -> OT2 -> surface), surface back to the outer bridge's end,
        # outer pocket's lower edge back to the d-axis.
        bottom = [(0.0, c2.IT[1]), c2.IT, c2.OT, _ray(Rr, p_ot2)]
        top = [(0.0, c1.IB[1]), c1.P0, c1.IB, c1.OB, c1.C, _ray(Rr, p_ob1)]
        ch_half = _clean(np.vstack([bottom, arc(Rr, p_ot2, p_ob1)[1:-1], top[::-1]]))
        a_half = abs(polygon_area(ch_half))
        l_ch = (_path_length(_clean(bottom)) + _path_length(_clean(top))) / 2      # mean path, d-axis -> surface
        t_ch = a_half / l_ch

        iron = {"pole_cap": g1.iron_polygons["pole_cap"], "bridge": g1.iron_polygons["bridge"]}
        if "center_post" in g1.iron_polygons:
            iron["center_post"] = g1.iron_polygons["center_post"]
        iron["channel"] = [ch_half, _mirror(ch_half)]
        iron["bridge_inner"] = g2.iron_polygons["bridge"]
        if "center_post" in g2.iron_polygons:
            iron["center_post_inner"] = g2.iron_polygons["center_post"]
        iron["q_rib"] = g2.iron_polygons["q_rib"]
        iron["rotor_yoke"] = g2.iron_polygons["rotor_yoke"]

        regions, counts = {}, {}
        for k in ("magnet", "slot_air", "pole_cap", "pole_cap_q", "bridge", "barrier", "center_post"):
            if k in g1.regions:
                regions[k], counts[k] = g1.regions[k], g1.counts[k]
        regions["channel"] = Region("channel between layers (radial)", t_ch, 2 * l_ch, 2 * a_half)
        counts["channel"] = 1
        regions["channel_q"] = Region("channel between layers (along)", l_ch, t_ch, a_half)
        counts["channel_q"] = 2
        names = {"magnet": "magnet (inner layer)", "slot_air": "slot air (inner layer)",
                 "bridge": "bridge (inner layer)", "barrier": "barrier (air, inner layer)",
                 "center_post": "center post (inner layer)"}
        for k, label in names.items():
            if k in g2.regions:
                reg = g2.regions[k]
                regions[k + "_inner"] = Region(label, reg.length_mm, reg.width_mm, reg.area_mm2)
                counts[k + "_inner"] = g2.counts[k]
        for k in ("q_rib", "rotor_yoke"):
            regions[k], counts[k] = g2.regions[k], g2.counts[k]

        return RotorGeometry(
            inputs=r, topology=self.name, corners=c1, phi_OT=g1.phi_OT, phi_OB=g1.phi_OB,
            magnets=g1.magnets + g2.magnets, pockets=g1.pockets + g2.pockets, regions=regions, counts=counts,
            iron_polygons=iron, rib_min_mm=g2.rib_min_mm, yoke_min_mm=g2.yoke_min_mm, issues=tuple(issues),
            inner_corners=c2, phi_OT2=g2.phi_OT, phi_OB2=g2.phi_OB, channel_min_mm=self.channel_min(o, i))


# ---------------------------------------------------------------------------
# Surface magnets (WP36)
# ---------------------------------------------------------------------------

SPM_MIN_INTERPOLE_MM = 0.5     # below this (but above 0) the magnets nearly touch: warn (handling, leakage)


class SurfaceTopology(RotorTopology):
    """Surface-mounted magnets on an inner rotor (topology "SPM", WP36).

    Pole frame as the IPM rotors (+y = d-axis, psi = pi / poles). From the outside in: the non-magnetic retaining
    sleeve from the rotor surface Rr = Dr / 2 down to Rm = Rr - sleeve (none when 0), the magnet arc from Rm down to
    the back-iron surface Rbi = Rm - hm over +-theta_m = +-pole_arc psi, air between neighbouring magnets
    (theta_m .. psi on each side), and the back iron (rotor lamination) from Rbi down to the shaft. The air gap g
    is measured to the sleeve (or magnet) surface, so Dr = Dsi - 2 g as for the IPM rotors. Magnetization radial
    (along the radius at every point) or parallel (along the pole axis).

    Regions (per pole): ``magnet`` (radial, length hm, width the arc at mid-thickness), ``interpole`` (the air
    between magnets, one per pole: half on each side), ``rotor_yoke`` (back iron, tangential, pole pitch at its mid
    radius x its thickness) and ``sleeve`` (when there is one). Pockets (air, drawing and FEMM): the inter-pole air
    on each side of the pole. The sleeve is part of the magnetic gap (:meth:`RotorGeometry.sleeve_polygons` for
    drawing)."""

    code, name = "SPM", "surface magnets"

    @staticmethod
    def radii(r: RotorInputs) -> tuple[float, float, float]:
        """(Rm, Rbi, theta_m)."""
        Rm = r.Rr - r.sleeve
        return Rm, Rm - r.lm, r.pole_arc * r.psi

    def issues(self, r: RotorInputs) -> list[Issue]:
        out: list[Issue] = []
        E = lambda f, m, rel=(): out.append(Issue("error", f, m, related=rel))
        W = lambda f, m: out.append(Issue("warning", f, m))
        if r.Dsh >= r.Dr:
            E("rotor.Dsh_mm", "Shaft diameter must be smaller than rotor diameter.", ("stator.Dsi_mm", "stator.g_mm"))
            return out
        if not 0 < r.pole_arc <= 1:
            E("rotor.pole_arc", "Magnet pole-arc fraction must be above 0 and at most 1 (magnets touching).")
            return out
        if r.sleeve < 0:
            E("rotor.sleeve_mm", "Sleeve thickness cannot be negative.")
            return out
        if r.magnetization not in ("radial", "parallel"):
            E("rotor.magnetization", "Magnetization must be 'radial' or 'parallel'.")
            return out
        Rm, Rbi, th = self.radii(r)
        if Rbi - r.Rsh <= 0:
            E("rotor.lm_mm", "The magnets (and sleeve) leave no room for the rotor back iron; reduce the magnet "
                             "thickness or the shaft diameter.", ("rotor.Dsh_mm", "rotor.sleeve_mm"))
            return out
        if Rbi - r.Rsh < MIN_IRON_MM:
            E("rotor.lm_mm", f"Rotor back iron under the magnets is thinner than {MIN_IRON_MM} mm.",
              ("rotor.Dsh_mm", "rotor.sleeve_mm"))
        gap = 2 * Rm * math.sin(r.psi - th)
        if 0 < gap < SPM_MIN_INTERPOLE_MM:
            W("rotor.pole_arc", f"Neighbouring magnets are only {gap:.2f} mm apart at their outer edge: use 1 (a "
                                "closed ring) or leave a wider gap for assembly.")
        return out

    def build(self, r: RotorInputs) -> RotorGeometry:
        issues = self.issues(r)
        errors = [x for x in issues if x.level == "error"]
        if errors:
            raise ValueError("Invalid rotor geometry: " + "; ".join(f"{x.field}: {x.message}" for x in errors))
        Rr, Rsh, psi = r.Rr, r.Rsh, r.psi
        Rm, Rbi, th = self.radii(r)
        hm = r.lm
        r_mid = Rbi + hm / 2
        mag_poly = _clean(np.vstack([arc(Rbi, -th, th), arc(Rm, th, -th)]))
        mags = (Magnet(mag_poly, (0.0, 1.0), hm, 2 * th * r_mid, radial=r.magnetization == "radial"),)
        pockets = []
        if th < psi - 1e-12:
            right = _clean(np.vstack([arc(Rbi, th, psi), arc(Rm, psi, th)]))
            pockets += [right, _clean(_mirror(right))]
        yoke = _clean(np.vstack([arc(Rsh, -psi, psi), arc(Rbi, psi, -psi)]))
        iron = {"rotor_yoke": [yoke]}
        a_mag = th * (Rm ** 2 - Rbi ** 2)
        regions = {
            "magnet": Region("magnet (surface)", hm, 2 * th * r_mid, a_mag),
            "rotor_yoke": Region("rotor back iron", 2 * psi * (Rsh + Rbi) / 2, Rbi - Rsh, abs(polygon_area(yoke))),
        }
        counts = {"magnet": 1, "rotor_yoke": 1}
        if th < psi - 1e-12:
            regions["interpole"] = Region("air between magnets", hm, 2 * (psi - th) * r_mid,
                                          (psi - th) * (Rm ** 2 - Rbi ** 2))
            counts["interpole"] = 1
        if r.sleeve > 0:
            regions["sleeve"] = Region("retaining sleeve", r.sleeve, 2 * psi * (Rm + Rr) / 2,
                                       psi * (Rr ** 2 - Rm ** 2))
            counts["sleeve"] = 1
        shape = SpmShape(Rbi=Rbi, Rm=Rm, theta_m=th, hm=hm, sleeve=r.sleeve, magnetization=r.magnetization,
                         interpole_mm=max(0.0, 2 * Rm * math.sin(psi - th)), back_iron_mm=Rbi - Rsh)
        pt = _ray(Rbi, th)
        c = Corners(IT=(0.0, Rm), IB=(0.0, Rbi), OT=_ray(Rm, th), OB=pt, P0=(0.0, Rbi), D=_ray(Rm, th), C=pt)
        return RotorGeometry(
            inputs=r, topology=self.name, corners=c, phi_OT=th, phi_OB=th, magnets=mags, pockets=tuple(pockets),
            regions=regions, counts=counts, iron_polygons=iron, rib_min_mm=float("nan"), yoke_min_mm=Rbi - Rsh,
            issues=tuple(issues), spm=shape)


TOPOLOGIES: dict[str, RotorTopology] = {"I": BarTopology(), "V": VTopology(), "VV": DoubleVTopology(),
                                        "SPM": SurfaceTopology()}


def thin_sections(g: RotorGeometry) -> list[tuple[str, str, float]]:
    """(field, name, thickness mm) of the narrow iron webs a stamping die must cut: bridges, center posts and the
    double-V channel between the layers (D121). The caller compares them with the lamination thickness."""
    r = g.inputs
    if r.topology == "SPM":                     # no stamped webs: the lamination is a plain disc (WP36)
        return []
    out = [("rotor.tb_mm", "bridge" if r.inner is None else "outer-layer bridge", r.tb)]
    if r.topology in ("V", "VV") and r.tc > 0:
        out.append(("rotor.tc_mm", "center post" if r.inner is None else "outer-layer center post", r.tc))
    if r.inner is not None:
        i = r.inner
        out.append(("rotor.tb2_mm" if i.tb != r.tb else "rotor.tb_mm", "inner-layer bridge", i.tb))
        if i.tc > 0:
            out.append(("rotor.tc2_mm", "inner-layer center post", i.tc))
        out.append(("rotor.dm2_mm", "iron channel between the magnet layers (thinnest)", g.channel_min_mm))
    return out


def stamping_issues(g: RotorGeometry, lamination_mm: float) -> list[Issue]:
    """Warnings for webs thinner than STAMPING_MIN_LAMINATIONS x the lamination thickness (D121): stamping such a
    section becomes unreliable. One warning per field (the thinnest section on it)."""
    limit = STAMPING_MIN_LAMINATIONS * lamination_mm
    worst: dict[str, tuple[str, float]] = {}
    for f, name, t in thin_sections(g):
        if t < limit - 1e-9 and (f not in worst or t < worst[f][1]):
            worst[f] = (name, t)
    return [Issue("warning", f, f"The {name} is {t:.2f} mm, less than {STAMPING_MIN_LAMINATIONS:g} x the "
                                f"lamination thickness ({STAMPING_MIN_LAMINATIONS:g} x {lamination_mm:g} = "
                                f"{limit:.2f} mm): stamping a section this thin becomes unreliable.")
            for f, (name, t) in worst.items()]


def register_topology(t: RotorTopology) -> None:
    """Plug in a new rotor topology (e.g. delta, double-V; FUTURE.md)."""
    TOPOLOGIES[t.code] = t


def check_rotor(r: RotorInputs) -> list[Issue]:
    """Rotor geometry issues; errors are tagged ``part="rotor"`` (they stop the rotor from being drawn)."""
    return [replace(i, part="rotor") if i.level == "error" else i for i in TOPOLOGIES[r.topology].issues(r)]


def build_rotor(r: RotorInputs) -> RotorGeometry:
    """Build the rotor geometry; raises ValueError listing the errors if the inputs are invalid."""
    return TOPOLOGIES[r.topology].build(r)
