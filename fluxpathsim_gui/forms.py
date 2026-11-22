"""Form definitions for the input tabs, built from the model's field metadata (WP21, spec §6.1).

Every input of :mod:`fluxpathsim.model` carries a symbol, unit, label, tooltip and typical range; this module turns
those into :class:`FieldSpec` records grouped into the five input tabs (Stator, Rotor, Winding, Materials,
Operating). Nothing here is written by hand per field except the tab placement of the overrides, the choice
labels and which optional fields mean "derived default" (``auto``).

Field kinds: ``float``, ``int``, ``choice`` (enumerations and library names), ``float_list`` (speed list) and
``text`` (design name and notes).

``auto`` fields hold ``None`` for "use the derived value": tooth width and yoke height (S3 rule), shaft
diameter (0.3 Dr), coil pitch (best pitch) and the four overrides (Carter coefficient, end-turn length, phase
resistance, friction and windage). The GUI shows the derived value greyed with an override check box
(spec §6.1); ticking it copies the derived value into the field for editing.
"""

from __future__ import annotations

import functools
import re
import typing
from dataclasses import dataclass, field, replace
from typing import Any, Literal, Optional

from fluxpathsim.model import (ROTOR_CLASSES, Materials, OperatingSpec, Overrides, Stator, Winding, field_info)

# Rotor first, with the pole count, so the stator and rotor draw correctly from the start (Paul, 2026-11-16, D92)
TAB_KEYS = ("rotor", "stator", "winding", "materials", "operating")
TAB_TITLES = {"stator": "Stator", "rotor": "Rotor", "winding": "Winding", "materials": "Materials",
              "operating": "Operating"}

#: optional inputs whose empty value means "derived default"
AUTO_FIELDS = ("stator.wt_mm", "stator.hy_mm", "rotor.Dsh_mm", "winding.coil_pitch_slots",
               "overrides.carter", "overrides.end_turn_length_mm", "overrides.Rs_ohm",
               "overrides.mech_loss_W_per_krpm2", "overrides.wire_awg", "overrides.wire_strands",
               "stator.bs_mm", "winding.bar_width_mm", "winding.bar_height_mm",
               "winding.hairpin_leg_ext_mm", "overrides.end_leakage_coeff",
               "rotor.tb2_mm", "rotor.magnet_fill2")

#: overrides of derived quantities, shown in the "Derived" section of a tab (spec §6.1)
OVERRIDE_TABS = {"overrides.carter": "stator", "overrides.end_turn_length_mm": "winding",
                 "overrides.Rs_ohm": "winding", "overrides.mech_loss_W_per_krpm2": "materials",
                 "overrides.wire_awg": "winding", "overrides.wire_strands": "winding",
                 "overrides.end_leakage_coeff": "winding"}

#: inputs shown on another tab than their design group (stored where they were: winding.poles stays in the file's
#: winding group); listed in the order they follow the tab's first field
MOVED_INPUTS = {"winding.poles": "rotor"}
#: inputs shown on a second tab as well (same field, same value; tab_of() gives the home tab). The slot and
#: conductor choice lives with the stator geometry but decides which Winding inputs apply, so it is also the
#: first row of the Winding tab - the way back from bar to round wire is then on the tab that changed (Paul,
#: 2026-11-19).
ALSO_SHOWN = {"stator.slot_type": "winding",
              # the air gap is calculated from Dsi (Stator tab) and Dr (Rotor tab) and shown read-only on both (D129)
              "stator.g_mm": "rotor"}

#: rotor outer diameter (D129, Paul): entered on the Rotor tab, a window-only input. The design file and the engine
#: keep the stator bore Dsi and the air gap g; the window holds Dr and sets g = (Dsi - Dr) / 2, so changing the bore
#: keeps the rotor and changes the gap. Not a model field: scripts still set g.
DR_PATH = "rotor.Dr_mm"
GAP_PATH = "stator.g_mm"
#: inputs shown read-only, calculated from other inputs (D129)
COMPUTED_FIELDS = (GAP_PATH,)

