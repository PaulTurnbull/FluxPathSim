"""Compare designs (WP24, spec §6.1: overlay up to four saved designs on the torque-speed plot and the summary
table). Qt-free.

:class:`CompareSet` holds up to :data:`MAX_DESIGNS` entries: the design being edited and saved ``.ipm.json`` files.
:meth:`CompareSet.job` returns a :class:`CompareJob` that runs every entry without results on a worker thread
(with the current run settings; cached flux maps make repeats quick); :meth:`CompareSet.apply` takes the outcome
back on the GUI thread. The table lists the headline quantities side by side, and a second table lists the inputs
that differ between the designs, so the cause of a difference is visible next to the effect.
"""

from __future__ import annotations

import math
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

import numpy as np

from . import units as U
from .quantities import QUANTITIES, fmt

MAX_DESIGNS = 4
#: quantities in the comparison table, in order
TABLE_KEYS = ("rated_T", "rated_P", "base_speed", "max_P", "P_nmax", "rated_I", "rated_V", "rated_pf", "rated_eff",
              "rated_loss", "typ_T", "typ_rpm", "typ_I", "typ_eff", "typ_loss", "typ_cu", "typ_fe", "peak_eff", "psi_m", "Ld_small", "Lq_rated", "saliency", "Ich", "Rs", "bemf",
              "B_tooth", "B_yoke", "B_magnet_min", "mass_total", "mass_stator", "mass_rotor", "mass_winding",
              "mass_magnets")


class CompareError(ValueError):
    pass


@dataclass
class CompareEntry:
    label: str
    design: Any                       # MotorDesign
    source: str                       # "current design" or the file path
    results: Any = None
    error: str = ""

    @property
    def done(self) -> bool:
        return self.results is not None or bool(self.error)


@dataclass
class CompareOutcome:
    results: dict                     # entry index -> Results
    errors: dict                      # entry index -> message
    cancelled: bool = False
    elapsed_s: float = 0.0


@dataclass
class CompareJob:
    """Runs the entries that need it, one after another (worker thread). Never raises."""
    designs: dict                     # entry index -> MotorDesign (copies)
    settings: Any                     # RunSettings
    run_fn: Callable = None
    _cancel: threading.Event = field(default_factory=threading.Event)

    def cancel(self) -> None:
        self._cancel.set()

    def execute(self, progress: Optional[Callable[[int, int], Any]] = None) -> CompareOutcome:
        from fluxpathsim import api
        from fluxpathsim.fluxmap import FluxMapCancelled

        run = self.run_fn or api.run
        t0 = time.perf_counter()
        res, errs = {}, {}
        n = len(self.designs)
        for k, (i, d) in enumerate(self.designs.items()):
            if self._cancel.is_set():
                return CompareOutcome(res, errs, True, time.perf_counter() - t0)
            if progress:
                progress(k, n)

            def cb(done, total):
                return not self._cancel.is_set()
            try:
                res[i] = run(d, self.settings.options(d), progress=cb)
            except FluxMapCancelled:
                return CompareOutcome(res, errs, True, time.perf_counter() - t0)
            except Exception as e:                       # one bad design must not stop the others
                errs[i] = f"{type(e).__name__}: {e}" if not isinstance(e, api.DesignError) else str(e)
        if progress:
            progress(n, n)
        return CompareOutcome(res, errs, False, time.perf_counter() - t0)


