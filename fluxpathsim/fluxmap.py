"""Flux maps (WP15, D54).

lambda_d(id, iq) and lambda_q(id, iq) of the (nonlinear) MEC on a grid of dq currents, averaged over
rotor positions, with bicubic interpolants and a cache keyed by a hash of everything that changes the map.

* **Grid.** id from -k Imax to 0 (``n_id`` points; surface magnets, WP36 / Q8: continued with the same spacing
  to at least +0.1 Imax, so the MTPA line near id = 0 is inside the map), iq from 0 to +k Imax (``n_iq`` points), k = 1.2 by
  default (spec §2.5); default 21 x 21 with n_theta = 5 (D58: the refinement gate fails at 15 x 15 x 3). Surface magnets default to 5 x 7 x 5 (WP36b, D127: ``default_settings``). The iq < 0 half is filled by mirror symmetry (below), so the stored grid and the
  interpolants cover iq in [-k Imax, +k Imax] with ``2 n_iq - 1`` points and are smooth through iq = 0.
* **Rotor-position averaging (spec §2.3).** ``n_theta`` positions over the averaging span S, placed
  symmetrically about the d-axis: theta_k = phi_A + (k - (n_theta - 1) / 2) S / n_theta (midpoint rule
  over [-S/2, +S/2]). S is the period of the dq flux linkages, tau lcm(6p, Q) / (6p) (default, D54 / D55), or
  one slot pitch tau with ``span="slot_pitch"`` (spec §2.3 as of Rev 1): one slot pitch removes the slotting ripple
  but not the 6th-harmonic ripple of an integral-slot winding with q >= 2 (period two slot pitches on the
  Prius), which biases the average by up to about 1 % in lambda and a few % in torque. With a mirror-symmetric rotor and a balanced winding, reflecting the machine
  about the d-axis maps (theta, id, iq) to (-theta, id, -iq), so on this symmetric position set
  lambda_d is exactly even in iq and lambda_q exactly odd (verified to round-off in the tests). The
  WP11 ``linear_parameters()`` set (k tau / n from the d-axis) is not symmetric and is kept unchanged.
* **Continuation.** For each position the network is assembled once (the air-gap branches depend only on
  the rotor angle) and only the tooth MMFs change between grid points. Points are solved in a fixed path:
  down the iq = 0 column from (0, 0), then out along each id row in increasing iq; each solve is
  warm-started from its neighbour on that path (spec §2.4). A failed warm solve is retried cold before
  an error is raised.
* **Interpolants.** Bicubic interpolating splines (``scipy.interpolate.RectBivariateSpline``, s = 0) of the
  averaged lambda_d and lambda_q; they reproduce the grid exactly and give first derivatives (incremental
  inductances, WP16). Evaluation outside the grid raises ``ValueError`` rather than extrapolating.
* **Extras kept for later work packages.** Per-position flux linkages (averaging studies, WP16), peak |B|
  per region group (max over the sector's branches and the positions; WP17 stator iron loss), the
  half-range of |B| over the positions for every rotor iron branch with its volume (WP17 rotor iron loss),
  and solve statistics (iterations, time, fallbacks).
* **Cache.** :func:`map_key` hashes the design's stator, rotor, winding, materials and overrides groups,
  the resolved steel B-H and magnet data, the map settings, the rotor-model options and
  ``FLUXMAP_VERSION``. The design name, description, source, the operating group (voltage, speeds, control
  mode) and the loss-only inputs (D63) do not change the maps and are left out; the grid current is part of the
  settings.
  :class:`FluxMapCache` keeps recent maps in memory and, given a directory, as ``<key>.ipm.cache`` files
  (NumPy ``.npz`` content, loaded without pickle).

* **Derived parameters (WP16, D56).** psi_m = lambda_d(0, 0); psi_d0(iq) = lambda_d(0, iq); torque from the
  interpolated maps; incremental inductances Ldd, Lqq, Ldq, Lqd (spline derivatives; Ldq = Lqd by reciprocity of
  the conservative MEC); apparent inductances Ld = (lambda_d - psi_d0(iq)) / id, Lq = lambda_q / iq.
  :func:`compare_maps` measures the change between two maps (refinement studies).
"""

from __future__ import annotations

import hashlib
import io
import json
import math
import os
import time
from collections import OrderedDict
from dataclasses import asdict, dataclass, field, is_dataclass
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from scipy.interpolate import RectBivariateSpline

from fluxpathsim.mec import builder
from fluxpathsim.mec.machine import REGION_GROUPS
from fluxpathsim.mec.solver import ConvergenceError