#: display order of the geometry tabs (Paul, 2026-11-21): the inputs that decide whether the cross-section can be
#: drawn come first, roughly in the order the geometry checks look at them - the size and pole count, then the
#: magnet layer from the rotor surface inwards (depth, V angle, slot width, thickness), then bridges, posts and the
#: shaft; inputs that do not change the outline (fill fractions, magnetization, stack length, liner) last. Inputs a
#: topology does not have are skipped; inputs not listed keep their model order after the listed ones.
TAB_ORDER = {
    "rotor": ("rotor.topology", "winding.poles", "rotor.Dr_mm", "stator.g_mm",
              "rotor.dm_mm", "rotor.alpha_deg", "rotor.wm_mm", "rotor.lm_mm", "rotor.tb_mm", "rotor.tc_mm",
              "rotor.dm2_mm", "rotor.alpha2_deg", "rotor.wm2_mm", "rotor.lm2_mm", "rotor.tb2_mm", "rotor.tc2_mm",
              "rotor.pole_arc", "rotor.sleeve_mm", "rotor.Dsh_mm",
              "rotor.magnet_fill", "rotor.magnet_fill2", "rotor.magnetization"),
    "stator": ("stator.Dso_mm", "stator.Dsi_mm", "stator.g_mm", "stator.Q", "stator.slot_type",
               "stator.hy_mm", "stator.wt_mm", "stator.bs_mm", "stator.hto_mm", "stator.bso_mm",
               "stator.liner_mm", "stator.L_mm"),
    "winding": ("stator.slot_type",),
}


def _ordered(tab: str, specs: list) -> list:
    order = TAB_ORDER.get(tab, ())
    rank = {p: i for i, p in enumerate(order)}
    return [f for _, f in sorted(enumerate(specs), key=lambda t: (rank.get(t[1].path, len(order)), t[0]))]

#: labels for enumerated values (value -> text)
CHOICE_LABELS = {
    "rotor.topology": {"I": "Bar (I)", "V": "V", "VV": "Double V", "SPM": "Surface magnets (SPM)"},
    "rotor.magnetization": {"radial": "Radial", "parallel": "Parallel (along the pole axis)"},
    "winding.layers": {1: "1 (single layer)", 2: "2 (double layer)"},
    "winding.hairpin_layers": {1: "1 (2 bars per slot)", 2: "2 (4 bars per slot)", 3: "3 (6 bars per slot)",
                               4: "4 (8 bars per slot)", 5: "5 (10 bars per slot)", 6: "6 (12 bars per slot)"},
    "stator.slot_type": {"round_wire": "Round wire (trapezoidal slot)", "bar": "Bar / hairpin (parallel slot)"},
    "materials.conductor": {"copper": "Copper", "aluminium": "Aluminium"},
    "operating.control": {"envelope": "Envelope (MTPA + FW + MTPV)", "id0": "id = 0, field weakening above base speed",
                          "fixed": "Fixed current and angle"},
}

#: GUI labels that differ from the model metadata (D69: currents shown as rms; stored as peak)
LABEL_OVERRIDES = {
    "operating.Imax_A": ("Max phase current (rms)",
                         "Maximum AC phase current, rms. Stored in the design file as peak (x sqrt 2)."),
    "operating.fixed_I_A": ("Fixed current, rms (fixed mode)",
                            "AC phase current for the fixed (I, gamma) mode, rms. Stored as peak (x sqrt 2)."),
}

#: library-backed text fields (choices from the materials library at the time the form is built)
LIBRARY_FIELDS = {"materials.steel": "steel_names", "materials.magnet": "magnet_names"}

#: header fields (not on a tab)
HEADER_FIELDS = ("name", "description", "source")

