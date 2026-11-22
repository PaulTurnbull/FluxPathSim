"""1-D parameter sweep (WP24, spec §6.2: pick one input, a range, steps and the outputs to plot; ``api.sweep``).
Qt-free.

* :func:`sweep_parameters` — the numeric inputs that can be swept (display labels and units for the current length
  unit; currents in rms, D69).
* :func:`sweep_values` — the canonical values for a range entered in display units (integer inputs rounded, repeats
  dropped).
* :class:`SweepJob` — runs the design once per value through ``api.sweep`` on a worker thread, reporting progress
  per value; Cancel stops before the next value. Results that share flux maps (operating or loss inputs) reuse the
  cache, so those sweeps take about two seconds a point.
* :func:`plot_sweep` — one panel per chosen output against the swept input (shared x axis, never two y scales);
  values that could not be run are listed under the plot.
"""

from __future__ import annotations

import csv
import io
import math
import threading
import time
from dataclasses import dataclass, field, replace
from typing import Any, Callable, Optional

import numpy as np

from . import units as U
from .quantities import QUANTITIES, fmt, label_with_unit

MAX_STEPS = 41
#: inputs that are not swept (text, choices, lists and the fixed-mode inputs that need a control-mode change)
#: not offered: the rotor outer diameter is a window-only input (D129; the design stores Dsi and g, so a sweep of g holds the
#: bore and moves the rotor, a sweep of Dsi holds the gap)
EXCLUDED = {"operating.speed_points", "operating.fixed_gamma_deg", "operating.fixed_I_A", "rotor.Dr_mm"}


@dataclass(frozen=True)
class SweepParameter:
    path: str
    label: str
    symbol: str
    unit: str                         # display unit
    canonical_unit: str
    kind: str                         # "float" | "int"
    current: Optional[float]          # current value in display units (None: derived / empty)
    group: str = ""                   # input tab title ("Stator", "Rotor", ...): the dialog's first selector

    def title(self) -> str:
        return self.label if self.unit in ("-", "") else f"{self.label} ({self.unit})"


def sweep_parameters(document, length_unit: str = "mm") -> list[SweepParameter]:
    """Numeric inputs of the document's design, in tab order."""
    out = []
    for tab in document.tabs().values():
        for s in tab.fields:
            if s.kind not in ("float", "int") or s.path in EXCLUDED:
                continue
            v = document.value(s.path)
            if v is None and s.auto:
                try:
                    v = document.auto_value(s.path)
                except Exception:
                    v = None
            cur = U.to_display(float(v), s.unit, length_unit) if isinstance(v, (int, float)) else None
            out.append(SweepParameter(s.path, s.label, s.symbol, U.display_unit(s.unit, length_unit), s.unit, s.kind,
                                      cur, tab.title))
    return out


def sweep_groups(params) -> dict:
    """Parameters by input tab, in tab order (Paul, after WP24: one long list hid the rotor inputs)."""
    out: dict = {}
    for p in params:
        out.setdefault(p.group, []).append(p)
    return out


#: input shown first: magnet placement is what is usually tuned once the stator is fixed (Paul, after WP24)
DEFAULT_PARAMETERS = ("rotor.dm_mm", "rotor.alpha_deg", "rotor.magnet_fill")


def sweep_values(param: SweepParameter, start: float, stop: float, steps: int, length_unit: str = "mm") -> list:
    """Canonical values for ``steps`` evenly spaced display values from start to stop (inclusive)."""
    if not (math.isfinite(start) and math.isfinite(stop)):
        raise ValueError("Enter numbers for the start and end of the range.")
    steps = int(steps)
    if not 2 <= steps <= MAX_STEPS:
        raise ValueError(f"Steps must be 2 to {MAX_STEPS}.")
    if start == stop:
        raise ValueError("The start and end of the range must differ.")
    disp = np.linspace(start, stop, steps)
    if param.kind == "int":
        vals = []
        for x in disp:
            iv = int(round(x))
            if iv not in vals:
                vals.append(iv)
        if len(vals) < 2:
            raise ValueError("The range holds fewer than two whole numbers.")
        return vals
    return [float(U.from_display(float(x), param.canonical_unit, length_unit)) for x in disp]


