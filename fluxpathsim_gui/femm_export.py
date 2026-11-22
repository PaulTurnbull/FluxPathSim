"""File > Export FEMM model... (WP29): the dialog's logic without Qt.

:class:`FemmExportForm` holds the choices (operating point, currents in A rms, rotor angle, mesh preset, file), checks
them, and builds an :class:`FemmExportJob` that a worker thread executes (the rated or typical point may need the
flux map: about 10 s when it is not cached). Current inputs are rms, as everywhere in the window (D69); the rotor angle
is the MEC's mechanical angle in degrees, blank for the default (pole 0's d-axis on the phase-A axis).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

from fluxpathsim.femm import export as X
from fluxpathsim.femm import mesh as MESH

POINT_CHOICES = [(k, X.POINT_LABELS[k]) for k in X.POINTS]
MESH_CHOICES = [("coarse", "Coarse (quick look)"), ("normal", "Normal"), ("fine", "Fine (validation mesh, slow)")]
CURRENT_MODES = ("dq", "polar")          # id, iq  or  I, gamma


@dataclass
class FemmExportOutcome:
    result: Optional[X.ExportResult] = None
    error: str = ""


@dataclass
class FemmExportJob:
    design: Any
    path: Path
    kwargs: dict

    def execute(self, progress: Optional[Callable[[int, int], Any]] = None) -> FemmExportOutcome:
        if progress:
            progress(0, 1)
        try:
            res = X.export_femm(self.design, self.path, **self.kwargs)
        except X.ExportError as e:
            return FemmExportOutcome(error=str(e))
        except OSError as e:
            return FemmExportOutcome(error=f"Could not write the file: {e}")
        except Exception as e:                       # pragma: no cover - shown to the user, not raised in the GUI
            return FemmExportOutcome(error=f"Export failed: {type(e).__name__}: {e}")
        if progress:
            progress(1, 1)
        return FemmExportOutcome(res)


@dataclass
class FemmExportForm:
    point: str = "noload"
    current_mode: str = "dq"
    id_text: str = "0"
    iq_text: str = "0"
    I_text: str = "0"
    gamma_text: str = "0"
    angle_text: str = ""                 # blank: default angle
    mesh: str = MESH.DEFAULT_PRESET
    path: str = ""
    errors: dict = field(default_factory=dict)

    # ---- availability -------------------------------------------------------------------------------------------
    @staticmethod
    def point_note(point: str, have_results: bool, maps_cached: bool) -> str:
        if point in ("rated", "typical"):
            if have_results:
                return "From the current results."
            if maps_cached:
                return "From the cached flux map."
            return "Needs the flux map: computed now (about 10 s)."
        if point == "demag":
            return "id = -Imax, iq = 0."
        if point == "noload":
            return "No current."
        return "Enter the currents in A rms."

    def currents_enabled(self) -> bool:
        return self.point == "current"

    # ---- checking ---------------------------------------------------------------------------------------------------
    @staticmethod
    def _num(text: str, name: str, errors: dict, lo=None, hi=None) -> Optional[float]:
        t = (text or "").strip()
        try:
            v = float(t)
        except ValueError:
            errors[name] = "Enter a number."
            return None
        if not math.isfinite(v):
            errors[name] = "Enter a finite number."
            return None
        if lo is not None and v < lo or hi is not None and v > hi:
            errors[name] = f"Must be between {lo:g} and {hi:g}."
            return None
        return v

    def validate(self, design=None) -> dict:
        """Field -> message for every problem ({} when the form can be exported). With ``design``, currents are
        checked against 1.2 x Imax (the flux-map edge)."""
        e: dict = {}
        if self.point not in X.POINTS:
            e["point"] = "Choose an operating point."
        if self.mesh not in dict(MESH_CHOICES):
            e["mesh"] = "Choose a mesh."
        if self.angle_text.strip():
            self._num(self.angle_text, "angle", e, -360.0, 360.0)
        if self.point == "current":
            if self.current_mode == "dq":
                i_d = self._num(self.id_text, "id", e)
                i_q = self._num(self.iq_text, "iq", e)
                I = math.hypot(i_d, i_q) if i_d is not None and i_q is not None else None
            else:
                I = self._num(self.I_text, "I", e, 0.0, None)
                self._num(self.gamma_text, "gamma", e, -180.0, 180.0)
            if design is not None and I is not None:
                lim = 1.2 * float(design.operating.Imax_A) / math.sqrt(2)
                if I > lim * (1 + 1e-9):
                    e["I" if self.current_mode == "polar" else "iq"] = f"Current above 1.2 x Imax ({lim:.4g} A rms)."
        p = self.path.strip()
        if not p:
            e["path"] = "Choose a file."
        elif not Path(p).expanduser().parent.exists():
            e["path"] = "The folder does not exist."
        self.errors = e
        return e

    def export_kwargs(self, run_settings=None, results=None, design=None) -> dict:
        kw = {"point": self.point, "mesh": self.mesh,
              "rotor_angle_deg": float(self.angle_text) if self.angle_text.strip() else None}
        if self.point == "current":
            if self.current_mode == "dq":
                kw.update(id_A_rms=float(self.id_text), iq_A_rms=float(self.iq_text))
            else:
                kw.update(I_A_rms=float(self.I_text), gamma_deg=float(self.gamma_text))
        if self.point in ("rated", "typical"):
            if results is not None:
                kw["results"] = results
            elif run_settings is not None:
                kw["map_settings"] = run_settings.map_settings(design)
        return kw

    def job(self, design, run_settings=None, results=None) -> Optional[FemmExportJob]:
        """The export job, or None when the form has errors (see ``errors``)."""
        if design is None:
            self.errors = {"point": "The design has input errors."}
            return None
        if self.validate(design):
            return None
        p = Path(self.path.strip()).expanduser()
        if p.suffix.lower() != ".fem":
            p = p.with_name(p.name + ".fem")
        return FemmExportJob(design, p, self.export_kwargs(run_settings, results, design))


def suggested_path(start_dir: str, file_stem: str, point: str) -> str:
    return str(Path(start_dir) / f"{file_stem}_{point}.fem")


def retarget_path(path: str, old_point: str, new_point: str) -> str:
    """The file name follows the operating point while it still ends in the suggested ``_<point>`` (Paul, CP-B: a
    typical-point export was named ``..._noload.fem``). A name the user typed is left alone."""
    if not path or old_point == new_point:
        return path
    p = Path(path)
    stem = p.name[:-4] if p.name.lower().endswith(".fem") else p.name
    if not stem.endswith(f"_{old_point}"):
        return path
    return str(p.with_name(stem[: -len(old_point)] + new_point + ".fem"))


def outcome_message(out: FemmExportOutcome) -> tuple[str, str]:
    """(level, text) for the status bar / message box."""
    if out.error:
        return "error", out.error
    r = out.result
    text = (f"Exported {r.fem_path.name} ({r.counts['nodes']} nodes, mesh {r.mesh}, rotor {r.theta_r_deg:.4g} deg); "
            f"notes in {r.note_path.name if r.note_path else '-'}.")
    return "info", text
