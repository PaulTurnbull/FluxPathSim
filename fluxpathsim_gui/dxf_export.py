"""File > Export DXF... (WP29b): the dialog's logic without Qt.

:class:`DxfExportForm` holds the choices (parts, full machine or one segment, rotor angle, file), checks them and
builds a :class:`DxfExportJob`. The export takes well under a second, so the dialog runs the job directly.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from fluxpathsim.geometry import dxf as X

PART_CHOICES = [("stator", "Stator lamination"), ("rotor", "Rotor lamination (pockets, shaft bore)"),
                ("magnets", "Magnets"), ("winding", "Winding areas"), ("axes", "Axes (d-axis of pole 0, phase A)")]
VIEW_CHOICES = [("full", "Full machine"),
                ("segment", "One segment for a polar array (stator: one slot pitch, rotor: one pole)")]


@dataclass
class DxfExportOutcome:
    result: Optional[X.DxfExportResult] = None
    error: str = ""


@dataclass
class DxfExportJob:
    design: Any
    path: Path
    kwargs: dict

    def execute(self, progress: Optional[Callable[[int, int], Any]] = None) -> DxfExportOutcome:
        if progress:
            progress(0, 1)
        try:
            res = X.export_dxf(self.design, self.path, **self.kwargs)
        except X.DxfExportError as e:
            return DxfExportOutcome(error=str(e))
        except OSError as e:
            return DxfExportOutcome(error=f"Could not write the file: {e}")
        except Exception as e:                       # pragma: no cover - shown to the user, not raised in the GUI
            return DxfExportOutcome(error=f"Export failed: {type(e).__name__}: {e}")
        if progress:
            progress(1, 1)
        return DxfExportOutcome(res)


@dataclass
class DxfExportForm:
    parts: set = field(default_factory=lambda: set(X.DEFAULT_PARTS))
    view: str = "full"
    angle_text: str = "0"
    path: str = ""
    errors: dict = field(default_factory=dict)

    def validate(self) -> dict:
        """Field -> message for every problem ({} when the form can be exported)."""
        e: dict = {}
        if not self.parts:
            e["parts"] = "Choose at least one part."
        elif any(p not in X.PARTS for p in self.parts):
            e["parts"] = "Unknown part."
        if self.view not in dict(VIEW_CHOICES):
            e["view"] = "Choose full machine or one segment."
        t = (self.angle_text or "").strip()
        if t:
            try:
                v = float(t)
                if not math.isfinite(v) or not -360.0 <= v <= 360.0:
                    e["angle"] = "Must be between -360 and 360."
            except ValueError:
                e["angle"] = "Enter a number."
        p = self.path.strip()
        if not p:
            e["path"] = "Choose a file."
        elif not Path(p).expanduser().parent.exists():
            e["path"] = "The folder does not exist."
        self.errors = e
        return e

    def export_kwargs(self) -> dict:
        t = (self.angle_text or "").strip()
        return {"parts": tuple(p for p in X.PARTS if p in self.parts), "view": self.view,
                "rotor_angle_deg": float(t) if t else 0.0}

    def job(self, design) -> Optional[DxfExportJob]:
        """The export job, or None when the form has errors (see ``errors``)."""
        if design is None:
            self.errors = {"parts": "The design has input errors."}
            return None
        if self.validate():
            return None
        p = Path(self.path.strip()).expanduser()
        if p.suffix.lower() != ".dxf":
            p = p.with_name(p.name + ".dxf")
        return DxfExportJob(design, p, self.export_kwargs())


def suggested_path(start_dir: str, file_stem: str, view: str = "full") -> str:
    return str(Path(start_dir) / (f"{file_stem}.dxf" if view == "full" else f"{file_stem}_segment.dxf"))


def retarget_path(path: str, old_view: str, new_view: str) -> str:
    """The file name follows the view: ``_segment`` is added for the segment view and removed for the full machine."""
    if not path or old_view == new_view:
        return path
    p = Path(path)
    stem = p.name[:-4] if p.name.lower().endswith(".dxf") else p.name
    if new_view == "segment" and not stem.endswith("_segment"):
        return str(p.with_name(stem + "_segment.dxf"))
    if new_view == "full" and stem.endswith("_segment"):
        return str(p.with_name(stem[: -len("_segment")] + ".dxf"))
    return path


def outcome_message(out: DxfExportOutcome) -> tuple[str, str]:
    """(level, text) for the status bar / message box."""
    if out.error:
        return "error", out.error
    r = out.result
    layers = ", ".join(r.counts)
    text = (f"Exported {r.dxf_path.name} ({r.n_entities} entities on {layers}); notes in "
            f"{r.note_path.name if r.note_path else '-'}.")
    return "info", text
