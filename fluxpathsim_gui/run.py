"""Run settings and the run state machine (WP21; spec §5.4, §6.1-6.2).

The GUI never calls the engine on its own thread. :meth:`RunController.start` returns a :class:`RunJob` holding a
copy of the design and the run options; the Qt layer (WP23) executes ``job.execute(progress)`` on a worker thread
and hands the :class:`JobOutcome` back to :meth:`RunController.finish` on the GUI thread. Cancel sets a flag that
the flux-map progress callback reads, so the engine stops at the next solve.

States::

    idle ──start──> running ──finish(done)──────> done
                      │  └──finish(failed)──────> failed
                      └─cancel─> cancelling ─finish─> cancelled
    done / failed / cancelled ──start──> running

``stale`` is True when results exist but the design or run settings changed since they were computed (the
results stay visible, marked out of date, until the next run). Outcomes of an older job are ignored.
"""

from __future__ import annotations

import enum
import hashlib
import json
import threading
import time
import traceback
from dataclasses import asdict, dataclass, field
from typing import Any, Callable, Optional

from fluxpathsim import api
from fluxpathsim.performance import EFF_MAP_GRIDS
from fluxpathsim.fluxmap import SPM_MAP_GRID, FluxMapCancelled, FluxMapSettings, default_cache, is_surface, map_key

GRID_CHOICES = (11, 15, 21, 31, 41)
N_THETA_CHOICES = (1, 3, 5, 7)          # odd only (D58: even counts alias the MEC slot-harmonic ripple)


@dataclass(frozen=True)
class RunSettings:
    """Run settings shown on the Operating tab (not stored in the design file)."""
    grid_points: int = 21               # n_id = n_iq (D58)
    n_theta: int = 5                    # rotor positions over the dq ripple period (D58)
    efficiency_map: bool = True         # efficiency and loss maps; on by default since the coarse map takes < 1 s (D135)
    eff_map_fine: bool = False          # fine map (50 x 50, a few seconds) in place of the coarse 20 x 20 (D135)
    back_emf_rpm: float = 1000.0
    spm_small_map: bool = True          # surface magnets: 5 x 7 grid in place of grid_points (WP36b, D127)

    def check(self) -> list[str]:
        out = []
        if self.grid_points not in GRID_CHOICES:
            out.append(f"Flux-map grid must be one of {', '.join(map(str, GRID_CHOICES))}.")
        if self.n_theta not in N_THETA_CHOICES:
            out.append("Rotor positions must be 1, 3, 5 or 7 (odd counts only).")
        if not self.back_emf_rpm > 0:
            out.append("Back-EMF speed must be positive.")
        return out

    def map_settings(self, design=None) -> FluxMapSettings:
        """Map settings for a run of ``design``: the grid chosen here, or for surface magnets the small 5 x 7 grid
        while ``spm_small_map`` is on (D127); the rotor positions as chosen in both cases."""
        if design is not None and self.spm_small_map and is_surface(design):
            return FluxMapSettings(n_id=SPM_MAP_GRID[0], n_iq=SPM_MAP_GRID[1], n_theta=self.n_theta)
        return FluxMapSettings(n_id=self.grid_points, n_iq=self.grid_points, n_theta=self.n_theta)

    def options(self, design=None) -> api.RunOptions:
        n_s, n_T = EFF_MAP_GRIDS["fine" if self.eff_map_fine else "coarse"]
        return api.RunOptions(map_settings=self.map_settings(design), efficiency_map=self.efficiency_map,
                              n_eff_speed=n_s, n_eff_torque=n_T,
                              back_emf_rpm=self.back_emf_rpm)


def flux_maps_cached(design, settings: RunSettings) -> bool:
    """True when this design's flux maps are already in the process-wide cache (a run then takes about 2 s)."""
    try:
        return map_key(design, settings.map_settings(design)) in default_cache()
    except Exception:
        return False