FLUXMAP_VERSION = 5          # bump when the map computation changes, so cached maps are recomputed
SPM_ID_POSITIVE = 0.1        # surface magnets (WP36, Q8): the map reaches id = +0.1 Imax (in the key, SPM only)
SPM_MAP_GRID = (5, 7)        # surface magnets (WP36b, D127): default n_id x n_iq (n_theta 5 as IPM); 210 solves
SPM_NETWORK_VERSION = 2      # surface-magnet rotor network (in the key, SPM only): 2 = at least 5 cells (D127)
CACHE_SUFFIX = ".ipm.cache"

__all__ = ["FLUXMAP_VERSION", "SPM_ID_POSITIVE", "SPM_MAP_GRID", "default_settings", "id_positive_A", "FluxMapSettings", "FluxMap", "FluxMapCache", "FluxMapError", "FluxMapCancelled",
           "averaging_positions", "averaging_span", "ripple_period", "compare_maps", "sample_points", "analytic_flux_map", "map_key", "compute_flux_map", "flux_map", "default_cache"]


class FluxMapError(RuntimeError):
    """A grid point could not be solved (warm and cold start both failed)."""


class FluxMapCancelled(RuntimeError):
    """The progress callback asked to stop."""


# ---------------------------------------------------------------------------
# Settings
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class FluxMapSettings:
    n_id: int = 21                    # id points on [-k Imax, 0] (D58; spec Rev 1: 15)
    n_iq: int = 21                    # iq points on [0, +k Imax] (mirrored to 2 n_iq - 1 points)
    n_theta: int = 5                  # rotor positions over the averaging span (D58; odd counts: even ones alias)
    current_factor: float = 1.2       # k: grid edge = k x Imax (spec §2.5)
    I_max_A: Optional[float] = None   # None: the design's Imax_A (peak)
    tol: float = 1e-9                 # nonlinear solve tolerance (spec §2.4)
    saturable: bool = True            # False: linear steel (WP11/12 model), for checks
    span: str = "ripple_period"       # averaging span: dq ripple period (default, D55) or "slot_pitch" (spec §2.3 Rev 1)

    def validate(self) -> None:
        if self.n_id < 4 or self.n_iq < 4:
            raise ValueError("Flux maps need at least 4 points in id and in iq (bicubic interpolation).")
        if not 1 <= self.n_theta <= 64:
            raise ValueError("n_theta must be between 1 and 64.")
        if not self.current_factor > 0:
            raise ValueError("current_factor must be positive.")
        if self.I_max_A is not None and not self.I_max_A > 0:
            raise ValueError("I_max_A must be positive.")
        if not 0 < self.tol < 1e-3:
            raise ValueError("tol must be in (0, 1e-3).")
        if self.span not in ("slot_pitch", "ripple_period"):
            raise ValueError("span must be 'slot_pitch' or 'ripple_period'.")

    def grid_current(self, design) -> float:
        """Grid edge current (A peak): k x Imax."""
        I = self.I_max_A if self.I_max_A is not None else float(design.operating.Imax_A)
        return self.current_factor * I


def ripple_period(sp) -> float:
    """Rotor angle (mechanical, rad) after which the dq flux linkages repeat: the smallest shift that is both a
    whole number of slot pitches (stator geometry) and of 60 electrical degrees (phase relabelling of a
    balanced three-phase winding), tau lcm(6p, Q) / (6p). Prius 48 / 8: two slot pitches; Ref-I 9 / 6: one."""
    return sp.tau * math.lcm(6 * sp.p, sp.Q) / (6 * sp.p)


def averaging_span(sp, span: str = "ripple_period") -> float:
    """Averaging span (mechanical, rad): the dq ripple period (default, D55) or one slot pitch."""
    if span == "slot_pitch":
        return sp.tau
    if span == "ripple_period":
        return ripple_period(sp)
    raise ValueError("span must be 'slot_pitch' or 'ripple_period'.")


def averaging_positions(sp, n_theta: int, span: str = "ripple_period") -> np.ndarray:
    """n_theta rotor angles (mechanical, rad) spread evenly over the averaging span (midpoint rule) and
    symmetric about the d-axis (phi_A)."""
    return sp.phi_A + (np.arange(n_theta) - (n_theta - 1) / 2) * averaging_span(sp, span) / n_theta


# ---------------------------------------------------------------------------
# Result object
# ---------------------------------------------------------------------------

