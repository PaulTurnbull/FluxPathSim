"""The edited design: text entry, two-level validation, derived values, overrides, open / save (WP21).

:class:`DesignDocument` holds the design as a plain dict (the ``.ipm.json`` content) so it can represent a design
while the user is half-way through editing it (D8):

* **Entry errors** — text that does not parse, or a value Pydantic rejects (type, sign, range, missing). The field
  shows the message and keeps the user's text; the stored value stays at the last good one.
* **Design issues** — :func:`fluxpathsim.model.check` errors and warnings on a constructible design (cross-field
  consistency, geometry, winding), attached to the field they name or listed as general issues.

``design`` is the :class:`~fluxpathsim.model.MotorDesign` when there are no entry errors (``None`` otherwise);
``preview`` is the last constructible design from the stored values, used for the live geometry and the derived
values while a field is in error. A run needs ``can_run``: a design and no errors of either level.
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

from pydantic import ValidationError

from fluxpathsim._issues import Issue
from fluxpathsim.model import FILE_SUFFIX, FORMAT_VERSION, MotorDesign, check, derived, migrate

from . import units as U
from .forms import (AUTO_FIELDS, BAR_ONLY, DR_PATH, GAP_PATH, ROUND_WIRE_ONLY, TAB_KEYS, FieldSpec, all_specs,
                    build_tabs, tab_of)

TEMPLATE_DIR = Path(__file__).with_name("templates")
TEMPLATES = {  # key -> (menu label, file)
    "traction": ("Traction motor (Ref-V, 2004 Prius)", "ref_v_prius2004.ipm.json"),
    "industrial": ("Small industrial motor (Ref-I, 48 V oil pump)", "ref_i_oilpump.ipm.json"),
    "hairpin": ("Traction motor, hairpin (Ref-H)", "ref_h_hairpin.ipm.json"),        # WP33
    "double_v": ("Traction motor, hairpin, double V (Ref-W)", "ref_w_doublev.ipm.json"),   # WP35
    "spm_servo": ("Small SPM servo (Ref-S)", "ref_s_servo.ipm.json"),                      # WP36
}

#: starting values when the rotor topology is switched to V and no earlier V values exist
V_DEFAULTS = {"alpha_deg": 140.0, "tc_mm": 0.0}
#: rotor inputs that only some topologies have (WP34: double V; WP36: surface magnets, which also lack the
#: interior-magnet slot width, depth, bridge and fill). A switch keeps the inputs both topologies have (from the
#: model classes) and remembers the others for a switch back.
TOPOLOGY_ONLY = {"I": (), "V": ("alpha_deg", "tc_mm"),
                 "VV": ("alpha_deg", "tc_mm", "lm2_mm", "wm2_mm", "alpha2_deg", "dm2_mm", "tc2_mm", "tb2_mm",
                        "magnet_fill2"),
                 "SPM": ("pole_arc", "magnetization", "sleeve_mm")}


def _rotor_fields(topology: str) -> list:
    from fluxpathsim.model import ROTOR_CLASSES
    return [k for k in ROTOR_CLASSES[topology].model_fields if k != "topology"]


def _topology_defaults(topology: str, cur: dict) -> dict:
    """Starting values for a topology's own inputs when none were entered before. For a double V the existing
    (single-V or bar) magnet becomes the outer layer and the inner layer is a first guess below it: same thickness,
    30 % wider slots, a V angle 20 deg tighter, the same depth for its outer corner (check it in the drawing)."""
    if topology == "V":
        return dict(V_DEFAULTS)
    if topology != "VV":
        return {}
    out = {"alpha_deg": cur.get("alpha_deg", 140.0), "tc_mm": cur.get("tc_mm", 0.0), "tc2_mm": cur.get("tc_mm", 0.0),
           "alpha2_deg": max(90.0, cur.get("alpha_deg", 140.0) - 20.0), "tb2_mm": None, "magnet_fill2": None,
           "lm2_mm": cur.get("lm_mm"), "wm2_mm": None, "dm2_mm": cur.get("dm_mm")}
    if cur.get("wm_mm") is not None:
        out["wm2_mm"] = round(1.3 * cur["wm_mm"], 1)
    return out
#: blank design: library grades preselected (spec §3.1 example grade), everything required left empty
BLANK_MATERIALS = {"steel": "M19-29G", "magnet": "N42SH"}


_BAD_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def safe_file_name(name: str, fallback: str = "design") -> str:
    """A file name Windows, macOS and Linux all accept, from a design name: characters such as : / \\ ? * are
    dropped, runs of spaces collapsed, trailing dots and spaces removed ("Ref-V: 2004 Prius" -> "Ref-V 2004 Prius")."""
    s = _BAD_CHARS.sub(" ", name or "")
    s = re.sub(r"\s+", " ", s).strip().rstrip(". ")
    if not s or s.split(".")[0].upper() in _RESERVED:
        s = fallback if not s else f"{s}_"
    return s[:120].rstrip(". ")


class DocumentError(ValueError):
    """A file could not be opened or the design cannot be saved yet."""


@dataclass(frozen=True)
class FieldState:
    """What the GUI shows for one field."""
    path: str
    text: str                         # display text (user's text while in error; derived value when auto)
    enabled: bool
    auto: Optional[bool]              # None: not an auto field; True: showing the derived value
    error: str = ""                   # entry error or design-issue error ("" if none)
    warnings: tuple = ()              # design-issue warnings
    unit: str = ""                    # display unit
    #: drawing aid (Paul, 2026-11-21): "" | "primary" (this field's error stops part of the cross-section from being
    #: drawn) | "related" (changing this field can fix such an error on another field)
    blocking: str = ""
    hint: str = ""                    # primary: the other inputs that can fix it; related: the error it can fix

    @property
    def level(self) -> str:
        return "error" if self.error else ("warning" if self.warnings else "ok")


@dataclass(frozen=True)
class DerivedRow:
    label: str
    value: Any                        # float / int / str / None (canonical units)
    unit: str = "-"
    note: str = ""


@dataclass
class Validation:
    entry_errors: dict = field(default_factory=dict)     # path -> message (parse / Pydantic)
    issues: list = field(default_factory=list)           # model.check() Issues
    general: list = field(default_factory=list)          # Issues not tied to a form field

    def errors_for(self, path: str) -> list[str]:
        out = [self.entry_errors[path]] if path in self.entry_errors else []
        return out + [i.message for i in self.issues if i.field == path and i.level == "error"]

    def warnings_for(self, path: str) -> list[str]:
        return [i.message for i in self.issues if i.field == path and i.level == "warning"]

    @property
    def n_errors(self) -> int:
        return (len(self.entry_errors) + sum(i.level == "error" for i in self.issues)
                + sum(i.level == "error" for i in self.general))

    @property
    def n_warnings(self) -> int:
        return sum(i.level == "warning" for i in self.issues) + sum(i.level == "warning" for i in self.general)


def _blank_dict() -> dict:
    return {"format_version": FORMAT_VERSION, "name": "Untitled", "description": "", "source": "",
            "stator": {"bso_mm": 2.5, "hto_mm": 1.0, "wt_mm": None, "hy_mm": None, "slot_type": "round_wire",
                       "bs_mm": None, "liner_mm": 0.25},
            "rotor": {"topology": "V", "magnet_fill": 1.0, "tc_mm": 0.0, "Dsh_mm": None},
            "winding": {"layers": 2, "coil_pitch_slots": None, "a": 1, "kfill": 0.40, "hairpin_layers": 2,
                        "bar_width_mm": None,
                        "bar_height_mm": None, "bar_enamel_mm": 0.12, "hairpin_leg_ext_mm": None,
                        "hairpin_weld_mm": 10.0},
            "materials": {**BLANK_MATERIALS, "kst": 0.96, "Tm_C": 100.0, "conductor": "copper", "Tw_C": 120.0,
                          "iron_harmonic_factor": 1.5},
            "operating": {"mmax": 0.95, "speed_points": 50, "speeds_rpm": None, "control": "envelope",
                          "fixed_I_A": None, "fixed_gamma_deg": None},
            "overrides": {"end_turn_length_mm": None, "Rs_ohm": None, "end_leakage_coeff": None, "carter": None,
                          "mech_loss_W_per_krpm2": None, "wire_awg": None, "wire_strands": None}}


def _friendly(msg: str, typ: str = "") -> str:
    if typ == "missing":
        return "Required."
    msg = msg.replace("Input should be", "Must be").replace("a valid number, unable to parse string as a number",
                                                            "a number")
    msg = msg[0].upper() + msg[1:] if msg else msg
    return msg if msg.endswith(".") else msg + "."


def _loc_path(loc: tuple) -> str:
    parts = [str(p) for p in loc]
    if len(parts) >= 2 and parts[0] == "rotor" and parts[1] in ("I", "V"):     # discriminated-union tag
        parts = [parts[0]] + parts[2:]
    return ".".join(parts)


def _bound_text(bounds: dict, unit: str, length: str) -> str:
    def b(v):
        return U.fmt_number(U.to_display(float(v), unit, length), 6)
    parts = []
    if "gt" in bounds:
        parts.append(f"greater than {b(bounds['gt'])}")
    if "ge" in bounds:
        parts.append(f"at least {b(bounds['ge'])}")
    if "lt" in bounds:
        parts.append(f"less than {b(bounds['lt'])}")
    if "le" in bounds:
        parts.append(f"at most {b(bounds['le'])}")
    return "Must be " + " and ".join(parts) + "."


def _within(v: float, bounds: dict) -> bool:
    return not (("gt" in bounds and not v > bounds["gt"]) or ("ge" in bounds and not v >= bounds["ge"])
                or ("lt" in bounds and not v < bounds["lt"]) or ("le" in bounds and not v <= bounds["le"]))


def parse_text(spec: FieldSpec, text: str, length: str = "mm"):
    """Parse the text typed into a field to a canonical value. Raises ValueError with a one-line reason."""
    t = (text or "").strip()
    if spec.kind == "text":
        if spec.required and not t:
            raise ValueError("Required.")
        return t
    if not t:
        if spec.optional:
            return None
        raise ValueError("Required.")
    if spec.kind == "choice":
        for v, lbl in spec.choices:
            if t == str(v) or t == lbl:
                return v
        raise ValueError(f"Choose one of: {', '.join(lbl for _, lbl in spec.choices)}.")
    if spec.kind == "float_list":
        try:
            vals = [float(s) for s in re.split(r"[,;\s]+", t) if s]
        except ValueError:
            raise ValueError("Enter numbers separated by commas.") from None
        if any(not math.isfinite(v) or v < 0 for v in vals):
            raise ValueError("Speeds must be zero or positive numbers.")
        return [U.from_display(v, spec.unit, length) for v in vals]
    try:
        x = float(t)
    except ValueError:
        raise ValueError("Enter a number.") from None
    if not math.isfinite(x):
        raise ValueError("Enter a finite number.")
    if spec.kind == "int":
        if x != int(x):
            raise ValueError("Enter a whole number.")
        v = int(x)
    else:
        v = U.from_display(x, spec.unit, length)
    if spec.bounds and not _within(v, spec.bounds):
        raise ValueError(_bound_text(spec.bounds, spec.unit, length))
    return v


def _round_sig(x: float, sig: int = 4) -> float:
    if x == 0 or not math.isfinite(x):
        return x
    return round(x, sig - 1 - int(math.floor(math.log10(abs(x)))))


class DesignDocument:
    """One design being edited (see module docstring)."""

    def __init__(self, data: dict, path: Optional[Path] = None, saved: bool = False):
        self._data = json.loads(json.dumps(data))           # deep copy, JSON types only
        try:                                                # fill in fields added since the file was written
            self._data = MotorDesign.model_validate(self._data).model_dump(mode="json")
        except ValidationError:
            pass
        self.path: Optional[Path] = Path(path) if path else None
        self._raw: dict[str, str] = {}                      # text of fields in entry error
        self._parse_errors: dict[str, str] = {}
        self._manual: set[str] = set()                      # auto fields switched to manual while still empty
        self._stash: dict[str, dict] = {}                   # topology-specific rotor values kept across switches
        self._Dr: Optional[float] = self._rotor_diameter_from_data()     # rotor outer diameter (D129), held
        self._saved = self._snapshot() if saved else ""
        self._revalidate()

    # ---- construction ------------------------------------------------------------------------------------
    @classmethod
    def new_blank(cls) -> "DesignDocument":
        return cls(_blank_dict(), saved=True)      # nothing to lose until edited

    @classmethod
    def from_template(cls, key: str) -> "DesignDocument":
        if key not in TEMPLATES:
            raise DocumentError(f"Unknown template '{key}'. Templates: {', '.join(TEMPLATES)}.")
        data = json.loads((TEMPLATE_DIR / TEMPLATES[key][1]).read_text(encoding="utf-8"))
        return cls(data, saved=True)           # no file yet (Save asks for a name); not dirty until edited

    @classmethod
    def open(cls, path) -> "DesignDocument":
        path = Path(path)
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            design = MotorDesign.model_validate(migrate(raw))
        except FileNotFoundError:
            raise DocumentError(f"File not found: {path}") from None
        except json.JSONDecodeError as e:
            raise DocumentError(f"{path.name} is not a valid design file (JSON error at line {e.lineno}).") from None
        except ValidationError as e:
            first = e.errors()[0]
            raise DocumentError(f"{path.name} has an invalid entry: {_loc_path(first['loc'])}: "
                                f"{_friendly(first['msg'], first['type'])}") from None
        except ValueError as e:                     # migration: newer format, missing upgrade step
            raise DocumentError(str(e)) from None
        return cls(design.model_dump(mode="json"), path=path, saved=True)

    def save(self, path=None) -> Path:
        """Write the design (entry errors must be fixed first; design issues are allowed, D8)."""
        if self.design is None:
            raise DocumentError("Fix the highlighted entries before saving.")
        target = Path(path) if path is not None else self.path
        if target is None:
            raise DocumentError("No file name: use Save As.")
        written = self.design.save(target)
        self.path = written
        self._saved = self._snapshot()
        return written

    # ---- state -------------------------------------------------------------------------------------------
    def _snapshot(self) -> str:
        return json.dumps(self._data, sort_keys=True)

    @property
    def dirty(self) -> bool:
        return bool(self._raw) or self._snapshot() != self._saved

    @property
    def name(self) -> str:
        return self._data.get("name") or "Untitled"

    @property
    def renamed(self) -> bool:
        """The design name differs from the one in its file (when opened or last saved): a new design, so Save
        must not overwrite the old file (Paul, WP25: the second save overwrote the first)."""
        if self.path is None or not self._saved:
            return False
        return (json.loads(self._saved).get("name") or "Untitled") != self.name

    @property
    def topology(self) -> str:
        return self._data["rotor"].get("topology", "V")

    @property
    def file_name(self) -> str:
        if self.path is None:
            return self.name
        n = self.path.name
        return n[: -len(FILE_SUFFIX)] if n.endswith(FILE_SUFFIX) else n

    def specs(self) -> dict[str, FieldSpec]:
        return all_specs(self.topology)

    def tabs(self):
        return build_tabs(self.topology)

    def data(self) -> dict:
        return json.loads(json.dumps(self._data))

    # ---- rotor outer diameter and air gap (D129) -----------------------------------------------------------
    def _rotor_diameter_from_data(self) -> Optional[float]:
        st = self._data.get("stator") or {}
        Dsi, g = st.get("Dsi_mm"), st.get("g_mm")
        if isinstance(Dsi, (int, float)) and isinstance(g, (int, float)):
            return round(Dsi - 2 * g, 9)
        return None

    def _gap_error(self) -> Optional[str]:
        Dsi, Dr = (self._data.get("stator") or {}).get("Dsi_mm"), self._Dr
        if isinstance(Dsi, (int, float)) and isinstance(Dr, (int, float)) and Dr >= Dsi:
            return (f"The rotor must be smaller than the stator bore Dsi ({Dsi:g} mm): the air gap g = (Dsi - Dr) / 2 "
                    "would not be positive.")
        return None

    def _sync_gap(self) -> None:
        """g = (Dsi - Dr) / 2 from the held rotor diameter; left at its last good value while Dr >= Dsi (the entry
        error on Dr then shows the last valid geometry, as for any entry error)."""
        Dsi = (self._data.get("stator") or {}).get("Dsi_mm")
        if not isinstance(Dsi, (int, float)) or not isinstance(self._Dr, (int, float)) or self._gap_error():
            return
        self._data.setdefault("stator", {})["g_mm"] = round((Dsi - self._Dr) / 2, 9)

    def value(self, path: str):
        if path == DR_PATH:
            return self._Dr
        obj: Any = self._data
        for p in path.split("."):
            if not isinstance(obj, dict) or p not in obj:
                return None
            obj = obj[p]
        return obj

    def _set(self, path: str, value) -> None:
        if path == DR_PATH:                      # window-only input: the gap follows in _revalidate
            self._Dr = value
            return
        if path == GAP_PATH:                     # a gap set directly (scripts, sweeps) keeps the bore: Dr follows
            Dsi = (self._data.get("stator") or {}).get("Dsi_mm")
            self._Dr = (round(Dsi - 2 * value, 9) if isinstance(Dsi, (int, float)) and isinstance(value, (int, float))
                        else self._Dr)
        parts = path.split(".")
        obj = self._data
        for p in parts[:-1]:
            obj = obj.setdefault(p, {})
        obj[parts[-1]] = value

    # ---- editing -----------------------------------------------------------------------------------------
    def set_text(self, path: str, text: str, length: str = "mm") -> FieldState:
        """Text typed into a field (display units). Returns the field's new state. Text equal to what the field
        already shows changes nothing, so committing an untouched field never rounds a stored value (inch display
        shows 5 significant figures)."""
        spec = self._spec(path)
        if path not in self._raw and text == self.text(path, length):
            return self.field_state(path, length)
        try:
            v = parse_text(spec, text, length)
        except ValueError as e:
            self._raw[path] = text
            self._parse_errors[path] = str(e)
        else:
            self._raw.pop(path, None)
            self._parse_errors.pop(path, None)
            if spec.auto and v is not None:
                self._manual.discard(path)
            self._set(path, v)
        self._revalidate()
        return self.field_state(path, length)

    def set_value(self, path: str, value) -> None:
        """Set a canonical value directly (choices, programmatic edits)."""
        if path == "rotor.topology":
            self.set_topology(value)
            return
        self._spec(path)
        self._raw.pop(path, None)
        self._parse_errors.pop(path, None)
        if path == "stator.slot_type":
            self._switch_slot_type(value)
        self._set(path, value)
        self._revalidate()

    def _switch_slot_type(self, slot_type: str) -> None:
        """Round wire <-> bar: bars set Nph from the hairpin layers (D108), so the round-wire Nph is remembered
        and put back when the design returns to round wire."""
        cur = (self._data.get("stator") or {}).get("slot_type", "round_wire")
        if cur == slot_type:
            return
        w = self._data.setdefault("winding", {})
        self._stash.setdefault("slot", {})[cur] = {"Nph": w.get("Nph")}
        prev = self._stash["slot"].get(slot_type, {})
        if slot_type == "round_wire" and prev.get("Nph") is not None:
            w["Nph"] = prev["Nph"]
            self._raw.pop("winding.Nph", None)
            self._parse_errors.pop("winding.Nph", None)

    def set_auto(self, path: str, auto: bool) -> None:
        """Switch an auto field between the derived value (True) and a user value (False). Switching to manual
        copies the derived value into the field as a starting point."""
        if path not in AUTO_FIELDS:
            raise KeyError(f"{path} has no derived default.")
        self._raw.pop(path, None)
        self._parse_errors.pop(path, None)
        if auto:
            self._manual.discard(path)
            self._set(path, None)
        else:
            v = self.auto_value(path)
            if v is None:
                self._manual.add(path)
                self._set(path, None)
            else:
                self._set(path, v if isinstance(v, int) else _round_sig(float(v), 4))
        self._revalidate()

    def set_topology(self, topology: str) -> None:
        """Switch between bar ("I"), V, double-V ("VV") and surface-magnet ("SPM") rotors; inputs both topologies
        have are kept, the others are remembered for a switch back (or start from first guesses / defaults)."""
        from fluxpathsim.model import ROTOR_CLASSES
        if topology not in ROTOR_CLASSES:
            raise ValueError("Topology must be 'I', 'V', 'VV' or 'SPM'.")
        cur = self._data["rotor"]
        old = cur.get("topology", "V")
        if old == topology:
            return
        self._stash.pop(old, None)
        self._stash[old] = dict(cur)                          # most recent last
        f_old, f_new = set(_rotor_fields(old)), _rotor_fields(topology)
        new = {"topology": topology}
        prev = self._stash.get(topology, {})
        seen: dict = {}                                       # values from any topology visited before (e.g. the
        for t, vals in self._stash.items():                   # V's slot width when going SPM -> double V)
            if t != topology:
                seen.update({k: v for k, v in vals.items() if v is not None})
        start = _topology_defaults(topology, {**seen, **cur})
        cls = ROTOR_CLASSES[topology]
        for k in f_new:
            if k in f_old and k in cur:                       # shared by both (e.g. V <-> double V outer layer)
                new[k] = cur[k]
            elif k in prev:
                new[k] = prev[k]
            elif k in seen:
                new[k] = seen[k]
            elif k in start:
                new[k] = start[k]
            else:
                fi = cls.model_fields[k]
                new[k] = None if fi.is_required() else fi.default
        for k in f_old.symmetric_difference(f_new):
            self._raw.pop(f"rotor.{k}", None)
            self._parse_errors.pop(f"rotor.{k}", None)
        self._data["rotor"] = new
        self._revalidate()

    def _spec(self, path: str) -> FieldSpec:
        specs = self.specs()
        if path not in specs:
            raise KeyError(f"Unknown input '{path}'.")
        return specs[path]

    # ---- validation --------------------------------------------------------------------------------------
    def _sync_bar_turns(self) -> None:
        """Bar windings (D108): one turn per hairpin, so Nph = Q x 2 x hairpin layers / (6 a); kept in step here
        (read-only in the window)."""
        st, w = self._data.get("stator") or {}, self._data.get("winding") or {}
        if st.get("slot_type") != "bar":
            return
        Q, L, a = st.get("Q"), w.get("hairpin_layers", 2), w.get("a")
        if all(isinstance(v, int) and v > 0 for v in (Q, L, a)) and (2 * Q * L) % (6 * a) == 0:
            w["Nph"] = 2 * Q * L // (6 * a)
            self._raw.pop("winding.Nph", None)
            self._parse_errors.pop("winding.Nph", None)

    def _revalidate(self) -> None:
        self._sync_bar_turns()
        self._sync_gap()
        val = Validation(entry_errors=dict(self._parse_errors))
        gap_error = self._gap_error()
        if gap_error and DR_PATH not in val.entry_errors:
            val.entry_errors[DR_PATH] = gap_error
        self.preview: Optional[MotorDesign] = None
        try:
            self.preview = MotorDesign.model_validate(self._data)
        except ValidationError as e:
            specs = self.specs()
            for er in e.errors():
                p = _loc_path(er["loc"])
                msg = _friendly(er["msg"], er["type"])
                if p == GAP_PATH and GAP_PATH not in self._parse_errors:     # the gap is calculated: ask for Dr
                    p = DR_PATH if self._Dr is None or gap_error else p
                if p in specs:
                    val.entry_errors.setdefault(p, msg)
                else:
                    val.general.append(Issue("error", p, msg))
        for p in self._manual:
            if self.value(p) is None:
                val.entry_errors.setdefault(p, "Enter a value, or tick Auto to use the derived value.")
        self.derived = None
        if self.preview is not None:
            try:
                issues = check(self.preview)
            except Exception as e:                          # never let a check crash the editor
                issues = [Issue("error", "", f"Design check failed: {e}")]
            specs = self.specs()
            for i in issues:
                (val.issues if i.field in specs else val.general).append(i)
            try:
                self.derived = derived(self.preview)
            except Exception:
                self.derived = None
        self.validation = val
        self.design: Optional[MotorDesign] = self.preview if not val.entry_errors else None

    @property
    def can_run(self) -> bool:
        return self.design is not None and self.validation.n_errors == 0 and self.run_blocker is None

    @property
    def run_blocker(self) -> Optional[str]:
        """Why a design without errors still cannot be run, or None (none at present; WP34 used it for the double V
        before its network existed)."""
        return None

    # ---- display -----------------------------------------------------------------------------------------
    def is_auto(self, path: str) -> Optional[bool]:
        if path not in AUTO_FIELDS:
            return None
        return self.value(path) is None and path not in self._manual and path not in self._raw

    def auto_value(self, path: str):
        """Derived value behind an auto field (canonical units), or None if it cannot be computed."""
        der, d = self.derived, self.preview
        if der is None or d is None:
            return None
        w = der.winding
        if path == "stator.wt_mm":
            return der.wt_mm
        if path == "stator.hy_mm":
            return der.hy_mm
        if path == "rotor.Dsh_mm":
            return der.Dsh_mm if d.rotor.Dsh_mm is None else 0.3 * der.Dr_mm
        if path == "rotor.tb2_mm":                                   # double V: same as the outer layer
            return getattr(d.rotor, "tb_mm", None)
        if path == "rotor.magnet_fill2":
            return getattr(d.rotor, "magnet_fill", None)
        if path == "winding.coil_pitch_slots":
            from fluxpathsim.model import default_coil_pitch
            from fluxpathsim.model import layout_layers
            return default_coil_pitch(d.stator.Q, d.winding.poles, layout_layers(d)[0])
        if path == "overrides.carter":
            if d.overrides.carter is None:
                return der.carter
            return derived(d.model_copy(update={"overrides": d.overrides.model_copy(update={"carter": None})})).carter
        if path in ("overrides.end_turn_length_mm", "overrides.Rs_ohm"):
            if w is None:
                return None
            if d.overrides.end_turn_length_mm is None and d.overrides.Rs_ohm is None:
                return w.l_end_mm if path.endswith("mm") else w.Rs_ohm
            free = d.model_copy(update={"overrides": d.overrides.model_copy(
                update={"end_turn_length_mm": None, "Rs_ohm": None})})
            w0 = derived(free).winding
            return None if w0 is None else (w0.l_end_mm if path.endswith("mm") else w0.Rs_ohm)
        if path in ("overrides.wire_awg", "overrides.wire_strands"):     # the wire chosen from kfill (D104)
            if w is None:
                return None
            if w.wire_source != "auto":
                free = d.model_copy(update={"overrides": d.overrides.model_copy(
                    update={"wire_awg": None, "wire_strands": None})})
                w = derived(free).winding
            if w is None or w.wire is None:
                return None
            return w.wire.gauge if path.endswith("awg") else w.wire.strands
        if path == "stator.bs_mm":
            return der.bs_mm
        if path in ("winding.bar_width_mm", "winding.bar_height_mm"):
            bars = getattr(w, "bars", None)
            if bars is None:
                return None
            if bars.width_source == "fills slot" and bars.height_source == "fills slot":
                return bars.width_mm if path.endswith("width_mm") else bars.height_mm
            free = d.model_copy(update={"winding": d.winding.model_copy(
                update={"bar_width_mm": None, "bar_height_mm": None})})
            b0 = getattr(derived(free).winding, "bars", None)
            return None if b0 is None else (b0.width_mm if path.endswith("width_mm") else b0.height_mm)
        if path == "winding.hairpin_leg_ext_mm":                       # WP32: default straight leg
            ends = getattr(w, "ends", None)
            if ends is None:
                return None
            if ends.l_ext_source == "default":
                return ends.l_ext_mm
            from fluxpathsim.winding import HAIRPIN_EXIT_MM
            b = w.bars
            return 2 * (b.width_mm + 2 * b.enamel_mm) + HAIRPIN_EXIT_MM
        if path == "overrides.end_leakage_coeff":                      # WP32: 0.3 round wire, 0.12 hairpins
            from fluxpathsim.winding import LAMBDA_END, LAMBDA_END_BAR
            return LAMBDA_END_BAR if d.stator.slot_type == "bar" else LAMBDA_END
        if path == "overrides.mech_loss_W_per_krpm2":
            from fluxpathsim.losses import mech_coefficient
            try:
                return mech_coefficient(d)
            except Exception:
                return None
        raise KeyError(path)

    def enabled(self, path: str) -> bool:
        bar = (self._data.get("stator") or {}).get("slot_type") == "bar"
        if path in BAR_ONLY:
            return bar
        if path in ROUND_WIRE_ONLY or path == "winding.Nph":     # Nph follows the layers for bars (D108)
            return not bar
        op = self._data.get("operating", {})
        if path in ("operating.fixed_I_A", "operating.fixed_gamma_deg"):
            return op.get("control") == "fixed"
        if path == "operating.speed_points":
            return not op.get("speeds_rpm")
        return True

    def text(self, path: str, length: str = "mm") -> str:
        spec = self._spec(path)
        if path in self._raw:
            return self._raw[path]
        v = self.value(path)
        if v is None and self.is_auto(path):
            v = self.auto_value(path)
            if v is not None and spec.kind == "float":
                v = _round_sig(float(v), 4)
        if v is None:
            return ""
        if spec.kind == "choice":
            return spec.choice_label(v)
        if spec.kind == "text":
            return str(v)
        sig = 7 if U.factor(spec.unit, length) == 1.0 else 5
        if spec.kind == "float_list":
            return ", ".join(U.fmt_number(U.to_display(float(x), spec.unit, length), sig) for x in v)
        if spec.kind == "int":
            return str(int(v))
        return U.fmt_number(U.to_display(float(v), spec.unit, length), sig)

    def field_state(self, path: str, length: str = "mm") -> FieldState:
        spec = self._spec(path)
        errs = self.validation.errors_for(path)
        auto = self.is_auto(path)
        error = errs[0] if errs else ""
        if error and auto:
            error += " (This value is derived: tick Override to enter your own.)"
        blocking, hint = "", ""
        own = [b for b in self.drawing_blockers() if b.field == path]
        if own:
            blocking = "primary"
            others = self.fix_fields(own[0])[1:]
            if others:
                hint = "Also adjustable: " + self.symbols_text(others)
        elif not error:
            for b in self.drawing_blockers():
                fix = self.fix_fields(b)
                if path in fix[1:]:
                    on = f"{self.symbols_text(fix[:1])}" if fix and fix[0] == b.field else "the design"
                    blocking, hint = "related", f"Can fix the drawing problem on {on}: {b.message}"
                    break
        return FieldState(path=path, text=self.text(path, length), enabled=self.enabled(path),
                          auto=auto, error=error, warnings=tuple(self.validation.warnings_for(path)),
                          unit=U.display_unit(spec.unit, length), blocking=blocking, hint=hint)

    # ---- drawing aid (Paul, 2026-11-21) ------------------------------------------------------------------
    def drawing_blockers(self) -> list[Issue]:
        """Errors that stop part of the cross-section from being drawn, in the order they should be fixed: entry errors
        (no design to draw: part ""), then stator, rotor and winding (bars) geometry errors. Each names its own field
        and, in ``related``, the other inputs that can fix it."""
        v = self.validation
        out = [Issue("error", p, m, related=("stator.Dsi_mm",) if p == DR_PATH else ())
               for p, m in v.entry_errors.items()]
        if self.preview is not None:
            rank = {"stator": 0, "rotor": 1, "winding": 2}
            out += sorted((i for i in v.issues + v.general if i.level == "error" and i.part),
                          key=lambda i: rank.get(i.part, 3))
        return out

    def fix_fields(self, issue: Issue) -> list[str]:
        """The issue's own field, then its related inputs, keeping only inputs on the form and enabled (a bar rotor
        has no V angle; round-wire slots have no slot width input)."""
        specs = self.specs()
        out = []
        for p in (issue.field,) + tuple(issue.related):
            if p == GAP_PATH or (p == "stator.Dsi_mm" and issue.part == "rotor"):
                p = DR_PATH                      # the gap is calculated; a rotor is fitted with its own diameter (D129)
            if p and p in specs and p not in out and self.enabled(p) and not specs[p].computed:
                out.append(p)
        return out

    def symbols_text(self, paths: list[str]) -> str:
        """"dm, alpha, lm (Rotor); Dsi (Stator)": symbols grouped by tab, in the order given."""
        specs, groups = self.specs(), {}
        for p in paths:
            groups.setdefault(tab_of(p) or "", []).append(specs[p].symbol)
        return "; ".join(f"{', '.join(v)}{f' ({k.capitalize()})' if k else ''}" for k, v in groups.items())

    def tab_hint(self, tab: str) -> bool:
        """True when an input on this tab can fix an error that stops the drawing (tab marker in the window)."""
        paths = set(self.tabs()[tab].paths())
        return any(p in paths for b in self.drawing_blockers() for p in self.fix_fields(b))

    def tab_level(self, tab: str) -> str:
        """"error" / "warning" / "ok" for a tab badge."""
        paths = set(self.tabs()[tab].paths())
        v = self.validation
        if any(v.errors_for(p) for p in paths):
            return "error"
        if any(v.warnings_for(p) for p in paths):
            return "warning"
        return "ok"

    def messages(self) -> list[tuple[str, str, str]]:
        """All validation messages as (level, where, message), errors first, for the issues list."""
        specs = self.specs()
        out = []
        for p, m in self.validation.entry_errors.items():
            out.append(("error", self._where(p, specs), m))
        for i in self.validation.issues + self.validation.general:
            out.append((i.level, self._where(i.field, specs), i.message))
        return sorted(out, key=lambda t: t[0] != "error")

    def issue_list(self) -> list[tuple[str, str, str, str]]:
        """Like :meth:`messages`, with the field path: (level, path, where, message); path "" for general issues."""
        specs = self.specs()
        out = [("error", p, self._where(p, specs), m) for p, m in self.validation.entry_errors.items()]
        for i in self.validation.issues + self.validation.general:
            msg = i.message
            if i.level == "error" and i.part:                 # drawing blockers name every input that can fix them
                others = self.fix_fields(i)
                others = others[1:] if others and others[0] == i.field else others
                if others:
                    msg += f" Also adjustable: {self.symbols_text(others)}."
            out.append((i.level, i.field if i.field in specs else "", self._where(i.field, specs), msg))
        # errors first; among them the ones that stop the drawing (stator, rotor, then bars) before the others
        rank = {"stator": 0, "rotor": 1, "winding": 2}
        part = {i.field: rank.get(i.part, 3) for i in self.validation.issues if i.level == "error" and i.part}
        return sorted(out, key=lambda t: (t[0] != "error", part.get(t[1], 3) if t[1] not in
                                          self.validation.entry_errors else -1))

    @staticmethod
    def _where(path: str, specs) -> str:
        if path in specs:
            t = tab_of(path)
            return f"{specs[path].label} ({t.capitalize()})" if t else specs[path].label
        return path or "Design"

    # ---- derived values (read-only rows per tab) ---------------------------------------------------------
    def derived_rows(self, tab: str) -> list[DerivedRow]:
        if tab not in TAB_KEYS:
            raise KeyError(tab)
        der, d = self.derived, self.preview
        if der is None or d is None:
            return []
        R = DerivedRow
        if tab == "stator":
            rows = [R("Rotor diameter Dr", der.Dr_mm, "mm"), R("Slot pitch at bore", der.slot_pitch_mm, "mm"),
                    R("Slots per pole per phase q", str(der.q), "-", der.winding_type),
                    R("Slot depth (tip + body)", der.slot_depth_total_mm, "mm"),
                    R("Slot width at wedge / bottom",
                      f"{U.fmt_derived(der.slot_width_top_mm)} / {U.fmt_derived(der.slot_width_bottom_mm)}", "mm"),
                    R("Winding area per slot", der.slot_area_mm2, "mm2"),
                    R("Copper area per slot (kfill)", der.copper_area_per_slot_mm2, "mm2")]
            if der.stator is not None:
                rows.append(R("Yoke at slot corners", der.stator.yoke_min_mm, "mm"))
                if d.stator.slot_type == "bar":                      # D108
                    rows.append(R("Tooth width, narrowest / at the slot bottom",
                                  f"{U.fmt_derived(der.stator.wt_min_mm)} / "
                                  f"{U.fmt_derived(2 * der.stator.tooth_side_local[3, 0])}", "mm", "tapered teeth"))
            if der.noload is not None:
                rows.append(R("No-load gap B estimate (avg)", der.noload.Bg_avg_T, "T", "S3 rule"))
            return rows
        if tab == "rotor":
            rows = []
            g = der.rotor
            if g is not None and g.spm is not None:                   # surface magnets (WP36)
                sm = g.spm
                rows += [R("Magnet arc", math.degrees(2 * sm.theta_m), "deg", "mechanical, per pole"),
                         R("Magnet radii, inner / outer", f"{U.fmt_derived(sm.Rbi)} / {U.fmt_derived(sm.Rm)}", "mm"),
                         R("Magnet area per pole", g.magnet_area_mm2, "mm2"),
                         R("Gap between magnets", sm.interpole_mm, "mm", "at their outer edge"),
                         R("Rotor back iron", sm.back_iron_mm, "mm", "magnets to shaft"),
                         R("Magnetic gap g + ts + hm / mu_r", der.g_eff_mm, "mm",
                           f"Carter coefficient {der.carter:.3f}")]
            elif g is not None:
                if g.inner_corners is not None:                       # double V: outer / inner
                    ri = g.inputs
                    w1, w2 = ri.fill * ri.wm, ri.inner.fill * ri.inner.wm
                    rows.append(R("Magnet width per piece, outer / inner", f"{U.fmt_derived(w1)} / "
                                  f"{U.fmt_derived(w2)}", "mm", f"{len(g.magnets)} per pole"))
                else:
                    rows.append(R("Magnet width per piece", g.magnet_face_mm / max(1, len(g.magnets)), "mm",
                                  f"{len(g.magnets)} per pole"))
                rows += [
                         R("Magnet area per pole", g.magnet_area_mm2, "mm2"),
                         R("Pocket air per pole", g.air_area_mm2, "mm2"),
                         R("Bridge span" + (", outer layer" if g.inner_corners is not None else ""),
                           math.degrees(g.phi_OB - g.phi_OT), "deg")]
                if g.inner_corners is not None:                       # double V (WP34)
                    rows += [R("Bridge span, inner layer", math.degrees(g.phi_OB2 - g.phi_OT2), "deg"),
                             R("Channel between layers (thinnest)", g.channel_min_mm, "mm"),
                             R("Channel at the surface", math.degrees(g.phi_OT2 - g.phi_OB), "deg",
                               "between the two bridge spans")]
                rows += [R("q-axis rib (thinnest)", g.rib_min_mm, "mm"),
                         R("Rotor iron under pocket (thinnest)", g.yoke_min_mm, "mm")]
            if der.Br_T is not None:
                rows += [R("Magnet Br at Tm", der.Br_T, "T"), R("Magnet Hc at Tm", der.Hc_kA_m, "kA/m"),
                         R("Magnet knee B at Tm", der.B_knee_T, "T")]
            return rows
        if tab == "winding":
            sec = der.sector
            rows = [R("Winding type", der.winding_type, "-", f"q = {der.q}"),
                    R("Modelled sector", f"{sec.slots} slots, {sec.poles} pole(s), "
                      f"{'anti-periodic' if sec.antiperiodic else 'periodic'}", "-")]
            w = der.winding
            if w is not None and w.bars is not None:                     # bar winding (D108)
                b = w.bars
                depth = w.inputs.winding_depth_mm
                rows += [R("Hairpins per phase (one turn each)", w.layout.coils_per_phase, "-"),
                         R("Series turns per phase Nph", w.inputs.Nph, "-", "Q x 2 x hairpin layers / (6 a)"),
                         R("Conductors per slot", w.conductors_per_slot, "-"),
                         R("Winding factor kw1", w.kw1, "-", f"kp {w.kp1:.4f}, kd {w.kd1:.4f}"),
                         R("Bar (copper)", f"{U.fmt_derived(b.width_mm)} x {U.fmt_derived(b.height_mm)}", "mm",
                           "fills the slot" if "fills slot" in (b.width_source, b.height_source) else "as entered"),
                         R("Radial build / depth below wedge", f"{U.fmt_derived(b.build_mm)} / "
                           f"{U.fmt_derived(depth)}", "mm", "liners + insulated bars"),
                         R("Copper / winding area", w.fill_achieved, "-")]
                en = w.ends
                if en is not None:                                       # hairpin end turns (WP32)
                    rows += [R("End turn per hairpin, crown / weld end", f"{U.fmt_derived(en.crown_mean_mm)} / "
                               f"{U.fmt_derived(en.weld_mean_mm)}", "mm",
                               f"legs twisted {min(en.alpha_deg):.0f}-{max(en.alpha_deg):.0f} deg"),
                             R("End-winding height, crown / weld end", f"{U.fmt_derived(en.height_crown_mm)} / "
                               f"{U.fmt_derived(en.height_weld_mm)}", "mm", "beyond the core")]
                fmax = d.winding.poles / 2 * d.operating.speed_max_rpm / 60
                rows += [R("Mean turn length", w.mlt_mm, "mm", w.l_end_source),
                         R("End-winding leakage", w.L_end_H * 1e6, "uH",
                           f"lambda_e {w.lambda_end:g} ({w.lambda_end_source})"),
                         R("AC factor in slot at max speed", float(w.ac_factor(fmax)), "-",
                           f"Dowell, {fmax:.0f} Hz; Rs x {float(w.Rs_at(fmax)) / w.Rs_ohm:.2f}"),
                         R("Current density at Imax", w.J_rms_A_mm2, "A/mm2 rms")]
                return rows
            w = der.winding
            if w is not None:
                rows += [R("Coils per phase x turns per coil", f"{w.layout.coils_per_phase} x {w.turns_per_coil}", "-"),
                         R("Conductors per slot", w.conductors_per_slot, "-"),
                         R("Winding factor kw1", w.kw1, "-", f"kp {w.kp1:.4f}, kd {w.kd1:.4f}"),
                         R("Wire", w.wire.label if w.wire else "none fits", "-",
                           "as entered" if w.wire_source == "override" else "from kfill"),
                         R("Achieved fill (of kfill)", w.fill_achieved, "-"),
                         R("Insulated wire / winding area", w.fill_gross, "-"),
                         R("Mean turn length", w.mlt_mm, "mm"),
                         R("End-winding leakage", w.L_end_H * 1e6, "uH",
                           f"lambda_e {w.lambda_end:g} ({w.lambda_end_source})"),
                         R("Current density at Imax", w.J_rms_A_mm2, "A/mm2 rms")]
            return rows
        if tab == "materials":
            rows = []
            if der.Br_T is not None:
                rows += [R("Magnet Br at Tm", der.Br_T, "T"), R("Magnet Hc at Tm", der.Hc_kA_m, "kA/m"),
                         R("Magnet knee B at Tm", der.B_knee_T, "T")]
            if der.winding is not None:
                rows.append(R("Phase resistance at Tw", der.winding.Rs_ohm * 1e3, "mOhm", der.winding.Rs_source))
            return rows
        op = d.operating
        Vmax = op.mmax * op.Vdc_V / math.sqrt(3)
        speeds = (f"{len(op.speeds_rpm)} listed" if op.speeds_rpm else
                  f"{op.speed_points} from 0 to {op.speed_max_rpm:g} rpm")
        return [R("Max phase voltage Vmax (peak)", Vmax, "V", "mmax x Vdc / sqrt 3"),
                R("Max line-line voltage (rms)", Vmax * math.sqrt(3) / math.sqrt(2), "V"),
                R("Max phase current (peak)", op.Imax_A, "A", "as stored in the design file"),
                R("Speed points", speeds, "-")]