#: inputs used only with bar slots, and inputs not used with them (D108): disabled in the window accordingly
BAR_ONLY = ("stator.bs_mm", "stator.liner_mm", "winding.hairpin_layers", "winding.bar_width_mm",
            "winding.bar_height_mm", "winding.bar_enamel_mm", "winding.hairpin_leg_ext_mm", "winding.hairpin_weld_mm")
ROUND_WIRE_ONLY = ("stator.wt_mm", "winding.layers", "winding.kfill", "overrides.wire_awg", "overrides.wire_strands")

#: geometry region (drawing patch "part.region") -> input field highlighted on click (spec §6.1)
REGION_FIELDS = {
    "stator.tooth_tip": "stator.hto_mm", "stator.tooth_body": "stator.wt_mm", "stator.yoke": "stator.hy_mm",
    "stator.slot": "stator.bso_mm", "stator.winding": "winding.kfill",
    "rotor.magnet": "rotor.lm_mm", "rotor.pocket": "rotor.wm_mm", "rotor.bridge": "rotor.tb_mm",
    "rotor.center_post": "rotor.tc_mm", "rotor.pole_cap": "rotor.dm_mm", "rotor.q_rib": "rotor.wm_mm",
    "rotor.rotor_yoke": "rotor.Dsh_mm", "rotor.shaft": "rotor.Dsh_mm",
}

#: bar slots (D108): regions whose input differs from the round-wire map
BAR_REGION_FIELDS = {"stator.tooth_body": "stator.bs_mm", "stator.winding": "winding.bar_width_mm"}
#: double-V rotor (WP34): regions of the inner layer and the channel between the layers
DOUBLE_V_REGION_FIELDS = {"rotor.channel": "rotor.dm2_mm", "rotor.bridge_inner": "rotor.tb2_mm",
                          "rotor.center_post_inner": "rotor.tc2_mm", "rotor.q_rib": "rotor.wm2_mm"}


#: surface magnets (WP36): the air between the magnets is set by the pole arc, the sleeve by its thickness
SPM_REGION_FIELDS = {"rotor.magnet": "rotor.lm_mm", "rotor.pocket": "rotor.pole_arc",
                     "rotor.sleeve": "rotor.sleeve_mm", "rotor.rotor_yoke": "rotor.Dsh_mm"}


def region_field(base: str, slot_type: str = "round_wire", topology: str = "V", inner: bool = False):
    """Input field for a clicked region ("stator.winding", ...), by slot type and rotor topology. ``inner``: the
    clicked magnet or pocket belongs to the inner layer of a double V."""
    if slot_type == "bar" and base in BAR_REGION_FIELDS:
        return BAR_REGION_FIELDS[base]
    if topology == "SPM":
        return SPM_REGION_FIELDS.get(base, REGION_FIELDS.get(base) if base.startswith("stator") else None)
    if topology == "VV":
        if inner and base in ("rotor.magnet", "rotor.pocket"):
            return "rotor.lm2_mm" if base == "rotor.magnet" else "rotor.wm2_mm"
        if base in DOUBLE_V_REGION_FIELDS:
            return DOUBLE_V_REGION_FIELDS[base]
    return REGION_FIELDS.get(base)

GROUP_CLASSES = {"stator": Stator, "winding": Winding, "materials": Materials, "operating": OperatingSpec,
                 "overrides": Overrides}


