"""Magnet-face segmentation for rotor networks (D83).

MEC networks work best when the flux runs along the network's branches (Paul Turnbull). A single node on a whole
magnet face acts as an ideal conductor along that face: flux can cross it with no iron to pass through. The v1
V-rotor network had one node under both magnets (yoke) and one on each magnet top (pole cap); FEMM showed the
cross-saturation this causes (P5, WP07 runs). These helpers split a face into segment nodes and connect them so the
flux follows the iron. They take plain geometry (pole-frame points in mm) so any rotor builder can use them: the
single-layer bar / V builder today, a double-V builder later (one call per magnet face and per inter-layer channel).

Pole frame: x tangential, y radial, the pole centre on +y (as :mod:`fluxpathsim.geometry.rotor`).
"""

from __future__ import annotations

import math
from typing import Callable, Optional, Sequence

import numpy as np

MU0 = 4e-7 * math.pi

DEFAULT_SEGMENTS = 3     # D83: segments per magnet face (converged within about 1 point of 4-8; no flux-map penalty)


def face_nodes(prefix: str, a: Sequence[float], b: Sequence[float], n: int) -> list:
    """``n`` nodes at the centres of n equal parts of the face a -> b: ``[(f"{prefix}{j}", (x, y)), ...]``, j = 0
    nearest ``a``."""
    return [(f"{prefix}{j}", (a[0] + (j + 0.5) / n * (b[0] - a[0]), a[1] + (j + 0.5) / n * (b[1] - a[1])))
            for j in range(n)]


def ray_fraction(phi: float, a: Sequence[float], b: Sequence[float]) -> Optional[float]:
    """Fraction along a -> b where the ray from the centre at angle ``phi`` (from +y, towards +x) meets the line
    through a and b; None if parallel."""
    d = np.array([math.sin(phi), math.cos(phi)])
    a_ = np.asarray(a, float)
    e = np.asarray(b, float) - a_
    den = d[0] * (-e[1]) - d[1] * (-e[0])
    if abs(den) < 1e-15:
        return None
    return float((d[0] * a_[1] - d[1] * a_[0]) / den)


def nodes_under_ray(phi: float, a: Sequence[float], b: Sequence[float], nodes: Sequence[str],
                    tol: float = 1e-9) -> list:
    """Of the face nodes from :func:`face_nodes` (a -> b), the one under the point where the ray at ``phi`` meets
    the face (clamped to the face's ends), as ``[(node, 1.0)]``. A ray landing on the boundary between two nodes
    gives both, half each, so a mirror-symmetric face stays symmetric (e.g. the d-axis cap cell over a bar)."""
    n = len(nodes)
    f = ray_fraction(phi, a, b)
    x = (0.0 if f is None else f) * n
    k = round(x)
    if 0 < k < n and abs(x - k) < tol:
        return [(nodes[k - 1], 0.5), (nodes[k], 0.5)]
    j = int(min(max(math.floor(x), 0), n - 1))
    return [(nodes[j], 1.0)]


def node_under_ray(phi: float, a: Sequence[float], b: Sequence[float], nodes: Sequence[str]) -> str:
    """The single face node under the ray (see :func:`nodes_under_ray`; on a boundary, the one towards b)."""
    return nodes_under_ray(phi, a, b, nodes)[-1][0]


def add_depth_chain(net, chain: Sequence[tuple], r_floor_mm: float, L: float, kst: float, mu_r: float,
                    bh=None, name: str = "chain", key: str = "", min_depth_mm: float = 0.3,
                    depth: Optional[Callable[[tuple], float]] = None) -> list:
    """Iron branches along a chain of nodes ``[(node, (x_mm, y_mm)), ...]`` (e.g. rib bottom - face nodes - V
    tip). Each branch joins consecutive nodes: length = their distance; section = iron depth at the midpoint x L x
    kst, the depth being ``depth(midpoint)`` (mm) or by default the radial depth to ``r_floor_mm`` (the shaft for a
    rotor yoke; the next layer's outer face for an inter-layer channel). Branch ``k`` is named ``f"{name}{k}"``.
    Returns the branch names."""
    names = []
    for k, ((na, pa), (nb, pb)) in enumerate(zip(chain[:-1], chain[1:])):
        length = math.hypot(pb[0] - pa[0], pb[1] - pa[1]) * 1e-3
        mid = (0.5 * (pa[0] + pb[0]), 0.5 * (pa[1] + pb[1]))
        dmm = depth(mid) if depth is not None else math.hypot(*mid) - r_floor_mm
        area = max(dmm, min_depth_mm) * 1e-3 * L * kst
        nm = f"{name}{k}"
        net.reluctance(na, nb, length / (MU0 * mu_r * area), name=nm, length_m=length, area_m2=area, key=key, bh=bh)
        names.append(nm)
    return names