@dataclass
class FluxMap:
    """Position-averaged dq flux linkage maps. Arrays are indexed [i_id, i_iq] on ``id_A`` x ``iq_A``."""
    id_A: np.ndarray                  # (n_id,) ascending, -k Imax .. 0 (surface magnets: .. about +0.1 Imax)
    iq_A: np.ndarray                  # (2 n_iq - 1,) ascending, -k Imax .. +k Imax
    lambda_d: np.ndarray              # (n_id, n_iqf) averaged (Wb)
    lambda_q: np.ndarray
    lambda_d_pos: np.ndarray          # (n_theta, n_id, n_iqf) per rotor position (Wb)
    lambda_q_pos: np.ndarray
    positions: np.ndarray             # (n_theta,) rotor angles used (mechanical, rad)
    peak_B: dict                      # region group -> (n_id, n_iqf) max |B| over sector and positions (T)
    iterations: np.ndarray            # (n_theta, n_id, n_iq) Newton iterations of the computed half
    solve_ms: np.ndarray              # (n_theta, n_id, n_iq) time per solve (ms)
    p: int
    key: str
    settings: FluxMapSettings
    info: dict = field(default_factory=dict)
    ripple_B: dict = field(default_factory=dict)  # rotor group -> (n_id, n_iq, n_branch) half-range of |B| over the
                                                  # positions, computed half iq >= 0 (mirror-invariant per group; WP17)
    ripple_w: dict = field(default_factory=dict)  # rotor group -> (n_branch,) branch iron volume (m^3), the weights
    _splines: dict = field(default_factory=dict, init=False, repr=False, compare=False)

    # -- grid quantities --------------------------------------------------------
    @property
    def i_grid_A(self) -> float:
        return float(self.iq_A[-1])

    @property
    def shape(self) -> tuple:
        return self.lambda_d.shape

    def torque_grid(self) -> np.ndarray:
        """Electromagnetic torque on the grid, T = 3/2 p (lambda_d iq - lambda_q id) (N m)."""
        I_d, I_q = np.meshgrid(self.id_A, self.iq_A, indexing="ij")
        return 1.5 * self.p * (self.lambda_d * I_q - self.lambda_q * I_d)

    # -- interpolants -----------------------------------------------------------
    def _spline(self, which: str) -> RectBivariateSpline:
        s = self._splines.get(which)
        if s is None:
            z = self.lambda_d if which == "d" else self.lambda_q
            s = RectBivariateSpline(self.id_A, self.iq_A, z, kx=3, ky=3, s=0)
            self._splines[which] = s
        return s

    def _check_range(self, i_d, i_q) -> None:
        tol = 1e-9 * self.i_grid_A
        i_d, i_q = np.asarray(i_d, float), np.asarray(i_q, float)
        if (np.any(i_d < self.id_A[0] - tol) or np.any(i_d > self.id_A[-1] + tol)
                or np.any(np.abs(i_q) > self.iq_A[-1] + tol)):
            raise ValueError(f"Current outside the flux map (id {self.id_A[0]:.4g}..{self.id_A[-1]:.4g} A, "
                             f"|iq| <= {self.iq_A[-1]:.4g} A); recompute with a larger current_factor.")

    def lambda_dq(self, i_d, i_q, d_id: int = 0, d_iq: int = 0):
        """Interpolated (lambda_d, lambda_q) at (i_d, i_q) (arrays broadcast), or their partial derivatives of
        order (d_id, d_iq) (e.g. d_id = 1: incremental inductances d lambda / d id, H)."""
        self._check_range(i_d, i_q)
        i_d, i_q = np.broadcast_arrays(np.asarray(i_d, float), np.asarray(i_q, float))
        out = []
        for w in ("d", "q"):
            v = self._spline(w).ev(i_d.ravel(), i_q.ravel(), dx=d_id, dy=d_iq).reshape(i_d.shape)
            out.append(float(v) if v.ndim == 0 else v)
        return tuple(out)

    # -- derived parameters (WP16, D56) ------------------------------------------------
    @property
    def psi_m(self) -> float:
        """Magnet flux linkage psi_m = lambda_d(0, 0) (Wb), the grid value (no interpolation)."""
        return float(self.lambda_d[int(np.argmin(np.abs(self.id_A))), int(np.argmin(np.abs(self.iq_A)))])

    def psi_d0(self, i_q):
        """lambda_d(0, iq) (Wb): the magnet flux linkage under q-axis load (cross-saturation lowers it)."""
        return self.lambda_dq(np.zeros_like(np.asarray(i_q, float)), i_q)[0]

    def torque(self, i_d, i_q):
        """Electromagnetic torque from the interpolated maps, T = 3/2 p (lambda_d iq - lambda_q id) (N m)."""
        ld, lq = self.lambda_dq(i_d, i_q)
        return 1.5 * self.p * (ld * np.asarray(i_q, float) - lq * np.asarray(i_d, float))

    def incremental_inductances(self, i_d, i_q) -> dict:
        """Incremental (differential) inductances (H): Ldd = d lambda_d / d id, Lqq = d lambda_q / d iq and the
        cross terms Ldq = d lambda_d / d iq, Lqd = d lambda_q / d id. The MEC is conservative, so Ldq = Lqd
        (reciprocity: lambda_d, lambda_q = (2/3) grad of the co-energy in (id, iq))."""
        ldd, lqd = self.lambda_dq(i_d, i_q, d_id=1)
        ldq, lqq = self.lambda_dq(i_d, i_q, d_iq=1)
        return {"Ldd": ldd, "Lqq": lqq, "Ldq": ldq, "Lqd": lqd}

    def apparent_inductances(self, i_d, i_q):
        """Apparent (secant) inductances (H): Ld = (lambda_d(id, iq) - lambda_d(0, iq)) / id, Lq = lambda_q / iq, so
        that lambda_d = psi_d0(iq) + Ld id, lambda_q = Lq iq and T = 3/2 p (psi_d0 iq + (Ld - Lq) id iq) exactly.
        At id = 0 (iq = 0) the limit, the incremental Ldd (Lqq), is returned."""
        i_d, i_q = np.broadcast_arrays(np.asarray(i_d, float), np.asarray(i_q, float))
        ld, lq = self.lambda_dq(i_d, i_q)
        ld0 = self.lambda_dq(np.zeros_like(i_d), i_q)[0]
        inc = self.incremental_inductances(i_d, i_q)
        eps = 1e-9 * self.i_grid_A
        with np.errstate(divide="ignore", invalid="ignore"):
            Ld = np.where(np.abs(i_d) > eps, (np.asarray(ld) - ld0) / np.where(np.abs(i_d) > eps, i_d, 1.0), inc["Ldd"])
            Lq = np.where(np.abs(i_q) > eps, np.asarray(lq) / np.where(np.abs(i_q) > eps, i_q, 1.0), inc["Lqq"])
        if Ld.ndim == 0:
            return float(Ld), float(Lq)
        return Ld, Lq

    def averaging_spread(self) -> dict:
        """Largest spread (max - min) of lambda_d and lambda_q over the rotor positions, relative to the largest
        |lambda| on the map: how much slotting the averaging removes."""
        scale = max(float(np.max(np.abs(self.lambda_d))), float(np.max(np.abs(self.lambda_q))), 1e-30)
        return {"d": float(np.max(np.ptp(self.lambda_d_pos, axis=0)) / scale),
                "q": float(np.max(np.ptp(self.lambda_q_pos, axis=0)) / scale)}

    # -- storage ------------------------------------------------------------------
    def to_bytes(self) -> bytes:
        meta = {"fluxmap_version": FLUXMAP_VERSION, "key": self.key, "p": self.p,
                "settings": asdict(self.settings), "info": self.info, "B_groups": list(self.peak_B),
                "R_groups": list(self.ripple_B)}
        arrays = {"id_A": self.id_A, "iq_A": self.iq_A, "lambda_d": self.lambda_d, "lambda_q": self.lambda_q,
                  "lambda_d_pos": self.lambda_d_pos, "lambda_q_pos": self.lambda_q_pos,
                  "positions": self.positions, "iterations": self.iterations, "solve_ms": self.solve_ms,
                  "meta": np.frombuffer(json.dumps(meta).encode("utf-8"), dtype=np.uint8)}
        for k, g in enumerate(self.peak_B):
            arrays[f"B{k}"] = self.peak_B[g]
        for k, g in enumerate(self.ripple_B):
            arrays[f"R{k}"], arrays[f"W{k}"] = self.ripple_B[g], self.ripple_w[g]
        buf = io.BytesIO()
        np.savez_compressed(buf, **arrays)
        return buf.getvalue()

    @classmethod
    def from_bytes(cls, data: bytes) -> "FluxMap":
        with np.load(io.BytesIO(data), allow_pickle=False) as z:
            meta = json.loads(bytes(z["meta"]).decode("utf-8"))
            if meta.get("fluxmap_version") != FLUXMAP_VERSION:
                raise ValueError("Cached flux map was made by a different FLUXMAP_VERSION.")
            arr = {k: z[k] for k in z.files if k != "meta"}
        peak = {g: arr[f"B{k}"] for k, g in enumerate(meta["B_groups"])}
        rip = {g: arr[f"R{k}"] for k, g in enumerate(meta.get("R_groups", []))}
        wts = {g: arr[f"W{k}"] for k, g in enumerate(meta.get("R_groups", []))}
        return cls(arr["id_A"], arr["iq_A"], arr["lambda_d"], arr["lambda_q"], arr["lambda_d_pos"],
                   arr["lambda_q_pos"], arr["positions"], peak, arr["iterations"], arr["solve_ms"],
                   int(meta["p"]), meta["key"], FluxMapSettings(**meta["settings"]), meta["info"], rip, wts)