@dataclass(frozen=True)
class FieldSpec:
    path: str                         # dotted design path, e.g. "stator.Dso_mm"
    label: str
    symbol: str
    unit: str                         # canonical unit ("mm", "A peak", "-", ...)
    tooltip: str
    kind: Literal["float", "int", "choice", "float_list", "text"]
    required: bool
    default: Any = None
    optional: bool = False            # None is a valid value
    auto: bool = False                # None means "derived value" (override check box in the GUI)
    choices: tuple = ()               # (value, label) pairs for kind "choice"
    typical: Optional[tuple] = None
    bounds: dict = field(default_factory=dict)   # gt / ge / lt / le in canonical units
    section: Literal["inputs", "derived"] = "inputs"
    computed: bool = False            # shown read-only, calculated from other inputs (the air gap, D129)

    @property
    def group(self) -> str:
        return self.path.split(".", 1)[0]

    @property
    def name(self) -> str:
        return self.path.split(".", 1)[1] if "." in self.path else self.path

    def choice_label(self, value) -> str:
        for v, lbl in self.choices:
            if v == value:
                return lbl
        return "" if value is None else str(value)

    def range_text(self) -> str:
        """Typical range for the tooltip (canonical units)."""
        if not self.typical:
            return ""
        lo, hi = self.typical
        u = "" if self.unit == "-" else f" {self.unit}"
        return f"typical {lo:g} to {hi:g}{u}"


@dataclass(frozen=True)
class TabSpec:
    key: str
    title: str
    fields: tuple                     # FieldSpec, inputs first, then the derived-section overrides

    def inputs(self) -> list[FieldSpec]:
        return [f for f in self.fields if f.section == "inputs"]

    def overrides(self) -> list[FieldSpec]:
        return [f for f in self.fields if f.section == "derived"]

    def paths(self) -> list[str]:
        return [f.path for f in self.fields]


def _clean(text: str) -> str:
    """Drop development references such as "(WP08)" or "(WP17, D63)" from labels shown to the user (CP9)."""
    return re.sub(r"\s*\((?:WP|D)\d+(?:,\s*(?:WP|D)\d+)*\)", "", text or "").strip()


def _strip_optional(ann):
    if typing.get_origin(ann) is typing.Union:
        args = [a for a in typing.get_args(ann) if a is not type(None)]
        return args[0] if len(args) == 1 else ann, True
    return ann, False


def _bounds(fi) -> dict:
    out = {}
    for m in fi.metadata:
        for k in ("gt", "ge", "lt", "le"):
            v = getattr(m, k, None)
            if v is not None:
                out[k] = v
    return out


def field_spec(path: str, model_cls, name: str, section: str = "inputs") -> FieldSpec:
    """FieldSpec of one model field from its annotation and GUI metadata."""
    from fluxpathsim import materials

    fi = model_cls.model_fields[name]
    meta = field_info(model_cls).get(name, {})
    ann, optional = _strip_optional(fi.annotation)
    choices: tuple = ()
    if path in LIBRARY_FIELDS:
        kind = "choice"
        names = getattr(materials.library(), LIBRARY_FIELDS[path])()
        choices = tuple((n, n) for n in names)
    elif typing.get_origin(ann) is Literal:
        kind = "choice"
        labels = CHOICE_LABELS.get(path, {})
        choices = tuple((v, labels.get(v, str(v))) for v in typing.get_args(ann))
    elif typing.get_origin(ann) is list:
        kind = "float_list"
    elif ann is int:
        kind = "int"
    elif ann is float:
        kind = "float"
    else:
        kind = "text"
    label, tip = LABEL_OVERRIDES.get(path, (meta.get("label", name), meta.get("tooltip", meta.get("label", name))))
    label, tip = _clean(label), _clean(tip)
    return FieldSpec(
        path=path, label=label, symbol=meta.get("symbol", name), unit=meta.get("unit", "-"),
        tooltip=tip, kind=kind, required=fi.is_required(),
        default=None if fi.is_required() else fi.default, optional=optional, auto=path in AUTO_FIELDS,
        choices=choices, typical=meta.get("typical"), bounds=_bounds(fi), section=section)


def _topology_spec() -> FieldSpec:
    return FieldSpec(path="rotor.topology", label="Rotor topology", symbol="topology", unit="-",
                     tooltip="Single flat magnet per pole (bar, 'I'), a V of two magnets per pole, two V layers "
                             "per pole (double V), or magnets on the rotor surface (SPM).",
                     kind="choice", required=True, default="V",
                     choices=tuple(CHOICE_LABELS["rotor.topology"].items()))