@dataclass
class SweepOutcome:
    status: str                       # "done" | "cancelled"
    result: Any = None                # fluxpathsim.api.SweepResult (partial when cancelled)
    elapsed_s: float = 0.0


@dataclass
class SweepJob:
    design: Any
    param: SweepParameter
    values: list                      # canonical
    settings: Any                     # RunSettings
    length_unit: str = "mm"
    _cancel: threading.Event = field(default_factory=threading.Event)

    def cancel(self) -> None:
        self._cancel.set()

    def execute(self, progress: Optional[Callable[[int, int], Any]] = None) -> SweepOutcome:
        """Run every value (worker thread). Never raises: a failed value is recorded with its reason."""
        from fluxpathsim import api

        t0 = time.perf_counter()
        opts = replace(self.settings, efficiency_map=False).options(self.design)
        acc = api.SweepResult(self.param.path, [], [], [])
        n = len(self.values)
        for k, v in enumerate(self.values):
            if self._cancel.is_set():
                return SweepOutcome("cancelled", acc, time.perf_counter() - t0)
            if progress:
                progress(k, n)
            try:
                one = api.sweep(self.design, self.param.path, [v], opts)
                acc.values.append(v)
                acc.results.append(one.results[0])
                acc.errors.append(one.errors[0])
            except Exception as e:                    # engine failure on this value: record it, carry on
                acc.values.append(v)
                acc.results.append(None)
                acc.errors.append(f"{type(e).__name__}: {e}")
        if progress:
            progress(n, n)
        return SweepOutcome("done", acc, time.perf_counter() - t0)


def x_values(result, param: SweepParameter, length_unit: str = "mm") -> np.ndarray:
    return np.array([U.to_display(float(v), param.canonical_unit, length_unit) for v in result.values], float)


def plot_sweep(fig, result, param: SweepParameter, outputs, length_unit: str = "mm", design_name: str = ""):
    """Chosen outputs (QUANTITIES keys, one or two) against the swept input."""
    from .result_plots import CAT, INK2, _message, _style

    fig.clear()
    outputs = [o for o in outputs if o in QUANTITIES][:3]
    if result is None or not result.values:
        _message(fig, "Choose an input, a range and the outputs, then press Run sweep.")
        return []
    if not outputs:
        _message(fig, "Choose at least one output.")
        return []
    x = x_values(result, param, length_unit)
    axs = fig.subplots(len(outputs), 1, sharex=True, squeeze=False)[:, 0]
    for k, (ax, key) in enumerate(zip(axs, outputs)):
        q = QUANTITIES[key]
        y = np.array([q.value(r) for r in result.results], float)
        ax.plot(x, y, color=CAT[k % len(CAT)], lw=2, marker="o", ms=4)
        title = label_with_unit(key)
        if k == 0:
            title = f"{design_name + ': ' if design_name else ''}{title} against {param.label}"
        _style(ax, title, None, q.unit if q.unit != "-" else "")
    for ax in axs:
        if param.current is not None:
            ax.axvline(param.current, color=INK2, lw=0.8, ls=":")
    axs[-1].set_xlabel(param.title(), fontsize=8, color=INK2)
    if param.current is not None:
        axs[0].annotate("current design", (param.current, 1.0), xycoords=("data", "axes fraction"),
                        xytext=(3, -10), textcoords="offset points", fontsize=7, color=INK2)
    bad = [(xv, e) for xv, e in zip(x, result.errors) if e]
    if bad:
        txt = "; ".join(f"{fmt(xv)}: {e.split(':', 1)[-1].strip()[:60]}" for xv, e in bad[:3])
        axs[-1].text(0.0, -0.32, f"Not run ({len(bad)}): {txt}", transform=axs[-1].transAxes, fontsize=7,
                     color="#c62828", va="top")
    return list(axs)


def csv_text(result, param: SweepParameter, outputs=None, length_unit: str = "mm") -> str:
    keys = list(outputs) if outputs else list(QUANTITIES)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow([param.title()] + [label_with_unit(k) for k in keys] + ["error"])
    for xv, r, e in zip(x_values(result, param, length_unit), result.results, result.errors):
        w.writerow([f"{xv:.6g}"] + [f"{QUANTITIES[k].value(r):.6g}" for k in keys] + [e])
    return buf.getvalue()