# ---------------------------------------------------------------------------
# Analytic (linear) flux map, for verification (WP18)
# ---------------------------------------------------------------------------

def analytic_flux_map(psi_m: float, Ld: float, Lq: float, p: int, I_grid_A: float, n: int = 21) -> FluxMap:
    """Flux map of a linear machine, lambda_d = psi_m + Ld id, lambda_q = Lq iq, on the standard grid layout
    (id in [-I_grid, 0], iq in [-I_grid, +I_grid]). Cubic splines reproduce it exactly. No B data."""
    id_A = np.linspace(-I_grid_A, 0.0, n)
    iq_half = np.linspace(0.0, I_grid_A, n)
    iq_A = np.concatenate([-iq_half[:0:-1], iq_half])
    I_d, I_q = np.meshgrid(id_A, iq_A, indexing="ij")
    ld, lq = psi_m + Ld * I_d, Lq * I_q
    settings = FluxMapSettings(n_id=n, n_iq=n, n_theta=1, I_max_A=I_grid_A, current_factor=1.0, saturable=False)
    z = np.zeros((1, n, n))
    return FluxMap(id_A, iq_A, ld, lq, ld[None], lq[None], np.zeros(1), {}, z.astype(int), z, int(p),
                   f"analytic:{psi_m}:{Ld}:{Lq}:{p}:{I_grid_A}:{n}", settings,
                   {"analytic": True, "psi_m": psi_m, "Ld": Ld, "Lq": Lq})