def _rotor_diameter_spec(topology: str) -> FieldSpec:
    over = " (over the magnets, or the sleeve if any)" if topology == "SPM" else ""
    return FieldSpec(path=DR_PATH, label="Rotor outer diameter", symbol="Dr", unit="mm",
                     tooltip=f"Outer diameter of the rotor{over}. The air gap is calculated from it: "
                             "g = (Dsi - Dr) / 2. Changing the stator bore keeps Dr and changes the gap.",
                     kind="float", required=True, bounds={"gt": 0})


def _gap_spec(spec: FieldSpec) -> FieldSpec:
    return replace(spec, label="Air-gap length (calculated)", computed=True,
                   tooltip="Radial air gap g = (Dsi - Dr) / 2, from the stator bore (Stator tab) and the rotor outer "
                           "diameter (Rotor tab); change either of those to change it. For surface magnets it is the "
                           "clearance to the sleeve, or to the magnets without one.")


def header_specs() -> list[FieldSpec]:
    tips = {"name": "Design name (shown in the title bar and reports)", "description": "Short description",
            "source": "Where the data came from"}
    return [FieldSpec(path=n, label=n.capitalize(), symbol=n, unit="-", tooltip=tips[n], kind="text",
                      required=n == "name", default="" if n != "name" else None) for n in HEADER_FIELDS]


@functools.lru_cache(maxsize=8)
def build_tabs(topology: str = "V") -> dict[str, TabSpec]:
    """The five input tabs for a rotor topology ("I", "V", "VV" or "SPM"). Cached: call :func:`refresh` after adding a
    materials library file so the steel and magnet choices are rebuilt."""
    tabs: dict[str, list[FieldSpec]] = {k: [] for k in TAB_KEYS}
    moved: dict[str, list[FieldSpec]] = {k: [] for k in TAB_KEYS}
    for g in ("stator", "winding", "materials", "operating"):
        cls = GROUP_CLASSES[g]
        for n in field_info(cls):
            p = f"{g}.{n}"
            f = field_spec(p, cls, n)
            if p == GAP_PATH:
                f = _gap_spec(f)
            (moved[MOVED_INPUTS[p]] if p in MOVED_INPUTS else tabs[g]).append(f)
    rcls = ROTOR_CLASSES[topology]
    tabs["rotor"] = ([_topology_spec(), _rotor_diameter_spec(topology)] + moved["rotor"]
                     + [field_spec(f"rotor.{n}", rcls, n) for n in field_info(rcls)])
    for k in TAB_KEYS:
        if k != "rotor":
            tabs[k] = moved[k] + tabs[k]
    for p, k in ALSO_SHOWN.items():
        tabs[k] = [f for t in tabs.values() for f in t if f.path == p][:1] + tabs[k]
    tabs = {k: _ordered(k, v) for k, v in tabs.items()}
    for n in field_info(Overrides):
        p = f"overrides.{n}"
        tabs[OVERRIDE_TABS[p]].append(field_spec(p, Overrides, n, section="derived"))
    return {k: TabSpec(k, TAB_TITLES[k], tuple(v)) for k, v in tabs.items()}


@functools.lru_cache(maxsize=8)
def all_specs(topology: str = "V") -> dict[str, FieldSpec]:
    """Every field spec by path (tabs and header)."""
    out = {f.path: f for f in header_specs()}
    for t in build_tabs(topology).values():
        out.update({f.path: f for f in t.fields})
    return out


def tab_of(path: str) -> Optional[str]:
    """Tab holding a design path (None for header fields and unknown paths)."""
    if path in OVERRIDE_TABS:
        return OVERRIDE_TABS[path]
    if path in MOVED_INPUTS:
        return MOVED_INPUTS[path]
    g = path.split(".", 1)[0]
    return g if g in TAB_KEYS else None


def refresh() -> None:
    """Forget the cached forms (after the materials library changed)."""
    build_tabs.cache_clear()
    all_specs.cache_clear()
