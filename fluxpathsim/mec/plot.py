"""MEC network overlay on the cross-section (WP11 review artifact; GUI debug view in WP24).

Draws the modelled sector to scale (WP06), then the network: nodes as dots, branches as
lines coloured by kind (iron, magnet, air leakage, saturated bridge flux source, air gap).
:func:`network_segments` gives the branch geometry alone (used by the GUI network view, WP24).
With a solution, line width follows |flux|. Matplotlib is imported lazily.
"""

from __future__ import annotations

import math

import numpy as np

KIND_STYLE = {
    "iron": dict(color="#52514e", lw=1.2, ls="-"),
    "magnet": dict(color="#e34948", lw=2.2, ls="-"),
    "air": dict(color="#2a78d6", lw=1.0, ls="--"),
    "bridge": dict(color="#e87ba4", lw=2.0, ls="-"),
    "gap": dict(color="#1baf7a", lw=0.6, ls="-"),
}
KIND_LABEL = {"iron": "iron branch", "magnet": "magnet (MMF source)", "air": "air leakage",
              "bridge": "bridge / center post", "gap": "air-gap permeance"}


def _rot(p, th):
    c, s = math.cos(th), math.sin(th)
    return (p[0] * c + p[1] * s, -p[0] * s + p[1] * c)


def _kind(br) -> str:
    n = br.name
    if br.kind == "flux_source" or "bridge" in n:
        return "bridge"
    if "magnet" in n:
        return "magnet"
    if n.startswith("gap"):
        return "gap"
    if any(t in n for t in ("slot", "open", "barrier", "slotair", "air")):     # "air": surface-magnet cells (WP36)
        return "air"
    return "iron"


def default_draw_angle(sp) -> float:
    """Rotor angle that places the modelled rotor poles exactly in the stator sector window."""
    return -sp.tau / 2 + math.pi / (2 * sp.p)


def draw_window(sp, theta_r: float) -> tuple:
    """Angular window (rad, drawing frame: from +y, clockwise) one sector wide that holds the modelled rotor poles
    at rotor angle theta_r; at :func:`default_draw_angle` it is the stator sector [-tau/2, sector - tau/2)."""
    lo = theta_r - math.pi / (2 * sp.p)
    return lo, lo + sp.sector_angle


def network_segments(sp, rp, theta_r: float, net=None) -> list:
    """Drawing geometry of every branch of the network assembled at rotor angle ``theta_r`` (mechanical, rad):
    a list of ``(branch index, (xa, ya), (xb, yb), kind)`` in mm, stator frame. Rotor nodes are rotated by
    theta_r; all nodes are wrapped into :func:`draw_window` (the rotor poles stay whole) and each branch's far end
    is drawn at the periodic image nearest its near end, so no line crosses the window. Shared by
    :func:`draw_network` and the GUI network view (WP24)."""
    from fluxpathsim.mec.builder import assemble

    if net is None:
        net = assemble(sp, rp, theta_r, np.zeros(3))
    S = sp.sector_angle
    lo = draw_window(sp, theta_r)[0]

    def wrap(p):
        ang = math.atan2(p[0], p[1])                 # drawing angle: from +y (d-axis frame), clockwise
        m = math.floor((ang - lo) / S)
        return _rot(p, -m * S) if m else p          # _rot(p, a) adds a to the drawing angle

    xy = {k: wrap((v[0] * 1e3, v[1] * 1e3)) for k, v in sp.info["xy"].items()}
    for k, v in rp.info["xy"].items():
        xy["r." + k] = wrap(_rot((v[0] * 1e3, v[1] * 1e3), theta_r))

    def pos(name):
        if name in xy:
            return xy[name]
        if name.endswith("~") and name[:-1] in xy:            # anti-periodic image of a node
            return _rot(xy[name[:-1]], S)
        return None

    out = []
    for k, br in enumerate(net.branches):
        a, b = pos(br.a), pos(br.b)
        if a is None or b is None:
            continue
        b = min((_rot(b, m * S) for m in (-1, 0, 1)), key=lambda q: math.dist(q, a))
        out.append((k, a, b, _kind(br)))
    return out


def network_nodes(sp, rp, theta_r: float) -> np.ndarray:
    """Node positions (mm, stator frame, wrapped into the sector window) for drawing."""
    S, lo = sp.sector_angle, draw_window(sp, theta_r)[0]
    pts = []
    raw = [(v[0] * 1e3, v[1] * 1e3) for v in sp.info["xy"].values()]
    raw += [_rot((v[0] * 1e3, v[1] * 1e3), theta_r) for v in rp.info["xy"].values()]
    for p in raw:
        m = math.floor((math.atan2(p[0], p[1]) - lo) / S)
        pts.append(_rot(p, -m * S) if m else p)
    return np.array(pts)


def draw_network(design, sp, rp, theta_r: float | None = None, ax=None, solution=None, title: str | None = None):
    """Overlay the network on the modelled sector. The window is the stator sector [-tau/2, sector - tau/2];
    theta_r defaults to :func:`default_draw_angle` so the rotor poles fill it. Pass the matching solution."""
    from matplotlib.lines import Line2D

    from fluxpathsim.geometry.draw import draw_cross_section

    if theta_r is None:
        theta_r = default_draw_angle(sp)
    ax = draw_cross_section(design, "sector", ax=ax, color_by="material", legend=False, arrows=False,
                            rotor_angle_deg=math.degrees(theta_r), title=title or "",
                            window=draw_window(sp, theta_r))
    for c in ax.collections:
        c.set_alpha(0.35)
    net = solution.network if solution is not None else None
    phi_max = max(abs(f) for f in solution.phi) if solution is not None else None
    for k, a, b, kind in network_segments(sp, rp, theta_r, net):
        st = dict(KIND_STYLE[kind])
        if solution is not None and phi_max:
            st["lw"] = 0.4 + 3.0 * abs(solution.phi[k]) / phi_max
        ax.plot([a[0], b[0]], [a[1], b[1]], solid_capstyle="round", **st)
    pts = network_nodes(sp, rp, theta_r)
    ax.plot(pts[:, 0], pts[:, 1], "o", ms=3, color="#0b0b0b")
    handles = [Line2D([0], [0], **KIND_STYLE[k], label=KIND_LABEL[k]) for k in KIND_STYLE]
    ax.legend(handles=handles, loc="upper left", bbox_to_anchor=(1.01, 1.0), fontsize=8, frameon=False)
    return ax
