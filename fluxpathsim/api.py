"""Project API: the single entry point for scripts and the GUI (WP20, D64). Frozen at CP8 together with the
results core and the machine-type extension mechanism (D31).

* :func:`validate` — input issues (errors and warnings) of a design, never raises.
* :func:`run` — flux maps (cached), operating points (envelope, or fixed (I, gamma) points), rated point, optional
  efficiency map, no-load back-EMF, field quantities and design flags, returned as :class:`fluxpathsim.results.Results`.
* :func:`sweep` — a 1-D sweep of one input (dotted path, e.g. ``"stator.L_mm"``), one run per value.
* :func:`load`, :func:`save` — ``.ipm.json`` files.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Optional

import numpy as np

__all__ = ["RunOptions", "DesignError", "SweepResult", "validate", "run", "sweep", "load", "save"]


class DesignError(ValueError):
    """The design has input errors (see ``.issues``); nothing was computed."""

    def __init__(self, issues):
        self.issues = list(issues)
        lines = "; ".join(f"{i.field}: {i.message}" for i in self.issues if i.level == "error")
        super().__init__(f"Design has input errors: {lines}")


@dataclass
class RunOptions:
    map_settings: Any = None              # fluxmap.FluxMapSettings (None: defaults, D58)
    loss_settings: Any = None             # losses.LossSettings (None: the design's loss inputs, D63)
    efficiency_map: bool = False          # spec §4: optional; the window turns it on by default (D135)
    n_eff_speed: int = 20                 # coarse map (D135): 20 speeds x 20 torque levels under the envelope
    n_eff_torque: int = 20
    back_emf_rpm: float = 1000.0          # speed for the reported no-load back-EMF
    noload_positions: int = 48            # rotor positions over one electrical period for the back-EMF waveform
    cache: Any = True                     # True: process-wide flux-map cache; a FluxMapCache; False: none
    rotor_kw: dict = field(default_factory=dict)   # rotor-model options (e.g. bridge_model), part of the cache key


def validate(design) -> list:
    """Input issues (``model.Issue``: level "error" or "warning", field, message); never raises."""
    from fluxpathsim.model import check
    return check(design)


def _speeds(design) -> np.ndarray:
    op = design.operating
    if op.speeds_rpm:
        return np.asarray(sorted(op.speeds_rpm), float)
    return np.linspace(0.0, op.speed_max_rpm, op.speed_points)


def _back_emf(nl, rpm: float):
    from fluxpathsim.results import BackEMF

    b = nl.back_emf(rpm)
    n = len(nl.positions)
    w_e = nl.p * rpm * 2 * math.pi / 60
    lam = nl.lambda_abc - nl.lambda_abc.mean(axis=0)
    k = np.fft.rfftfreq(n, 1.0 / n)
    e = np.fft.irfft(1j * k[:, None] * w_e * np.fft.rfft(lam, axis=0), n=n, axis=0)
    e_ll = e[:, 0] - e[:, 1]
    return BackEMF(rpm, b["E1_LL_rms_V"], b["E_LL_rms_V"], float(np.max(np.abs(e_ll))), dict(nl.harmonics), nl.psi_1)


def _magnet_B(sol) -> dict:
    out = {}
    for kb, br in enumerate(sol.network.branches):
        if br.key.startswith("rotor.magnet") and br.area_m2:
            sgn = 1.0 if br.Fs >= 0 else -1.0
            out[br.name] = sgn * float(sol.phi[kb]) / br.area_m2
    return out


def run(design, options: RunOptions | None = None, progress: Optional[Callable[[int, int], Any]] = None):
    """Run a design: returns :class:`fluxpathsim.results.Results`. Raises :class:`DesignError` if the inputs have
    errors. ``progress(done, total)`` reports the flux-map solves (return False to cancel)."""
    from fluxpathsim import performance as perf
    from fluxpathsim.mec import builder, machine
    from fluxpathsim.mass import masses
    from fluxpathsim.model import derived
    from fluxpathsim.results import TYPICAL_FRACTIONS, Results, design_checks, pm_parameters, typical_point

    opt = options or RunOptions()
    issues = validate(design)
    if any(i.level == "error" for i in issues):
        raise DesignError(issues)
    T: dict = {}
    t0 = time.perf_counter()
    m = perf.machine_model(design, map_settings=opt.map_settings, loss_settings=opt.loss_settings, cache=opt.cache,
                           progress=progress, **opt.rotor_kw)
    T["flux_map_s"] = time.perf_counter() - t0
    t = time.perf_counter()
    nb = m.base_speed()
    _, i_d, i_q, _ = m.law(m.Imax)                      # MTPA, or id = 0 for control "id0" (D127)
    rated = m.point(i_d, i_q, nb, m.law_label)
    op = design.operating
    speeds = _speeds(design)
    if op.control == "fixed":
        env = None
        points = [m.point_I_gamma(op.fixed_I_A, op.fixed_gamma_deg, float(n)) for n in speeds]
    else:
        env = perf.envelope(m, speeds)
        points = env.points
    typ = typical_point(m, float(np.max(speeds))) if op.control != "fixed" and len(speeds) else None
    T["performance_s"] = time.perf_counter() - t
    eff = None
    if opt.efficiency_map:
        t = time.perf_counter()
        eff = perf.efficiency_map(m, rpm_max=op.speed_max_rpm, n_speed=opt.n_eff_speed, n_torque=opt.n_eff_torque)
        T["efficiency_map_s"] = time.perf_counter() - t
    # no-load, demagnetization and field quantities on the MEC itself
    t = time.perf_counter()
    sat = m.fm.settings.saturable
    sp, rp = machine.machine_parts(design, saturable=sat, **opt.rotor_kw)
    nl = machine.no_load(sp, rp, n=opt.noload_positions)
    bemf = _back_emf(nl, opt.back_emf_rpm)
    demag: dict = {}
    rated_B: dict = {}
    for th in m.fm.positions:
        fl = builder.flux_linkage(sp, rp, float(th), -m.Imax, 0.0)
        for k, v in _magnet_B(fl.solution).items():
            demag[k] = min(demag.get(k, np.inf), v)
        fr = builder.flux_linkage(sp, rp, float(th), rated.i_d, rated.i_q)
        for k, v in fr.solution.by_key().items():
            rated_B[k] = max(rated_B.get(k, 0.0), v)
    T["field_s"] = time.perf_counter() - t
    der = derived(design)
    pm = pm_parameters(m, rated, der.winding.L_end_H)
    flags = design_checks(design, m, rated, nl, demag, bemf, pm)
    T["total_s"] = time.perf_counter() - t0
    return Results(design.name, m.kind, op.control, points, rated, env, eff, bemf, pm, flags,
                   [i for i in issues if i.level != "error"],
                   machine.full_machine_keys(nl.peak_B_key, sp, rp), machine.full_machine_keys(rated_B, sp, rp),
                   m.fm, T, {"Vmax_V": m.Vmax, "Imax_A": m.Imax, "demag_B_T": demag, "bridge_B_T": nl.bridge_B,
                             "flux_map_key": m.fm.key, "typical_point": typ,
                             "typical_fractions": TYPICAL_FRACTIONS, "masses": masses(design, der)})


# ---------------------------------------------------------------------------
# Sweep
# ---------------------------------------------------------------------------

@dataclass
class SweepResult:
    parameter: str
    values: list
    results: list                       # Results or None (input errors / failed run)
    errors: list                        # message per value ("" when it ran)

    def table(self) -> list[dict]:
        rows = []
        for v, r, e in zip(self.values, self.results, self.errors):
            row = {self.parameter: v, "error": e}
            if r is not None:
                row.update(r.summary())
            rows.append(row)
        return rows


def _set_path(design, path: str, value):
    d = design.model_copy(deep=True)
    obj = d
    parts = path.split(".")
    for name in parts[:-1]:
        if not hasattr(obj, name):
            raise ValueError(f"Unknown input group '{name}' in '{path}'.")
        obj = getattr(obj, name)
    if parts[-1] not in type(obj).model_fields:
        raise ValueError(f"Unknown input '{path}'.")
    setattr(obj, parts[-1], value)
    return d


def sweep(design, parameter: str, values, options: RunOptions | None = None) -> SweepResult:
    """Run the design once per value of one input (dotted path such as ``"stator.L_mm"`` or ``"rotor.tb_mm"``).
    A value that makes the design invalid gives ``None`` with the reason; the others run normally."""
    res, errs, vals = [], [], list(values)
    for v in vals:
        try:
            d = _set_path(design, parameter, v)
            res.append(run(d, options))
            errs.append("")
        except DesignError as e:
            res.append(None)
            errs.append(str(e))
        except ValueError as e:            # pydantic validation of the value itself
            if "Unknown input" in str(e):
                raise
            res.append(None)
            errs.append(str(e).splitlines()[0])
    return SweepResult(parameter, vals, res, errs)


def load(path):
    """Load a design from an .ipm.json file."""
    from fluxpathsim.model import MotorDesign
    return MotorDesign.load(path)


def save(design, path):
    """Save a design to an .ipm.json file; returns the path written."""
    return design.save(path)
