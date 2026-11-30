"""MEC network debug view (WP24, spec §1 principle 3 "traceable" and §6.1 "Results - MEC network"). Qt-free.

The network of the modelled sector is solved at one operating point and one rotor position and drawn over the
cross-section: nodes as dots, branches as lines whose width follows |flux| and whose colour shows either the branch
type or the branch flux density (the same single-hue scale as the geometry view's B colouring). Hovering a branch
gives its name, region key, flux, MMF drop, flux density, length and area, so every result can be traced to the
flux and MMF drop in each branch.

* :class:`NetworkView` holds the choices (point, rotor position, colouring) and the last solved
  :class:`NetworkSnapshot`; :meth:`NetworkView.draw` draws it on a Matplotlib figure and :meth:`NetworkView.hover`
  answers the mouse.
* Points: no load (id = iq = 0), the rated point (MTPA at Imax, base speed; needs results), any envelope point
  chosen by speed (needs results; shows the flux-weakening and MTPV conditions), the typical traction point (1/3 Imax
  torque at 1/3 maximum speed, D78) and the demagnetization check
  (id = -Imax, iq = 0). A permanent tab of the Results page (Paul, after WP24), coloured by |B| by default so flux
  bottlenecks stand out. Positions: the flux map's averaging positions (the middle one is d-axis aligned).
* The network and solver are the run's own (``machine.machine_parts`` with saturable iron, ``builder.flux_linkage``),
  so the branch values are exactly those behind the flux maps. One solve takes a few milliseconds.
"""

from __future__ import annotations

import csv
import io
import math
from dataclasses import dataclass, field
from typing import Optional

import numpy as np

POINTS = {"no_load": "No load (id = iq = 0)", "rated": "Rated point (MTPA at Imax)",
          "typical": "Typical point (1/3 Imax torque, 1/3 max speed)",
          "envelope": "Envelope point (choose the speed)", "demag": "Demagnetization check (id = -Imax, iq = 0)"}
NEEDS_RESULTS = ("rated", "typical", "envelope")
COLOURINGS = {"kind": "Branch type", "B": "Flux density |B|"}
KIND_TEXT = {"iron": "iron", "magnet": "magnet", "air": "air leakage", "bridge": "bridge / post",
             "gap": "air gap"}
NO_AREA_COLOUR = "#9a9893"


@dataclass
class BranchInfo:
    index: int
    name: str
    key: str
    kind: str                         # drawing kind: iron / magnet / air / bridge / gap
    saturable: bool
    flux_Wb: float
    mmf_drop_A: float
    B_T: float                        # nan where the branch has no cross-section
    length_mm: float
    area_mm2: float
    a: tuple                          # (x, y) mm
    b: tuple
    pieces: tuple = ()                # ((a, b), ...) drawn segments: two where the branch crosses the sector edge (WP41)

    def segments(self) -> tuple:
        return self.pieces or ((self.a, self.b),)

    def text(self) -> str:
        parts = [f"{self.name}" + (f" [{self.key}]" if self.key and self.key != self.name else ""),
                 f"{KIND_TEXT.get(self.kind, self.kind)}{', saturable' if self.saturable else ''}",
                 f"flux {self.flux_Wb * 1e3:.4g} mWb", f"MMF drop {self.mmf_drop_A:.4g} A"]
        if math.isfinite(self.B_T):
            parts.append(f"B {abs(self.B_T):.3g} T")
        if math.isfinite(self.length_mm):
            parts.append(f"l {self.length_mm:.3g} mm")
        if math.isfinite(self.area_mm2):
            parts.append(f"A {self.area_mm2:.4g} mm2")
        return ", ".join(parts)