# ---------------------------------------------------------------------------
# Refinement comparison (WP16)
# ---------------------------------------------------------------------------

def sample_points(I_A: float, n: int = 200, seed: int = 1) -> tuple[np.ndarray, np.ndarray]:
    """n reproducible (id, iq) points inside the current circle |i| <= I_A, id <= 0, iq >= 0 (motoring quadrant)."""
    rng = np.random.default_rng(seed)
    r = I_A * np.sqrt(rng.uniform(0.0, 1.0, n))
    g = rng.uniform(0.0, math.pi / 2, n)
    return -r * np.sin(g), r * np.cos(g)


def compare_maps(a: FluxMap, b: FluxMap, I_A: float, n: int = 200, seed: int = 1, l_floor: float = 0.2) -> dict:
    """Largest differences between two maps of the same design at n test points inside |i| <= I_A:
    lambda (relative to the largest |lambda| of map b), torque (relative to the largest |T| at the points),
    apparent Ld, Lq and incremental Ldd, Lqq (relative, at points with |id| and |iq| > ``l_floor`` x I_A: the
    apparent Ld = (lambda_d - psi_d0) / id is ill-conditioned at small |id|, where it is multiplied by id in the
    torque and carries no weight; spec §7 compares apparent L on MTPA at 25-100 % Imax)."""
    i_d, i_q = sample_points(I_A, n, seed)
    lam_a, lam_b = np.array(a.lambda_dq(i_d, i_q)), np.array(b.lambda_dq(i_d, i_q))
    lam_scale = float(np.max(np.abs(lam_b)))
    Ta, Tb = a.torque(i_d, i_q), b.torque(i_d, i_q)
    La, Lb = np.array(a.apparent_inductances(i_d, i_q)), np.array(b.apparent_inductances(i_d, i_q))
    ia, ib = a.incremental_inductances(i_d, i_q), b.incremental_inductances(i_d, i_q)
    m = (np.abs(i_d) > l_floor * I_A) & (np.abs(i_q) > l_floor * I_A)
    rel = lambda x, y: float(np.max(np.abs(x[m] - y[m]) / np.abs(y[m])))
    return {"lambda": float(np.max(np.abs(lam_a - lam_b))) / lam_scale,
            "torque": float(np.max(np.abs(Ta - Tb)) / np.max(np.abs(Tb))),
            "Ld_app": rel(La[0], Lb[0]), "Lq_app": rel(La[1], Lb[1]),
            "Ldd": rel(ia["Ldd"], ib["Ldd"]), "Lqq": rel(ia["Lqq"], ib["Lqq"])}


# ---------------------------------------------------------------------------
# Cache key
# ---------------------------------------------------------------------------

def _jsonable(x):
    if is_dataclass(x) and not isinstance(x, type):
        return {k: _jsonable(v) for k, v in asdict(x).items()}
    if isinstance(x, dict):
        return {str(k): _jsonable(v) for k, v in sorted(x.items(), key=lambda kv: str(kv[0]))}
    if isinstance(x, (list, tuple)):
        return [_jsonable(v) for v in x]
    if isinstance(x, np.ndarray):
        return x.tolist()
    if isinstance(x, (np.floating, np.integer)):
        return x.item()
    if x is None or isinstance(x, (bool, int, float, str)):
        return x
    return repr(x)


LOSS_ONLY_FIELDS = {"materials": ("iron_harmonic_factor",), "overrides": ("mech_loss_W_per_krpm2",)}   # D63


