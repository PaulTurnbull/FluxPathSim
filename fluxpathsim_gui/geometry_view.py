"""Hit testing and hover text for the live cross-section (WP22, spec §6.1: hover shows the dimension, click
highlights the input field). Qt-free; uses the same keyed polygons as the drawing (``geometry.draw.motor_patches``),
in mm with the rotor at angle 0, so mouse coordinates on the canvas map straight onto them.
"""

from __future__ import annotations

import math
from typing import Optional

import numpy as np

_KIND_PRIORITY = {"magnet": 0, "copper": 1, "air": 2, "iron": 3}


def _area(poly: np.ndarray) -> float:
    x, y = poly[:, 0], poly[:, 1]
    return 0.5 * abs(float(np.dot(x, np.roll(y, 1)) - np.dot(y, np.roll(x, 1))))


class GeometryHitTester:
    """Which drawn region is under a point. Rebuilt only when the design changes."""

    def __init__(self):
        self._sig: Optional[str] = None
        self._items: list = []            # (priority, area, key, Path, bbox)
        self._R_shaft = 0.0
        self._R_out = 0.0

    def update(self, design) -> None:
        if design is None:
            self._sig, self._items = None, []
            return
        sig = design.model_dump_json()
        if sig == self._sig:
            return
        from matplotlib.path import Path as MplPath

        from fluxpathsim.geometry.draw import motor_patches
        from fluxpathsim.model import derived

        der = derived(design)
        items = []
        if der.stator is not None or der.rotor is not None:
            for p in motor_patches(der.stator, der.rotor, bars=getattr(der.winding, "bars", None)):
                poly = np.asarray(p.polygon, float)
                items.append((_KIND_PRIORITY.get(p.kind, 9), _area(poly), p.key, MplPath(poly),
                              (poly[:, 0].min(), poly[:, 0].max(), poly[:, 1].min(), poly[:, 1].max())))
        items.sort(key=lambda t: (t[0], t[1]))
        self._items = items
        self._R_shaft = der.rotor.inputs.Rsh if der.rotor is not None else 0.0
        self._R_out = der.stator.inputs.Ro if der.stator is not None else 0.0
        self._sig = sig

    def hit(self, x: float, y: float) -> Optional[str]:
        """Key of the region at (x, y) mm, e.g. "rotor.bridge[0][1]"; "rotor.shaft" inside the shaft; None outside."""
        if x is None or y is None or not self._sig:
            return None
        for _, _, key, path, (x0, x1, y0, y1) in self._items:
            if x0 <= x <= x1 and y0 <= y <= y1 and path.contains_point((x, y)):
                return key
        if math.hypot(x, y) < self._R_shaft:
            return "rotor.shaft"
        return None


REGION_NAMES = {
    "tooth_tip": "tooth tip", "tooth_body": "tooth body", "yoke": "stator yoke", "slot": "slot opening / air",
    "winding": "winding", "magnet": "magnet", "pocket": "magnet pocket (air)", "bridge": "bridge",
    "center_post": "center post", "pole_cap": "pole cap", "q_rib": "q-axis rib", "rotor_yoke": "rotor yoke",
    "shaft": "shaft", "channel": "channel between magnet layers", "bridge_inner": "bridge (inner layer)",
    "center_post_inner": "center post (inner layer)",
}


def region_name(key: str) -> str:
    """"rotor.bridge[2][1]" -> "rotor bridge (pole 3)"."""
    base = key.split("[", 1)[0]
    part, _, region = base.partition(".")
    idx = [int(s) for s in key[len(base):].strip("[]").split("][") if s.strip()] if "[" in key else []
    name = f"{part} {REGION_NAMES.get(region, region.replace('_', ' '))}"
    if part == "rotor" and idx:
        name += f" (pole {idx[0] + 1})"
    elif part == "stator" and idx:
        name += f" ({'slot' if region in ('slot', 'winding') else 'tooth'} {idx[0] + 1})"
    return name