class CompareSet:
    def __init__(self):
        self.entries: list[CompareEntry] = []

    # ---- entries ------------------------------------------------------------------------------------------
    def _unique(self, label: str) -> str:
        names = {e.label for e in self.entries}
        if label not in names:
            return label
        k = 2
        while f"{label} ({k})" in names:
            k += 1
        return f"{label} ({k})"

    def add_design(self, design, source: str = "current design", results=None, label: Optional[str] = None) -> int:
        """Add a design (a copy is kept). ``results`` may be given when they are up to date for it."""
        if len(self.entries) >= MAX_DESIGNS:
            raise CompareError(f"At most {MAX_DESIGNS} designs can be compared.")
        if design is None:
            raise CompareError("The design has entry errors; fix them before comparing.")
        self.entries.append(CompareEntry(self._unique(label or design.name or "design"),
                                         design.model_copy(deep=True), source, results))
        return len(self.entries) - 1

    def add_file(self, path) -> int:
        from fluxpathsim import api
        p = Path(path)
        try:
            d = api.load(p)
        except Exception as e:
            raise CompareError(f"Cannot open {p.name}: {e}") from e
        return self.add_design(d, str(p), label=d.name or p.name)

    def remove(self, index: int) -> None:
        del self.entries[index]

    def clear(self) -> None:
        self.entries.clear()

    @property
    def full(self) -> bool:
        return len(self.entries) >= MAX_DESIGNS

    def needs_run(self) -> list[int]:
        return [i for i, e in enumerate(self.entries) if not e.done]

    def invalidate(self) -> None:
        """Forget all results (run settings changed)."""
        for e in self.entries:
            e.results, e.error = None, ""

    # ---- running ------------------------------------------------------------------------------------------
    def job(self, settings, run_fn: Callable = None) -> Optional[CompareJob]:
        idx = self.needs_run()
        if not idx:
            return None
        from dataclasses import replace
        # the efficiency map (about 20 s a design) is left out: the comparison is torque-speed and the summary
        return CompareJob({i: self.entries[i].design.model_copy(deep=True) for i in idx},
                          replace(settings, efficiency_map=False), run_fn)

    def apply(self, outcome: CompareOutcome) -> None:
        for i, r in outcome.results.items():
            if i < len(self.entries):
                self.entries[i].results, self.entries[i].error = r, ""
        for i, msg in outcome.errors.items():
            if i < len(self.entries):
                self.entries[i].results, self.entries[i].error = None, msg

    def run_blocking(self, settings, run_fn: Callable = None) -> Optional[CompareOutcome]:
        job = self.job(settings, run_fn)
        if job is None:
            return None
        out = job.execute()
        self.apply(out)
        return out

    # ---- tables -------------------------------------------------------------------------------------------
    def headers(self) -> list[str]:
        return [e.label for e in self.entries]

    def table_rows(self) -> list[tuple[str, str, list[str]]]:
        """(quantity, unit, value text per design); "-" where a design has no results."""
        rows = []
        for k in TABLE_KEYS:
            q = QUANTITIES[k]
            vals = [q.value(e.results) for e in self.entries]
            if all(not math.isfinite(v) for v in vals) and k == "peak_eff":
                continue                                   # no efficiency maps at all
            rows.append((q.label, "" if q.unit == "-" else q.unit, [fmt(v) for v in vals]))
        return rows

    def difference_rows(self, length_unit: str = "mm") -> list[tuple[str, str, list[str]]]:
        """Inputs that differ between the designs: (label, display unit, value text per design)."""
        from .forms import all_specs

        flat = [_flatten(e.design.model_dump(mode="json")) for e in self.entries]
        specs = {}
        for e in self.entries:
            specs.update(all_specs(e.design.rotor.topology))
        paths = []
        for f in flat:
            paths += [p for p in f if p not in paths]
        rows = []
        for p in paths:
            if p.startswith("format_version") or p in ("description", "source"):
                continue
            vals = [f.get(p, None) for f in flat]
            if all(_same(vals[0], v) for v in vals[1:]):
                continue
            s = specs.get(p)
            unit = U.display_unit(s.unit, length_unit) if s is not None else ""
            texts = []
            for v in vals:
                if v is None:
                    texts.append("-" if s is None or not s.auto else "derived")
                elif isinstance(v, (int, float)) and not isinstance(v, bool) and s is not None:
                    dv = U.to_display(v, s.unit, length_unit)
                    texts.append(U.fmt_number(dv, 5) if isinstance(dv, float) else str(dv))
                elif isinstance(v, list):
                    texts.append(", ".join(U.fmt_number(x, 5) for x in v))
                else:
                    texts.append(s.choice_label(v) if s is not None and s.choices else str(v))
            label = s.label if s is not None else p
            rows.append((label, "" if unit in ("-", "") else unit, texts))
        return rows

    def csv_text(self, length_unit: str = "mm") -> str:
        import csv
        import io
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(["quantity", "unit"] + self.headers())
        for label, unit, vals in self.table_rows():
            w.writerow([label, unit] + vals)
        diff = self.difference_rows(length_unit)
        if diff:
            w.writerow([])
            w.writerow(["input that differs", "unit"] + self.headers())
            for label, unit, vals in diff:
                w.writerow([label, unit] + vals)
        w.writerow([])
        w.writerow(["design", "speed_rpm", "shaft_torque_Nm", "shaft_power_kW", "region"])
        for e in self.entries:
            for p in _points(e.results):
                w.writerow([e.label, f"{p.rpm:.6g}", f"{p.T_shaft:.6g}", f"{p.P_shaft / 1e3:.6g}", p.region])
        return buf.getvalue()


def _flatten(d: dict, prefix: str = "") -> dict:
    out = {}
    for k, v in d.items():
        p = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            out.update(_flatten(v, p))
        else:
            out[p] = v
    return out


def _same(a, b) -> bool:
    if isinstance(a, float) and isinstance(b, float):
        return a == b or (math.isnan(a) and math.isnan(b)) or abs(a - b) <= 1e-9 * max(abs(a), abs(b))
    return a == b


def _points(res) -> list:
    if res is None:
        return []
    return [p for p in res.points if p is not None]


def plot_compare(fig, cset: CompareSet):
    """Torque and power against speed for every compared design with results (two panels, shared speed axis;
    one colour per design in the fixed categorical order)."""
    from .result_plots import CAT, INK2, _message, _style

    fig.clear()
    have = [(k, e) for k, e in enumerate(cset.entries) if _points(e.results)]
    if not have:
        _message(fig, "Add designs and press Run comparison." if cset.entries else
                 "Add up to four designs: the one being edited and saved .ipm.json files.")
        return []
    ax1, ax2 = fig.subplots(2, 1, sharex=True)
    nmax = 0.0
    for k, e in have:
        pts = _points(e.results)
        rpm = np.array([p.rpm for p in pts])
        col = CAT[k % len(CAT)]
        ax1.plot(rpm, [p.T_shaft for p in pts], color=col, lw=2, label=e.label)
        ax2.plot(rpm, [p.P_shaft / 1e3 for p in pts], color=col, lw=2, label=e.label)
        nb = e.results.base_speed_rpm
        if math.isfinite(nb):
            ax1.plot([nb], [e.results.rated.T_shaft], "o", color=col, ms=5, mec="white", mew=1.2)
        nmax = max(nmax, float(rpm.max()))
    ax1.set_ylim(bottom=0)
    ax2.set_ylim(bottom=0)
    ax2.set_xlim(0, nmax * 1.02 if nmax > 0 else 1)
    _style(ax1, "Maximum shaft torque and power (envelope); dots: base speed", None, "Torque (N m)")
    _style(ax2, None, "Speed (rpm)", "Shaft power (kW)")
    ax1.legend(fontsize=8, frameon=False, loc="lower left")
    failed = [e.label for e in cset.entries if e.error]
    if failed:
        ax2.text(0.99, 0.02, "Not run: " + ", ".join(failed), transform=ax2.transAxes, ha="right", va="bottom",
                 fontsize=8, color=INK2)
    return [ax1, ax2]