def _without(group: dict, names) -> dict:
    return {k: v for k, v in group.items() if k not in names}


def is_surface(design) -> bool:
    return getattr(design.rotor, "topology", "") == "SPM"


def default_settings(design=None) -> FluxMapSettings:
    """Default map settings of a design: 21 x 21 x 5 (D58), or 5 x 7 x 5 for surface magnets (WP36b, D127: within
    0.04 % of 21 x 21 x 5 on Ref-S torque, base speed and power, 0.12 % at 3 x Imax; nearly linear d axis)."""
    if design is not None and is_surface(design):
        return FluxMapSettings(n_id=SPM_MAP_GRID[0], n_iq=SPM_MAP_GRID[1])
    return FluxMapSettings()


def map_key(design, settings: FluxMapSettings | None = None, **rotor_kw) -> str:
    """SHA-256 hex key of everything that changes the flux map (see module docstring)."""
    from fluxpathsim import __version__, materials

    settings = settings or default_settings(design)
    d = design.model_dump(mode="json")
    lib = materials.library()
    steel = lib.steel(design.materials.steel)
    magnet = lib.magnet(design.materials.magnet)
    payload = {
        "fluxmap_version": FLUXMAP_VERSION,
        "package": __version__,
        "design": {g: _without(d[g], LOSS_ONLY_FIELDS.get(g, ())) for g in
                   ("stator", "rotor", "winding", "materials", "overrides") if g in d},
        "format_version": d.get("format_version"),
        "steel": {"bh": _jsonable(steel.bh_data), "Js_T": steel.Js_T},
        "magnet": _jsonable(magnet),
        "settings": asdict(settings),
        "grid_current_A": settings.grid_current(design),
        "rotor_kw": _jsonable(rotor_kw),
    }
    id_pos = id_positive_A(design, settings)
    if id_pos > 0:                                        # surface magnets only: IPM keys unchanged
        payload["id_positive_A"] = id_pos
    if is_surface(design):                                # surface-magnet network revision (D127); IPM unchanged
        payload["spm_network"] = SPM_NETWORK_VERSION
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=True)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------------------
# Computation
# ---------------------------------------------------------------------------

class _PositionSolver:
    """One rotor position: the network is assembled once; grid points change only the tooth MMFs."""

    def __init__(self, sp, rp, theta_r: float, tol: float):
        self.sp, self.theta_r, self.tol = sp, theta_r, tol
        self.theta_e = sp.p * (theta_r - sp.phi_A)
        self.net = builder.assemble(sp, rp, theta_r, np.zeros(3))
        self.body = [self.net.branch(f"body{j}") for j in range(sp.Ns)]
        names = [br.name for br in self.net.branches]
        self.body_idx = np.array([names.index(f"body{j}") for j in range(sp.Ns)])
        # region-group index arrays for peak B
        self.groups: dict = {}
        for k, br in enumerate(self.net.branches):
            if br.key and br.area_m2:
                for pre, label in REGION_GROUPS.items():
                    if br.key.startswith(pre):
                        self.groups.setdefault(label, []).append(k)
                        break
        self.groups = {g: np.array(ix) for g, ix in self.groups.items()}
        self.area = np.array([br.area_m2 or np.inf for br in self.net.branches], float)
        # rotor iron branches in a fixed (name) order, the same at every position: per-branch ripple (WP17)
        self.rotor_groups: dict = {}
        for g, ix in self.groups.items():
            if g.startswith("rotor") and g != "magnet":
                ix = sorted(ix, key=lambda k: self.net.branches[k].name)
                self.rotor_groups[g] = np.array(ix)
        self.rotor_w = {g: np.array([(self.net.branches[k].area_m2 or 0.0) * (self.net.branches[k].length_m or 0.0)
                                     for k in ix]) for g, ix in self.rotor_groups.items()}

    def solve(self, i_d: float, i_q: float, guess=None):
        i_abc = builder.park_currents(i_d, i_q, self.theta_e)
        F = self.sp.N.T @ i_abc
        for j, br in enumerate(self.body):
            br.Fs = float(F[j])
        if self.net.is_nonlinear:
            try:
                sol = self.net.solve("mesh", tol=self.tol, guess=guess)
            except ConvergenceError:
                if guess is None:
                    raise
                sol = self.net.solve("mesh", tol=self.tol)          # cold retry
        else:
            sol = self.net.solve("mesh")
        lam = self.sp.multiplier * (self.sp.N @ sol.phi[self.body_idx]) + self.sp.L_end_H * i_abc
        ld, lq = builder.park(lam, self.theta_e)
        B = np.abs(sol.phi) / self.area
        peak = {g: float(B[ix].max()) for g, ix in self.groups.items()}
        self.last_rotor_B = {g: B[ix] for g, ix in self.rotor_groups.items()}
        return ld, lq, peak, sol