@dataclass
class NetworkSnapshot:
    design: object
    sp: object
    rp: object
    theta_r: float                    # rotor angle (mechanical, rad)
    position_index: int
    n_positions: int
    point: str
    i_d: float                        # A peak
    i_q: float
    lambda_d: float                   # Wb
    lambda_q: float
    branches: list = field(default_factory=list)
    n_nodes: int = 0
    n_saturable: int = 0
    kcl_residual: float = float("nan")
    kvl_residual: float = float("nan")
    iterations: Optional[int] = None
    label: str = ""                   # point description for the title (envelope points)

    def title(self) -> str:
        deg = math.degrees(self.theta_r - self.sp.phi_A) * self.sp.p
        name = self.label or POINTS[self.point].split(' (')[0]
        return (f"{name}: id {self.i_d:.4g} A, iq {self.i_q:.4g} A peak; "
                f"rotor position {self.position_index + 1} of {self.n_positions} ({deg:+.1f} deg el. from d-axis)")

    def info_text(self) -> str:
        it = f", {self.iterations} Newton iterations" if self.iterations is not None else ""
        return (f"Sector network: {self.n_nodes} nodes, {len(self.branches)} branches ({self.n_saturable} saturable)"
                f"{it}; lambda_d {_mwb(self.lambda_d)} mWb, lambda_q {_mwb(self.lambda_q)} mWb; "
                f"flux balance residual {self.kcl_residual:.1e}, loop MMF residual {self.kvl_residual:.1e}.")

    def table(self) -> list[dict]:
        return [{"branch": b.name, "key": b.key, "type": b.kind, "saturable": b.saturable, "flux_Wb": b.flux_Wb,
                 "mmf_drop_A": b.mmf_drop_A, "B_T": b.B_T, "length_mm": b.length_mm, "area_mm2": b.area_mm2}
                for b in self.branches]

    def csv_text(self) -> str:
        rows = self.table()
        buf = io.StringIO()
        buf.write(f"# {self.design.name}: {self.title()}\n")
        w = csv.DictWriter(buf, fieldnames=list(rows[0]) if rows else ["branch"], lineterminator="\n")
        w.writeheader()
        w.writerows(rows)
        return buf.getvalue()


def _mwb(x: float) -> str:
    return "0" if abs(x) < 1e-9 else f"{x * 1e3:.4g}"


def envelope_points(results) -> list:
    """(index into results.points, text) of the reachable envelope points, for the speed selector."""
    if results is None:
        return []
    return [(k, f"{p.rpm:.0f} rpm: {p.T_shaft:.4g} N m, {p.P_shaft / 1e3:.4g} kW ({p.region or '-'})")
            for k, p in enumerate(results.points) if p is not None and p.rpm > 0]


def default_envelope_index(results) -> Optional[int]:
    """The maximum-power point (where the voltage and current limits both bite)."""
    pts = envelope_points(results)
    if not pts:
        return None
    return max(pts, key=lambda kp: results.points[kp[0]].P_shaft)[0]


def _point_currents(point: str, design, results, envelope_index=None) -> tuple[float, float, str]:
    if point == "no_load":
        return 0.0, 0.0, ""
    if point == "demag":
        return -float(design.operating.Imax_A), 0.0, ""
    if point in NEEDS_RESULTS and results is None:
        raise ValueError(f"The {POINTS[point].split(' (')[0].lower()} needs results: press Run first.")
    if point == "rated":
        return float(results.rated.i_d), float(results.rated.i_q), ""
    if point == "typical":
        t = getattr(results, "typical", None)
        if t is None:
            raise ValueError("These results have no typical point (fixed mode, or not reachable).")
        return float(t.i_d), float(t.i_q), f"Typical point {t.rpm:.0f} rpm ({t.region or '-'}, {t.T_shaft:.4g} N m)"
    if point == "envelope":
        k = default_envelope_index(results) if envelope_index is None else int(envelope_index)
        if k is None or not 0 <= k < len(results.points) or results.points[k] is None:
            raise ValueError("No reachable envelope point at that speed.")
        p = results.points[k]
        return float(p.i_d), float(p.i_q), f"Envelope point {p.rpm:.0f} rpm ({p.region or '-'}, {p.T_shaft:.4g} N m)"
    raise ValueError(f"Point must be one of {', '.join(POINTS)}.")


