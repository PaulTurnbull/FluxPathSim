"""Main-window view-model (WP21): everything the window shows and does, without Qt.

The Qt layer (WP22-24) is a thin adapter: widgets call the methods here and redraw from the getters when an
event arrives. Events (``vm.on(name, callback)``; callbacks get keyword arguments):

=================  ==========================================================================================
``document``       a new document was created or opened (rebuild all tabs)
``fields``         field states changed: ``paths`` (list, or None for all)
``tabs``           the rotor tab's field list changed (topology switch)
``validation``     error / warning counts or messages changed
``derived``        derived values changed
``geometry``       the live cross-section should be redrawn
``run_state``      run state changed (Run / Cancel buttons, progress bar)
``progress``       flux-map progress: ``done``, ``total``
``results``        new results (or cleared)
``status``         status-bar text changed
``title``          window title changed (name, unsaved mark)
``units``          the length unit changed (all texts change)
``select``         focus a field: ``path`` (from a click on the geometry)
``message``        a message for the user: ``level`` ("info" / "warning" / "error"), ``text``
``file``           a file was opened or saved: ``path`` (recent-files list)
=================  ==========================================================================================
"""

from __future__ import annotations

import math
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable, Optional

from . import units as U
from .about import APP_TITLE as APP_NAME
from .document import TEMPLATES, DesignDocument, DocumentError, FieldState
from .forms import REGION_FIELDS, FieldSpec, TabSpec, header_specs, region_field, tab_of
from .run import (GRID_CHOICES, N_THETA_CHOICES, JobOutcome, RunController, RunJob, RunSettings, RunState,
                  flux_maps_cached)

GEOMETRY_VIEWS = ("pole", "sector", "full")
GEOMETRY_COLOURS = ("material", "regions", "B_noload", "B_rated")


@dataclass(frozen=True)
class StatusInfo:
    validity: str                       # "Valid" / "2 errors" ...
    n_errors: int
    n_warnings: int
    cache: str                          # flux-map cache state
    last_run: str                       # "" or "Last run 8.9 s"
    run: str                            # run phase / state text
    stale: bool

    def text(self) -> str:
        parts = [self.validity]
        if self.n_warnings:
            parts.append(f"{self.n_warnings} warning{'s' if self.n_warnings != 1 else ''}")
        parts += [p for p in (self.cache, self.run or self.last_run) if p]
        if self.stale:
            parts.append("results out of date")
        return "  |  ".join(parts)


@dataclass(frozen=True)
class GeometryRequest:
    """What the geometry canvas should draw (passed to ``fluxpathsim.geometry.draw.draw_cross_section``)."""
    design: object                      # MotorDesign (the last drawable one) or None
    view: str
    color_by: str                       # "material" | "regions"
    B: Optional[dict]                   # region key -> T, when colouring by flux density
    up_to_date: bool                    # False: showing the last drawable design while an entry is in error
    note: str = ""
    #: what stops part of the drawing (Paul, 2026-11-21): (part, message, ((path, symbol, tab), ...)) per error, the
    #: first path being the field the error is on; part "" = an entry error (the last valid geometry is shown)
    blockers: tuple = ()