def id_positive_A(design, settings: FluxMapSettings | None = None) -> float:
    """Positive d-axis current the map must reach (A peak): SPM_ID_POSITIVE x Imax for surface magnets, else 0."""
    if getattr(design.rotor, "topology", "") != "SPM":
        return 0.0
    settings = settings or FluxMapSettings()
    return SPM_ID_POSITIVE * settings.grid_current(design) / settings.current_factor


def compute_flux_map(sp, rp, settings: FluxMapSettings, I_grid_A: float, key: str = "",
                     progress: Callable[[int, int], Optional[bool]] | None = None, id_pos_A: float = 0.0) -> FluxMap:
    """Compute a flux map from assembled stator / rotor parts (no caching). ``progress(done, total)`` is
    called after every solve; returning False cancels (``FluxMapCancelled``). ``id_pos_A`` > 0 continues the id
    grid past 0 with the same spacing until it reaches at least that current (surface magnets)."""
    settings.validate()
    t_start = time.perf_counter()
    n_q, n_t = settings.n_iq, settings.n_theta
    id_A = np.linspace(-I_grid_A, 0.0, settings.n_id)
    if id_pos_A > 0:
        h = I_grid_A / (settings.n_id - 1)
        id_A = np.concatenate([id_A, h * np.arange(1, int(math.ceil(id_pos_A / h - 1e-9)) + 1)])
    n_d = len(id_A)
    i0 = settings.n_id - 1                                 # index of id = 0
    iq_half = np.linspace(0.0, I_grid_A, n_q)
    pos = averaging_positions(sp, n_t, settings.span)
    ld = np.empty((n_t, n_d, n_q))
    lq = np.empty((n_t, n_d, n_q))
    its = np.zeros((n_t, n_d, n_q), int)
    ms = np.zeros((n_t, n_d, n_q))
    peak: dict = {}
    rotB: dict = {}                                        # rotor group -> (n_t, n_d, n_q, n_branch) |B|
    rot_w: dict = {}
    fallbacks = 0
    total, done = n_t * n_d * n_q, 0
    order_d = list(range(i0, n_d)) + list(range(i0 - 1, -1, -1))   # id = 0 first, then outwards (positive first)

    for t, th in enumerate(pos):
        ps = _PositionSolver(sp, rp, float(th), settings.tol)
        col_guesses: dict = {}
        for a in order_d:
            col_guess = col_guesses.get(a - 1 if a > i0 else a + 1)     # the neighbour towards id = 0
            guess = col_guess
            for b in range(n_q):
                t0 = time.perf_counter()
                try:
                    l_d, l_q, pk, sol = ps.solve(float(id_A[a]), float(iq_half[b]), guess)
                except ConvergenceError as e:
                    raise FluxMapError(f"Flux map point id = {id_A[a]:.4g} A, iq = {iq_half[b]:.4g} A, "
                                       f"rotor angle {math.degrees(th):.3f} deg did not converge: {e}") from e
                ms[t, a, b] = (time.perf_counter() - t0) * 1e3
                its[t, a, b] = sol.info.get("iterations", 0)
                fallbacks += bool(sol.info.get("fallback_used", False))
                ld[t, a, b], lq[t, a, b] = l_d, l_q
                for g, v in pk.items():
                    arr = peak.setdefault(g, np.zeros((n_d, n_q)))
                    arr[a, b] = max(arr[a, b], v)
                for g, v in ps.last_rotor_B.items():
                    arr = rotB.get(g)
                    if arr is None:
                        arr = rotB[g] = np.zeros((n_t, n_d, n_q, len(v)))
                        rot_w[g] = ps.rotor_w[g]
                    if arr.shape[-1] == len(v):
                        arr[t, a, b] = v
                guess = sol if ps.net.is_nonlinear else None
                if b == 0:
                    col_guesses[a] = guess
                done += 1
                if progress is not None and progress(done, total) is False:
                    raise FluxMapCancelled("Flux map cancelled.")

    # Mirror to iq < 0. Reflection about the d-axis maps (theta, id, iq) -> (-theta, id, -iq): position t at
    # -iq equals position n_t - 1 - t at +iq (the position set is symmetric), lambda_d even, lambda_q odd.
    def full(x, odd=False, per_position=False):
        src = x[::-1] if per_position else x
        neg = src[..., :0:-1]
        return np.concatenate([-neg if odd else neg, x], axis=-1)

    iq_A = np.concatenate([-iq_half[:0:-1], iq_half])
    ld_pos, lq_pos = full(ld, per_position=True), full(lq, odd=True, per_position=True)
    lq_half = lq.mean(axis=0)
    lq_half[:, 0] = 0.0                                    # exactly zero by symmetry on iq = 0 (was round-off)
    lam_d, lam_q = full(ld.mean(axis=0)), full(lq_half, odd=True)      # averages exactly even / odd
    info = {"n_solves": total, "total_s": time.perf_counter() - t_start,
            "solve_s": float(ms.sum()) / 1e3, "fallbacks": fallbacks,
            "max_iterations": int(its.max()), "mean_iterations": float(its.mean()),
            "saturable": bool(sp.info.get("saturable", False)), "bridge_model": rp.info.get("bridge_model"),
            "multiplier": sp.multiplier}
    ripple = {g: 0.5 * (v.max(axis=0) - v.min(axis=0)) for g, v in rotB.items()}
    return FluxMap(id_A, iq_A, lam_d, lam_q, ld_pos, lq_pos, pos,
                   {g: full(v) for g, v in peak.items()}, its, ms, sp.p, key, settings, info, ripple, rot_w)


