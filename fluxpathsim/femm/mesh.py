"""FEMM mesh settings (WP25) for the batch runs and the mesh study.

The WP07 Prius runs used a 107,861-node mesh and took about 2 minutes per solve: a 15 x 15 x 3 map would take about
13 hours. Most of the nodes are near the air gap. A setting changes the mesh only, never the geometry:

* ``gap`` — mesh size of the two air-gap air rings as a fraction of the gap g (WP07: 1/3);
* ``age`` — maximum segment of the air-gap-element arcs (deg; WP07: 0.25);
* ``iron`` — mesh size of the stator and rotor iron as a fraction of the tooth width (None: FEMM's automesh);
* ``smart`` — FEMM's "smart mesh" (refines corners and narrow regions; on by default in FEMM 4.2 builds from
  2018): None leaves FEMM's default, 0 turns it off, 1 on (``mi_smartmesh``; ignored where pyfemm lacks it).

Presets for exported models: ``PRESETS`` (coarse / normal / fine).

The ``mesh`` stage of ``run_femm`` solves the same two points (no load and the MTPA point at Imax, middle averaging
position) with every setting and tabulates flux linkages, torque, nodes and solve time against ``baseline``; Paul
picks the setting for the batch runs from that table.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class MeshSetting:
    gap: float = 1 / 3
    age: float = 0.25
    iron: Optional[float] = None
    smart: Optional[int] = None
    lump_bars: bool = False
    note: str = ""

    def build_kwargs(self, design) -> dict:
        """Keyword arguments of :func:`fluxpathsim.femm.model.build_model`."""
        kw = {"gap_mesh_fraction": self.gap, "age_maxseg_deg": self.age, "smartmesh": self.smart}
        if self.lump_bars:
            kw["lump_bars"] = True
        if self.iron is not None:
            from fluxpathsim.model import derived
            wt = design.stator.wt_mm if design.stator.wt_mm is not None else derived(design).wt_mm
            kw["iron_mesh_mm"] = self.iron * float(wt)
        return kw

    def describe(self) -> str:
        iron = "automesh" if self.iron is None else f"{self.iron:.3g} x tooth width"
        smart = {None: "FEMM default", 0: "off", 1: "on"}[self.smart]
        lump = ", bars lumped per slot (D118)" if self.lump_bars else ""
        return f"gap mesh {self.gap:.3g} g, AGE arcs {self.age:g} deg, iron {iron}, smart mesh {smart}{lump}"


MESH_SETTINGS = {
    "baseline": MeshSetting(note="WP07 runs (Prius 107,861 nodes, about 2 min a solve)"),
    "smart-off": MeshSetting(smart=0),
    "gap-half": MeshSetting(gap=0.5, age=0.5),
    "gap-half-smart-off": MeshSetting(gap=0.5, age=0.5, smart=0),
    "gap-full-smart-off": MeshSetting(gap=1.0, age=1.0, smart=0),
    "gap-half-iron-smart-off": MeshSetting(gap=0.5, age=0.5, iron=1 / 3, smart=0),
    # D118: bar (hairpin) stators with the same-phase bars of a slot drawn as one block (no thin air strips between
    # bars); identical to "gap-half" / "baseline" for round wire
    "gap-half-lumped": MeshSetting(gap=0.5, age=0.5, lump_bars=True,
                                   note="normal mesh, bars lumped per slot (quick hairpin runs)"),
    "baseline-lumped": MeshSetting(lump_bars=True, note="fine mesh, bars lumped per slot"),
    "coarse-lumped": MeshSetting(gap=1.0, age=1.0, smart=0, lump_bars=True,
                                 note="coarse mesh, bars lumped per slot (fallback if a solve is still slow)"),
}
DEFAULT_MESH = "baseline"            # the batch runs and the accuracy harness (WP07 / WP25 validation mesh)

# Presets for exported models (WP29). "fine" is the WP07 validation mesh (Prius about 108,000 nodes, about 2 min a
# solve); "normal" halves the gap layers and the air-gap-element arcs; "coarse" uses one gap layer and smart mesh
# off, for quick looks. normal / coarse are set from the WP25 study settings ("gap-half", "gap-full-smart-off");
# their accuracy against "fine" is what the mesh stage of run_femm measures on a given motor.
PRESETS = {
    "fine": MESH_SETTINGS["baseline"],
    "normal": MESH_SETTINGS["gap-half"],
    "coarse": MESH_SETTINGS["gap-full-smart-off"],
}
DEFAULT_PRESET = "normal"


def names() -> list:
    """Every name ``get`` accepts: the export presets, then the study settings (for command-line choices)."""
    return list(PRESETS) + [k for k in MESH_SETTINGS if k not in PRESETS]


def get(name: str) -> MeshSetting:
    """A study setting (``MESH_SETTINGS``) or an export preset (``PRESETS``) by name."""
    if name in MESH_SETTINGS:
        return MESH_SETTINGS[name]
    if name in PRESETS:
        return PRESETS[name]
    raise KeyError(f"No mesh setting '{name}'. Known: {', '.join(list(PRESETS) + list(MESH_SETTINGS))}")