def solve_snapshot(design, point: str = "no_load", position: Optional[int] = None, results=None,
                   n_positions: int = 5, envelope_index: Optional[int] = None) -> NetworkSnapshot:
    """Solve the sector network at a point and rotor position (index into the averaging positions; default the
    middle, d-axis aligned one). The positions are the results' flux-map positions when results are given."""
    from fluxpathsim.fluxmap import averaging_positions
    from fluxpathsim.mec import builder, machine
    from fluxpathsim.mec.plot import network_segments

    sp, rp = machine.machine_parts(design, saturable=True)
    if results is not None and getattr(results, "flux_map", None) is not None:
        positions = np.asarray(results.flux_map.positions, float)
    else:
        positions = averaging_positions(sp, n_positions)
    n = len(positions)
    k = (n - 1) // 2 if position is None else int(position)
    if not 0 <= k < n:
        raise ValueError(f"Rotor position must be 0 to {n - 1}.")
    th = float(positions[k])
    i_d, i_q, label = _point_currents(point, design, results, envelope_index)
    fl = builder.flux_linkage(sp, rp, th, i_d, i_q)
    sol = fl.solution
    net = sol.network
    segs: dict = {}
    for kk, a, b, kind in network_segments(sp, rp, th, net):
        segs.setdefault(kk, ([], kind))[0].append((a, b))
    branches = []
    for kk, br in enumerate(net.branches):
        if kk not in segs:
            continue
        pieces, kind = segs[kk]
        a, b = pieces[0][0], pieces[-1][1]
        area = br.area_m2 or float("nan")
        branches.append(BranchInfo(kk, br.name, br.key or "", kind, br.bh is not None, float(sol.phi[kk]),
                                   float(sol.drop[kk]), float(sol.phi[kk] / br.area_m2) if br.area_m2 else float("nan"),
                                   (br.length_m or float("nan")) * 1e3, area * 1e6, a, b, tuple(pieces)))
    return NetworkSnapshot(design, sp, rp, th, k, n, point, i_d, i_q, float(fl.lambda_d), float(fl.lambda_q),
                           branches, len(net.nodes) if hasattr(net, "nodes") else 0,
                           sum(1 for br in net.branches if br.bh is not None), float(sol.kcl_residual),
                           float(sol.kvl_residual), sol.info.get("iterations"), label)


def _seg_dist(p, a, b) -> float:
    ax, ay = a
    bx, by = b
    dx, dy = bx - ax, by - ay
    L2 = dx * dx + dy * dy
    t = 0.0 if L2 == 0 else max(0.0, min(1.0, ((p[0] - ax) * dx + (p[1] - ay) * dy) / L2))
    return math.hypot(p[0] - (ax + t * dx), p[1] - (ay + t * dy))