# ---------------------------------------------------------------------------
# Cache
# ---------------------------------------------------------------------------

class FluxMapCache:
    """Recent flux maps by key: in memory (``max_items``, least recently used dropped) and, when a directory
    is given, on disk as ``<key>.ipm.cache``. Unreadable or mismatched files are ignored and replaced."""

    def __init__(self, directory: str | Path | None = None, max_items: int = 8):
        self.directory = Path(directory) if directory is not None else None
        self.max_items = max_items
        self._mem: OrderedDict[str, FluxMap] = OrderedDict()
        self.hits = self.misses = self.disk_hits = 0

    def _path(self, key: str) -> Path | None:
        return self.directory / f"{key}{CACHE_SUFFIX}" if self.directory is not None else None

    def get(self, key: str) -> FluxMap | None:
        fm = self._mem.get(key)
        if fm is not None:
            self._mem.move_to_end(key)
            self.hits += 1
            return fm
        path = self._path(key)
        if path is not None and path.is_file():
            try:
                fm = FluxMap.from_bytes(path.read_bytes())
                if fm.key != key:
                    raise ValueError("key mismatch")
            except Exception:                       # corrupt, old version or foreign file: recompute
                fm = None
            if fm is not None:
                self._remember(key, fm)
                self.hits += 1
                self.disk_hits += 1
                return fm
        self.misses += 1
        return None

    def _remember(self, key: str, fm: FluxMap) -> None:
        self._mem[key] = fm
        self._mem.move_to_end(key)
        while len(self._mem) > self.max_items:
            self._mem.popitem(last=False)

    def put(self, key: str, fm: FluxMap) -> None:
        self._remember(key, fm)
        path = self._path(key)
        if path is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(path.suffix + ".tmp")
            tmp.write_bytes(fm.to_bytes())
            os.replace(tmp, path)                   # atomic: a reader never sees half a file

    def clear(self, disk: bool = False) -> None:
        self._mem.clear()
        if disk and self.directory is not None and self.directory.is_dir():
            for f in self.directory.glob(f"*{CACHE_SUFFIX}"):
                f.unlink()

    def __contains__(self, key: str) -> bool:
        p = self._path(key)
        return key in self._mem or (p is not None and p.is_file())

    def __len__(self) -> int:
        return len(self._mem)


_DEFAULT_CACHE = FluxMapCache()


def default_cache() -> FluxMapCache:
    """The process-wide in-memory cache used by :func:`flux_map` unless another is passed."""
    return _DEFAULT_CACHE


def flux_map(design, settings: FluxMapSettings | None = None, *, cache: FluxMapCache | None | bool = True,
             progress: Callable[[int, int], Optional[bool]] | None = None, **rotor_kw) -> FluxMap:
    """Flux map of a design (saturable MEC by default), from the cache when the key matches.

    ``cache``: True (default) = the process-wide in-memory cache, a :class:`FluxMapCache`, or False / None for
    no caching. ``rotor_kw`` go to the rotor part (e.g. ``bridge_model``) and are part of the key."""
    from fluxpathsim.mec.machine import machine_parts

    settings = settings or default_settings(design)
    settings.validate()
    c = cache if isinstance(cache, FluxMapCache) else (_DEFAULT_CACHE if cache is True else None)
    key = map_key(design, settings, **rotor_kw)
    if c is not None:
        fm = c.get(key)
        if fm is not None:
            return fm
    sp, rp = machine_parts(design, saturable=settings.saturable, **rotor_kw)
    fm = compute_flux_map(sp, rp, settings, settings.grid_current(design), key=key, progress=progress,
                          id_pos_A=id_positive_A(design, settings))
    fm.info["design_name"] = design.name
    if c is not None:
        c.put(key, fm)
    return fm