class MainViewModel:
    def __init__(self, document: Optional[DesignDocument] = None, run_fn=None):
        self._listeners: dict[str, list[Callable]] = {}
        self.length_unit = "mm"
        self.run_settings = RunSettings()
        self.run = RunController(run_fn) if run_fn is not None else RunController()
        self.geometry_view = "pole"
        self.geometry_colour = "material"
        self._last_drawable = None
        self._set_document(document or DesignDocument.from_template("traction"), emit=False)

    # ---- events --------------------------------------------------------------------------------------------
    def on(self, event: str, callback: Callable) -> Callable:
        self._listeners.setdefault(event, []).append(callback)
        return callback

    def off(self, event: str, callback: Callable) -> None:
        if callback in self._listeners.get(event, []):
            self._listeners[event].remove(callback)

    def _emit(self, event: str, **kw) -> None:
        for cb in list(self._listeners.get(event, [])):
            cb(**kw)

    def _after_edit(self, paths: Optional[list] = None, tabs: bool = False) -> None:
        if self.doc.preview is not None:
            self._last_drawable = self.doc.preview
        if tabs:
            self._emit("tabs")
        # an edit can change any dependent text (auto values, enabled state, issues on other fields)
        self._emit("fields", paths=None)
        for e in ("validation", "derived", "geometry", "status", "title", "run_state"):
            self._emit(e)

    # ---- document ------------------------------------------------------------------------------------------
    def _set_document(self, doc: DesignDocument, emit: bool = True) -> None:
        self.doc = doc
        self._last_drawable = doc.preview
        self.run.clear_results()
        if emit:
            for e in ("document", "tabs", "validation", "derived", "geometry", "results", "run_state", "status",
                      "title"):
                self._emit(e)
            self._emit("fields", paths=None)

    @staticmethod
    def templates() -> list[tuple[str, str]]:
        """(key, menu label) for "New from template"."""
        return [(k, v[0]) for k, v in TEMPLATES.items()]

    def new_blank(self) -> None:
        self._set_document(DesignDocument.new_blank())

    def new_from_template(self, key: str) -> None:
        self._set_document(DesignDocument.from_template(key))

    def open(self, path) -> bool:
        try:
            doc = DesignDocument.open(path)
        except DocumentError as e:
            self._emit("message", level="error", text=str(e))
            return False
        self._set_document(doc)
        self._emit("file", path=doc.path)
        return True

    def save(self, path=None) -> Optional[Path]:
        """Save (to ``path``, or the current file). Returns the path, or None after reporting the reason."""
        try:
            written = self.doc.save(path)
        except DocumentError as e:
            self._emit("message", level="error", text=str(e))
            return None
        except OSError as e:
            self._emit("message", level="error", text=f"Could not save: {e}")
            return None
        self._emit("title")
        self._emit("status")
        self._emit("file", path=written)
        return written

    def suggested_file_name(self) -> str:
        """Name offered by Save As: the current file's name, or the design name made safe for a file system."""
        from .document import safe_file_name
        if self.doc.path is not None and not self.doc.renamed:
            return self.doc.file_name
        return safe_file_name(self.doc.name)

    @property
    def needs_save_as(self) -> bool:
        """Save asks for a file name: no file yet, or the design was renamed (a new design; Save offers the new
        name instead of overwriting the file it came from)."""
        return self.doc.path is None or self.doc.renamed

    @property
    def unsaved_changes(self) -> bool:
        """Ask before discarding (New, Open, Close)."""
        return self.doc.dirty

    def title(self) -> str:
        return f"{self.doc.file_name}{' *' if self.doc.dirty else ''} - {APP_NAME}"

    # ---- forms ---------------------------------------------------------------------------------------------
    def tabs(self) -> dict[str, TabSpec]:
        return self.doc.tabs()

    def header_fields(self) -> list[FieldSpec]:
        return header_specs()

    def field(self, path: str) -> FieldState:
        return self.doc.field_state(path, self.length_unit)

    def fields(self, tab: str) -> list[FieldState]:
        return [self.field(f.path) for f in self.tabs()[tab].fields]

    def tooltip(self, path: str) -> str:
        """Definition, symbol, unit and typical range (spec §6.1)."""
        s = self.doc.specs()[path]
        unit = U.display_unit(s.unit, self.length_unit)
        lines = [f"{s.label} ({s.symbol}{', ' + unit if unit != '-' else ''})"]
        if s.tooltip and s.tooltip != s.label:
            lines.append(s.tooltip)
        if s.typical:
            lo, hi = (U.to_display(float(x), s.unit, self.length_unit) for x in s.typical)
            lines.append(f"Typical {U.fmt_number(lo, 4)} to {U.fmt_number(hi, 4)}{' ' + unit if unit != '-' else ''}.")
        if s.auto:
            lines.append("Tick Override to enter your own value; untick to use the derived value.")
        return "\n".join(lines)

    def set_text(self, path: str, text: str) -> FieldState:
        """A field's text was edited (on every keystroke or on editing finished)."""
        before = self.doc.name
        st = self.doc.set_text(path, text, self.length_unit)
        self._after_edit([path])
        if path == "name" and self.doc.name != before:
            self._emit("title")
        return st

    def set_value(self, path: str, value) -> None:
        """A choice was picked (combo box): canonical value."""
        topo = path == "rotor.topology" and value != self.doc.topology
        self.doc.set_value(path, value)
        self._after_edit([path], tabs=topo)

    def choose(self, path: str, label: str) -> None:
        """A choice was picked by its displayed label."""
        spec = self.doc.specs()[path]
        for v, lbl in spec.choices:
            if lbl == label or str(v) == label:
                self.set_value(path, v)
                return
        raise ValueError(f"'{label}' is not a choice for {path}.")

    def set_override(self, path: str, override: bool) -> None:
        """Override check box of an auto field: True = enter own value, False = use the derived value."""
        self.doc.set_auto(path, not override)
        self._after_edit([path])

    def set_topology(self, topology: str) -> None:
        self.set_value("rotor.topology", topology)

    # ---- units ---------------------------------------------------------------------------------------------
    def set_length_unit(self, unit: str) -> None:
        if unit not in U.LENGTH_SYSTEMS:
            raise ValueError(f"Length unit must be one of {U.LENGTH_SYSTEMS}.")
        if unit == self.length_unit:
            return
        self.length_unit = unit
        self._emit("units")
        self._emit("fields", paths=None)
        self._emit("derived")

    # ---- validation and derived values --------------------------------------------------------------------
    def tab_level(self, tab: str) -> str:
        return self.doc.tab_level(tab)

    def messages(self) -> list[tuple[str, str, str]]:
        return self.doc.messages()

    def derived_rows(self, tab: str) -> list[tuple[str, str, str, str]]:
        """(label, value text, unit, note) in display units."""
        out = []
        for r in self.doc.derived_rows(tab):
            out.append((r.label, U.fmt_derived(r.value, r.unit, self.length_unit),
                        "" if r.unit == "-" else U.display_unit(r.unit, self.length_unit), r.note))
        return out

    # ---- geometry ------------------------------------------------------------------------------------------
    def set_geometry_view(self, view: str) -> None:
        if view not in GEOMETRY_VIEWS:
            raise ValueError(f"View must be one of {GEOMETRY_VIEWS}.")
        self.geometry_view = view
        self._emit("geometry")

    def set_geometry_colour(self, colour: str) -> None:
        if colour not in GEOMETRY_COLOURS:
            raise ValueError(f"Colouring must be one of {GEOMETRY_COLOURS}.")
        self.geometry_colour = colour
        self._emit("geometry")

    def geometry_colours_available(self) -> list[str]:
        """Flux-density colourings need current results (spec §6.1: after a run)."""
        ok = self.run.results is not None and not self.stale
        return [c for c in GEOMETRY_COLOURS if ok or not c.startswith("B_")]

    def geometry(self) -> GeometryRequest:
        d = self.doc.preview
        up = d is not None and not self.doc.validation.entry_errors
        design = d if d is not None else self._last_drawable
        note = ""
        if design is None:
            note = "Nothing to draw yet: enter the required dimensions."
        elif not up:
            note = "Showing the last valid geometry; fix the highlighted entry."
        else:
            parts = [p for p in ("stator", "rotor", "winding") if any(i.part == p for i in self.doc.drawing_blockers())]
            if parts:
                names = {"stator": "stator", "rotor": "rotor", "winding": "bars"}
                note = (" and ".join(names[p] for p in parts).capitalize() + " not drawn: change one of the "
                        "highlighted inputs.")
        colour, B = self.geometry_colour, None
        if colour.startswith("B_"):
            if colour in self.geometry_colours_available():
                res = self.run.results
                B = res.field_B_noload if colour == "B_noload" else res.field_B_rated
                colour = "material"
            else:
                colour = "material"
                note = note or "Flux-density colouring needs an up-to-date run."
        return GeometryRequest(design, self.geometry_view, colour, B, up, note, self.drawing_blockers())

    def drawing_blockers(self) -> tuple:
        """(part, message, ((path, symbol, tab), ...)) for each error that stops part of the cross-section from being
        drawn; the geometry pane lists them with links to the inputs (first = the field the error is on)."""
        specs = self.doc.specs()
        out = []
        for i in self.doc.drawing_blockers():
            paths = self.doc.fix_fields(i)
            out.append((i.part, i.message, tuple((p, specs[p].symbol, tab_of(p) or "") for p in paths)))
        return tuple(out)

    def tab_hint(self, tab: str) -> bool:
        """An input on this tab can fix an error that stops the drawing."""
        return self.doc.tab_hint(tab)

    def _slot_type(self) -> str:
        return self.doc.value("stator.slot_type") or "round_wire"

    def _region_path(self, key: str) -> Optional[str]:
        """Input field behind a geometry patch key (slot type and rotor topology aware)."""
        base = key.split("[", 1)[0]
        inner = False
        topo = self.doc.topology
        if topo == "VV" and base in ("rotor.magnet", "rotor.pocket") and "][" in key:
            piece = int(key.rsplit("[", 1)[1].rstrip("]"))
            n_outer = 2 if base == "rotor.magnet" or (self.doc.value("rotor.tc_mm") or 0) > 0 else 1
            inner = piece >= n_outer
        return region_field(base, self._slot_type(), topo, inner)

    def select_region(self, key: str) -> Optional[str]:
        """A geometry patch was clicked (key such as "rotor.bridge[2][1]"): focus its input field."""
        path = self._region_path(key)
        if path is None or path not in self.doc.specs():
            return None
        self._emit("select", path=path, tab=tab_of(path))
        return path

    def region_info(self, key: Optional[str]) -> str:
        """Hover text for a geometry region: its name and the input that sets it, e.g.
        "rotor bridge (pole 1): Tangential bridge thickness tb = 1.5 mm"."""
        from .geometry_view import region_name
        if not key:
            return ""
        text = region_name(key)
        path = self._region_path(key)
        if path and path in self.doc.specs():
            s, st = self.doc.specs()[path], self.field(path)
            unit = "" if st.unit in ("-", "") else f" {st.unit}"
            text += f": {s.label} {s.symbol} = {st.text or '-'}{unit}" + (" (derived)" if st.auto else "")
        return text

    def issue_list(self) -> list[tuple[str, str, str, str]]:
        """(level, path, where, message) for the issues panel; double-click focuses ``path``."""
        return self.doc.issue_list()

    def focus_field(self, path: str) -> None:
        if path and path in self.doc.specs():
            self._emit("select", path=path, tab=tab_of(path))

    # ---- preferences ---------------------------------------------------------------------------------------
    def apply_preferences(self, prefs) -> None:
        """Take the length unit, run settings and geometry view from saved preferences."""
        self.run_settings = prefs.run
        if prefs.geometry_view in GEOMETRY_VIEWS:
            self.geometry_view = prefs.geometry_view
        if prefs.length_unit != self.length_unit:
            self.set_length_unit(prefs.length_unit)
        for e in ("run_state", "status", "geometry"):
            self._emit(e)

    def store_preferences(self, prefs) -> None:
        prefs.length_unit = self.length_unit
        prefs.run = self.run_settings
        prefs.geometry_view = self.geometry_view

    # ---- run -----------------------------------------------------------------------------------------------
    def set_run_setting(self, name: str, value) -> None:
        if name == "grid_points" and value not in GRID_CHOICES:
            raise ValueError(f"Grid must be one of {GRID_CHOICES}.")
        if name == "n_theta" and value not in N_THETA_CHOICES:
            raise ValueError("Rotor positions must be 1, 3, 5 or 7 (odd only).")
        self.run_settings = replace(self.run_settings, **{name: value})
        self._emit("status")
        self._emit("run_state")

    @staticmethod
    def run_setting_choices() -> dict:
        return {"grid_points": GRID_CHOICES, "n_theta": N_THETA_CHOICES}

    @property
    def can_run(self) -> bool:
        return self.run.can_start(self.doc)

    @property
    def can_cancel(self) -> bool:
        return self.run.state is RunState.RUNNING

    @property
    def stale(self) -> bool:
        return self.run.stale(self.doc, self.run_settings)

    def start_run(self) -> Optional[RunJob]:
        """Start a run. Returns the job for the worker thread (None, with a message, if it cannot start)."""
        if not self.can_run:
            reason = ("A run is in progress." if self.run.busy else self.doc.run_blocker
                      or "Fix the errors before running.")
            self._emit("message", level="warning", text=reason)
            return None
        job = self.run.start(self.doc, self.run_settings)
        self._emit("run_state")
        self._emit("status")
        return job

    def cancel_run(self) -> None:
        if self.run.cancel():
            self._emit("run_state")
            self._emit("status")

    def job_progress(self, job_id: int, done: int, total: int) -> None:
        """Call on the GUI thread with progress posted by the worker. Events are thinned to about one per
        percent (a default map is 2205 solves)."""
        last = self.run.progress[0]
        if self.run.report_progress(job_id, done, total):
            if done >= total or done <= 1 or done * 100 // total != last * 100 // total:
                self._emit("progress", done=done, total=total)
                self._emit("status")

    def job_finished(self, job_id: int, outcome: JobOutcome) -> None:
        """Call on the GUI thread when the worker returns."""
        if not self.run.finish(job_id, outcome):
            return
        if outcome.status == "done":
            self._emit("results")
            self._emit("geometry")
        elif self.run.state is RunState.FAILED:
            self._emit("message", level="error", text=f"Run failed: {self.run.error}")
        elif self.run.state is RunState.CANCELLED:
            self._emit("message", level="info", text="Run cancelled.")
        self._emit("run_state")
        self._emit("status")

    def run_blocking(self, progress: Optional[Callable] = None) -> JobOutcome | None:
        """Start and execute a run on the calling thread (scripts and tests)."""
        job = self.start_run()
        if job is None:
            return None

        def cb(done, total):
            self.job_progress(job.job_id, done, total)
            if progress:
                progress(done, total)
        outcome = job.execute(cb)
        self.job_finished(job.job_id, outcome)
        return outcome

    def export_report(self, path) -> list:
        """Write the results to ``path`` by its suffix: .pdf (one-page report), .json, or .csv (one CSV per table,
        named from the stem). Returns the files written ([] with a message if there is nothing to export)."""
        from pathlib import Path as _P

        from fluxpathsim import report
        res = self.run.results
        if res is None:
            self._emit("message", level="warning", text="Nothing to export: run the design first.")
            return []
        p = _P(path)
        suffix = p.suffix.lower()
        try:
            if suffix == ".json":
                out = [report.to_json(res, p)]
            elif suffix == ".csv":
                out = list(report.to_csv(res, p.with_suffix("")))
            else:
                out = [report.to_pdf(res, p if suffix == ".pdf" else p.with_name(p.name + ".pdf"))]
        except OSError as e:
            self._emit("message", level="error", text=f"Could not write the report: {e}")
            return []
        note = " (results are out of date)" if self.stale else ""
        self._emit("message", level="info", text=f"Exported {', '.join(str(_P(x).name) for x in out)}{note}.")
        return out

    # ---- status bar ----------------------------------------------------------------------------------------
    def status(self) -> StatusInfo:
        v = self.doc.validation
        ne, nw = v.n_errors, v.n_warnings
        validity = "Valid" if ne == 0 else f"{ne} error{'s' if ne != 1 else ''}"
        cache = ""
        if self.doc.design is not None and ne == 0:
            cache = ("Flux maps cached" if flux_maps_cached(self.doc.design, self.run_settings)
                     else "Flux maps to compute")
        last = f"Last run {self.run.last_run_s:.1f} s" if self.run.last_run_s is not None else ""
        st = self.run.state
        run = {RunState.RUNNING: self.run.phase_text(), RunState.CANCELLING: "Cancelling...",
               RunState.FAILED: "Run failed", RunState.CANCELLED: "Run cancelled"}.get(st, "")
        return StatusInfo(validity, ne, nw, cache, last, run, self.stale)

    # ---- results (Summary tab, WP23 builds the plots on the same object) ----------------------------------
    @property
    def results(self):
        return self.run.results

    def summary_rows(self) -> list[tuple[str, str, str]]:
        """(label, value, unit) for the Summary table (spec §4)."""
        res = self.run.results
        if res is None:
            return []
        r, pm = res.rated, res.machine

        def f(x, sig=4):
            return U.fmt_derived(x, sig=sig)
        law = "id = 0" if getattr(res, "mode", "") == "id0" else "MTPA"     # control law (D127)
        rows = [(f"Rated point ({law} at Imax, base speed)", "", ""),
                ("Speed", f(r.rpm), "rpm"), ("Shaft torque", f(r.T_shaft), "N m"), ("EM torque", f(r.T_em), "N m"),
                ("Shaft power at base speed", f(r.P_shaft / 1e3), "kW"), ("Current rms / peak", f"{f(r.I_rms)} / {f(r.I)}", "A"),
                ("Current angle from q-axis", f(r.gamma_deg, 3), "deg"), ("id / iq", f"{f(r.i_d)} / {f(r.i_q)}", "A peak"),
                ("Voltage line-line (rms)", f(r.V_LL_rms), "V"), ("Power factor", f(r.power_factor, 3), "-"),
                ("Efficiency", f(100 * r.efficiency, 3), "%")]
        names = {"iron": "iron (stator + rotor)", "total": "total"}
        rows += [(f"Loss: {names.get(k, k.replace('_', ' '))}", f(v), "W") for k, v in r.losses.items()]
        t = getattr(res, "typical", None)
        if t is not None:                               # Paul, after WP24 (D78)
            rows += [(f"Typical point ({law} torque at 1/3 Imax, 1/3 max speed, minimum current)", "", ""),
                     ("Speed", f(t.rpm), "rpm"), ("Shaft torque", f(t.T_shaft), "N m"),
                     ("Shaft power", f(t.P_shaft / 1e3), "kW"),
                     ("Current rms / peak", f"{f(t.I_rms)} / {f(t.I)}", "A"),
                     ("Current angle from q-axis", f(t.gamma_deg, 3), "deg"),
                     ("Operating region", t.region or "-", "-"),
                     ("Voltage line-line (rms)", f(t.V_LL_rms), "V"), ("Power factor", f(t.power_factor, 3), "-"),
                     ("Efficiency", f(100 * t.efficiency, 3), "%")]
            rows += [(f"Loss: {names.get(k, k.replace('_', ' '))}", f(v), "W") for k, v in t.losses.items()]
        env = res.envelope
        n_P = getattr(env, "max_power_rpm", float("nan")) if env is not None else float("nan")
        rows += [("Envelope", "", ""), ("Base speed", f(res.base_speed_rpm), "rpm"),
                 # D113: the speed is shown so the envelope maximum is not read against the rated point's power
                 ("Maximum power", f"{f(res.max_power_W / 1e3)} at {f(n_P)} rpm" if math.isfinite(n_P)
                  else f(res.max_power_W / 1e3), "kW")]
        if res.efficiency_map is not None:
            e, n, T = res.efficiency_map.peak()
            rows.append(("Peak efficiency", f"{f(100 * e, 3)} at {f(n)} rpm, {f(T)} N m", "%"))
        ms = getattr(res, "masses", None)
        if ms is not None:                              # Paul, CP-C (D103 / D104)
            rows += [("Mass (active parts; no housing or shaft)", "", "")]
            rows += [(k, f(v), "kg") for k, v in ms.rows()]
        rows += [("Machine parameters", "", ""), ("psi_m", f(pm.psi_m_Wb * 1e3), "mWb"),
                 ("psi_d0 at rated iq", f(pm.psi_d0_Wb * 1e3), "mWb"),
                 ("Ld / Lq apparent (rated)", f"{f(pm.Ld_app_H * 1e3)} / {f(pm.Lq_app_H * 1e3)}", "mH"),
                 ("Saliency Lq / Ld", f(pm.saliency, 3), "-"), ("Ld small current", f(pm.Ld_small_H * 1e3), "mH"),
                 ("Characteristic current psi_m / Ld", f(pm.characteristic_current_A / math.sqrt(2)), "A rms"),
                 ("Rs", f(pm.Rs_ohm * 1e3), "mOhm"), ("End-winding leakage", f(pm.L_end_H * 1e6), "uH"),
                 ("Back-EMF", "", ""),
                 (f"Line-line rms at {f(res.back_emf.rpm)} rpm (fundamental)", f(res.back_emf.E1_LL_rms_V), "V"),
                 ("Line-line peak (waveform)", f(res.back_emf.E_LL_peak_V), "V")]
        return rows

    def flag_rows(self) -> list[tuple[str, str, str]]:
        """(light, title, message) for the design-check list; light "amber" (warning), "blue" (info),
        "green" (no warnings)."""
        res = self.run.results
        if res is None:
            return []
        out = [("amber" if fl.level == "warning" else "blue", fl.code.replace("_", " "), fl.message)
               for fl in res.flags]
        out += [("amber", "input", f"{i.field}: {i.message}") for i in res.issues]
        if not any(light == "amber" for light, *_ in out):
            out.insert(0, ("green", "design checks", "No design warnings."))
        return sorted(out, key=lambda t: {"amber": 0, "green": 1, "blue": 2}[t[0]])