class NetworkView:
    """Choices and the last snapshot of the MEC network view."""

    def __init__(self):
        self.point = "no_load"
        self.position: Optional[int] = None       # None: the middle (d-axis aligned) position
        self.envelope_index: Optional[int] = None  # None: the maximum-power point
        self.colour = "B"                          # flux density first: bottlenecks stand out (Paul)
        self.snapshot: Optional[NetworkSnapshot] = None
        self.error = ""
        self._sig = None

    def points_available(self, results) -> list[str]:
        return [p for p in POINTS if p not in NEEDS_RESULTS or (results is not None and (
            p != "typical" or getattr(results, "typical", None) is not None))]

    def update(self, design, results=None, stale: bool = False) -> Optional[NetworkSnapshot]:
        """Re-solve when the design, results or choices changed. Results that are out of date are not used (the
        rated point then falls back to no load)."""
        res = None if stale else results
        if self.point in NEEDS_RESULTS and res is None:
            self.point = "no_load"
        if self.envelope_index is not None and (res is None or self.envelope_index >= len(res.points)):
            self.envelope_index = None
        sig = (None if design is None else design.model_dump_json(), id(res), self.point, self.position,
               self.envelope_index)
        if sig == self._sig and (self.snapshot is not None or self.error):
            return self.snapshot
        self._sig = sig
        self.snapshot, self.error = None, ""
        if design is None:
            self.error = "Enter a valid design to see its magnetic circuit."
            return None
        try:
            self.snapshot = solve_snapshot(design, self.point, self.position, res,
                                           envelope_index=self.envelope_index)
        except Exception as e:                    # a solve problem must not take the window down
            self.error = f"Cannot solve the network here: {type(e).__name__}: {e}"
        return self.snapshot

    def positions_text(self) -> list[str]:
        s = self.snapshot
        if s is None:
            return []
        out = []
        n = s.n_positions
        for k in range(n):
            out.append(f"{k + 1} of {n}" + (" (d-axis aligned)" if k == (n - 1) // 2 else ""))
        return out

    def draw(self, fig):
        """Draw the snapshot (or the reason there is none) on a Matplotlib figure. Returns the axes."""
        from matplotlib import colors as mcolors
        from matplotlib.collections import LineCollection
        from matplotlib.lines import Line2D

        from fluxpathsim.geometry.draw import B_CMAP, B_RANGE_T, draw_cross_section
        from fluxpathsim.mec.plot import KIND_LABEL, KIND_STYLE, draw_window, network_nodes

        fig.clear()
        ax = fig.add_subplot(1, 1, 1)
        s = self.snapshot
        if s is None:
            ax.set_axis_off()
            ax.text(0.5, 0.5, self.error or "Nothing to show.", ha="center", va="center", transform=ax.transAxes,
                    color="#6b6b6b", wrap=True)
            return ax
        sp = s.sp
        draw_cross_section(s.design, "sector", ax=ax, color_by="material", legend=False, arrows=False,
                           labels=False, rotor_angle_deg=math.degrees(s.theta_r), title=s.title(),
                           window=draw_window(sp, s.theta_r))
        for c in ax.collections:
            c.set_alpha(0.3)
        phi_max = max((abs(b.flux_Wb) for b in s.branches), default=0.0) or 1.0
        cmap = __import__("matplotlib").colormaps[B_CMAP]
        norm = mcolors.Normalize(*B_RANGE_T)
        segs, cols, widths, styles = [], [], [], []
        for b in s.branches:
            st = KIND_STYLE[b.kind]
            for pa, pb in b.segments():                  # two pieces where the branch crosses the sector edge
                segs.append([pa, pb])
                widths.append(0.4 + 3.2 * abs(b.flux_Wb) / phi_max)
                if self.colour == "B":
                    cols.append(cmap(norm(abs(b.B_T))) if math.isfinite(b.B_T) else NO_AREA_COLOUR)
                    styles.append("solid")
                else:
                    cols.append(st["color"])
                    styles.append("dashed" if st.get("ls") == "--" else "solid")
        lc = LineCollection(segs, colors=cols, linewidths=widths, linestyles=styles, capstyle="round", zorder=5)
        ax.add_collection(lc)
        pts = network_nodes(sp, s.rp, s.theta_r)
        ax.plot(pts[:, 0], pts[:, 1], "o", ms=2.5, color="#0b0b0b", zorder=6)
        if self.colour == "B":
            sm = __import__("matplotlib").cm.ScalarMappable(norm=norm, cmap=cmap)
            fig.colorbar(sm, ax=ax, fraction=0.04, pad=0.02, label="|B| in branch (T)").ax.tick_params(labelsize=7)
        else:
            handles = [Line2D([0], [0], **KIND_STYLE[k], label=KIND_LABEL[k]) for k in KIND_STYLE]
            fig.legend(handles=handles, loc="outside right upper", fontsize=7, frameon=False)
        return ax

    def hover(self, x, y, tol_mm: float = 1.0) -> str:
        """Text for the branch nearest (x, y) mm within ``tol_mm`` (empty if none)."""
        s = self.snapshot
        if s is None or x is None or y is None:
            return ""
        best, dmin = None, tol_mm
        for b in s.branches:
            d = min(_seg_dist((x, y), pa, pb) for pa, pb in b.segments())
            if d < dmin:
                best, dmin = b, d
        return best.text() if best is not None else ""