def run_fingerprint(design, settings: RunSettings) -> str:
    """Identity of a run's inputs, used to mark results stale after an edit."""
    text = json.dumps({"design": design.model_dump(mode="json"), "settings": asdict(settings)}, sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()


class RunState(str, enum.Enum):
    IDLE = "idle"
    RUNNING = "running"
    CANCELLING = "cancelling"
    DONE = "done"
    FAILED = "failed"
    CANCELLED = "cancelled"


@dataclass
class JobOutcome:
    status: str                         # "done" | "failed" | "cancelled"
    results: Any = None
    error: str = ""
    detail: str = ""                    # traceback for "failed"
    elapsed_s: float = 0.0


@dataclass
class RunJob:
    """One run, executed off the GUI thread. Holds its own copy of the design."""
    job_id: int
    design: Any
    settings: RunSettings
    fingerprint: str
    run_fn: Callable = api.run
    _cancel: threading.Event = field(default_factory=threading.Event)

    def cancel(self) -> None:
        self._cancel.set()

    @property
    def cancelled(self) -> bool:
        return self._cancel.is_set()

    def execute(self, progress: Optional[Callable[[int, int], Any]] = None) -> JobOutcome:
        """Run the engine. ``progress(done, total)`` is called from this (worker) thread for each flux-map
        solve; it must only post the numbers to the GUI thread. Never raises."""
        t0 = time.perf_counter()

        def cb(done, total):
            if progress is not None:
                progress(done, total)
            return not self._cancel.is_set()

        try:
            if self._cancel.is_set():
                raise FluxMapCancelled("cancelled before start")
            res = self.run_fn(self.design, self.settings.options(self.design), progress=cb)
        except FluxMapCancelled:
            return JobOutcome("cancelled", elapsed_s=time.perf_counter() - t0)
        except api.DesignError as e:
            return JobOutcome("failed", error=str(e), elapsed_s=time.perf_counter() - t0)
        except Exception as e:                       # engine failure: report, keep the GUI alive
            return JobOutcome("failed", error=f"{type(e).__name__}: {e}", detail=traceback.format_exc(),
                              elapsed_s=time.perf_counter() - t0)
        if self._cancel.is_set():                    # cancelled after the flux maps: discard
            return JobOutcome("cancelled", elapsed_s=time.perf_counter() - t0)
        return JobOutcome("done", results=res, elapsed_s=time.perf_counter() - t0)


class RunController:
    """Run state machine (see module docstring). Single-threaded: call every method on the GUI thread."""

    def __init__(self, run_fn: Callable = api.run):
        self.state = RunState.IDLE
        self.results = None
        self.results_fingerprint: Optional[str] = None
        self.error = ""
        self.error_detail = ""
        self.last_run_s: Optional[float] = None
        self.progress = (0, 0)
        self.job: Optional[RunJob] = None
        self._next_id = 1
        self._run_fn = run_fn

    @property
    def busy(self) -> bool:
        return self.state in (RunState.RUNNING, RunState.CANCELLING)

    def can_start(self, document) -> bool:
        return not self.busy and document.can_run

    def start(self, document, settings: RunSettings) -> RunJob:
        if self.busy:
            raise RuntimeError("A run is already in progress.")
        if not document.can_run:
            raise RuntimeError("The design has errors; fix them before running.")
        bad = settings.check()
        if bad:
            raise ValueError(" ".join(bad))
        design = document.design.model_copy(deep=True)
        self.job = RunJob(self._next_id, design, settings, run_fingerprint(design, settings), self._run_fn)
        self._next_id += 1
        self.state = RunState.RUNNING
        self.progress = (0, 0)
        self.error = self.error_detail = ""
        return self.job

    def cancel(self) -> bool:
        if self.state is not RunState.RUNNING or self.job is None:
            return False
        self.job.cancel()
        self.state = RunState.CANCELLING
        return True

    def report_progress(self, job_id: int, done: int, total: int) -> bool:
        """Progress posted from the worker. Returns False if it belongs to an old job (ignored)."""
        if self.job is None or job_id != self.job.job_id or not self.busy:
            return False
        self.progress = (done, total)
        return True

    def finish(self, job_id: int, outcome: JobOutcome) -> bool:
        """Outcome from the worker. Returns False (and changes nothing) for an outdated job."""
        if self.job is None or job_id != self.job.job_id or not self.busy:
            return False
        job = self.job
        if outcome.status == "done":
            self.state = RunState.DONE
            self.results = outcome.results
            self.results_fingerprint = job.fingerprint
            self.last_run_s = outcome.elapsed_s
        elif outcome.status == "cancelled" or self.state is RunState.CANCELLING:
            self.state = RunState.CANCELLED
        else:
            self.state = RunState.FAILED
            self.error, self.error_detail = outcome.error, outcome.detail
        self.job = None
        return True

    def stale(self, document, settings: RunSettings) -> bool:
        if self.results is None:
            return False
        if document.design is None:
            return True
        return run_fingerprint(document.design, settings) != self.results_fingerprint

    def clear_results(self) -> None:
        """Forget results (new or opened document)."""
        if self.busy and self.job is not None:
            self.job.cancel()
        self.state = RunState.IDLE
        self.results = self.results_fingerprint = None
        self.error = self.error_detail = ""
        self.job = None
        self.progress = (0, 0)

    def phase_text(self) -> str:
        done, total = self.progress
        if self.state is RunState.CANCELLING:
            return "Cancelling..."
        if self.state is not RunState.RUNNING:
            return ""
        if total and done < total:
            return f"Flux maps {done} / {total} solves"
        if total:
            return "Envelope, losses and design checks..."
        return "Starting..."

    def fraction(self) -> Optional[float]:
        """Progress 0-1 during the flux maps; None when indeterminate (after the maps, or cached)."""
        done, total = self.progress
        if self.state is RunState.RUNNING and total and done < total:
            return done / total
        return None
