"""Electrical steel: B-H curve and iron-loss model.

B-H curve
---------
The MEC solver needs H(B) (given branch flux -> B -> H), the permeability
mu(B) = B / H(B) and its derivative for the Newton Jacobian. The curve is
built as follows:

1. Datasheet points are converted to flux density (B = J + mu0 H when the
   source gives polarization J) and the origin is added.
2. Above the last data point, the curve is extended with the classical
   approach-to-saturation law J(H) = Js - (Js - Jn) Hn / H, sampled at a few
   synthetic knots up to mu0 H = 1 T (B about Js + 1 T). This keeps the slope falling smoothly
   towards mu0 instead of jumping to it at the last data point.
3. H(B) is a monotone cubic (PCHIP) interpolant through all knots, so H is
   strictly increasing in B and mu(B) > 0 everywhere.
4. Beyond the last knot, H(B) = H_last + (B - B_last) / mu0 (slope exactly
   mu0, spec §2.4).

H(B) is odd in B and mu(B) is even, so the MEC can pass signed flux densities.

Iron loss
---------
Bertotti three-term model with flux-density dependent coefficients::

    p(f, B) = kh(B) f + kc(B) f^2 + ke(B) f^1.5        [W/kg, B peak in T]
    (hysteresis)       (classical eddy) (excess)

At every tabulated B, (kh, kc, ke) >= 0 are fitted across frequency by
non-negative least squares on relative error (:class:`LossModel`); between
rows kh is interpolated in log-log (PCHIP) and the normalised eddy and excess
coefficients kc/B^2, ke/B^1.5 linearly. Rows with fewer than three usable
frequencies, or none at or below 200 Hz, keep the normalised eddy/excess coefficients of the nearest full
row and fit kh only. Outside the table: power-law extrapolation of kh, constant
normalised eddy/excess. This reproduces datasheet tables within a few percent,
which a single global formula does not (up to 8 % systematic error on these
grades).

A global modified Bertotti fit (Ionel et al., IEEE Trans. Ind. Appl. 43(6),
2007), ``p = kh f B^(a+bB) + kc f^2 B^2 + ke f^1.5 B^1.5``, is also provided
(:func:`fit_loss`) as a compact summary and for comparison with the classical
eddy coefficient pi^2 d^2 / (6 rho_e rho_m).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import cached_property

import numpy as np
from scipy.interpolate import PchipInterpolator
from scipy.optimize import least_squares, nnls

MU0 = 4e-7 * np.pi

# Synthetic saturation knots: geometric from 1.5 Hn to where mu0 H = 1 T
# (at least 3 Hn). Beyond that the remaining dJ/dH is < 1 % of mu0.
_SAT_KNOTS = 8
_SAT_END_MU0H_T = 1.0


# ---------------------------------------------------------------------------
# B-H curve
# ---------------------------------------------------------------------------

class BHCurve:
    """Monotone single-valued B-H curve with mu0-slope extrapolation."""

    def __init__(self, H, values, quantity: str = "B", Js: float | None = None):
        H = np.asarray(H, float)
        v = np.asarray(values, float)
        if H.ndim != 1 or H.shape != v.shape or H.size < 3:
            raise ValueError("B-H data needs at least three (H, B) points of equal length.")
        if quantity not in ("B", "J"):
            raise ValueError("B-H quantity must be 'B' or 'J'.")
        if np.any(H <= 0) or np.any(v <= 0):
            raise ValueError("B-H data must be positive (the origin is added automatically).")
        if np.any(np.diff(H) <= 0) or np.any(np.diff(v) <= 0):
            raise ValueError("B-H data must be strictly increasing in both H and B.")

        J = v - MU0 * H if quantity == "B" else v
        if np.any(np.diff(J) < -1e-9):
            raise ValueError("Polarization J = B - mu0 H decreases: B-H data is not physical.")

        # Approach-to-saturation extension.
        Hn, Jn = H[-1], J[-1]
        if Js is None:  # from the slope of the last segment
            Js = Jn + (J[-1] - J[-2]) / (H[-1] - H[-2]) * Hn
        if Js <= Jn:
            raise ValueError(f"Saturation polarization Js = {Js:.3f} T must exceed the last data J = {Jn:.3f} T.")
        H_end = max(_SAT_END_MU0H_T / MU0, 3 * Hn)
        Hx = np.geomspace(1.5 * Hn, H_end, _SAT_KNOTS)
        Jx = Js - (Js - Jn) * Hn / Hx

        self.Js = float(Js)
        self.H_data = H
        self.B_data = J + MU0 * H
        self.H_knots = np.concatenate(([0.0], H, Hx))
        self.B_knots = np.concatenate(([0.0], J + MU0 * H, Jx + MU0 * Hx))
        self._H_of_B = PchipInterpolator(self.B_knots, self.H_knots, extrapolate=False)
        self._dH_dB = self._H_of_B.derivative()
        self.B_last = float(self.B_knots[-1])
        self.H_last = float(self.H_knots[-1])
        self.mu_initial = 1.0 / float(self._dH_dB(0.0))  # absolute, H/m
        self._W_of_B = self._H_of_B.antiderivative()
        self.W_last = float(self._W_of_B(self.B_last))

    # -- core functions (vectorised, odd/even symmetric) ---------------------
    def H(self, B):
        """Field strength H(B) in A/m."""
        B = np.asarray(B, float)
        a = np.abs(B)
        out = np.where(a <= self.B_last,
                       self._H_of_B(np.minimum(a, self.B_last)),
                       self.H_last + (a - self.B_last) / MU0)
        return np.sign(B) * out

    def dH_dB(self, B):
        """Differential reluctivity dH/dB (even in B)."""
        a = np.abs(np.asarray(B, float))
        return np.where(a <= self.B_last, self._dH_dB(np.minimum(a, self.B_last)), 1.0 / MU0)

    def w(self, B):
        """Stored magnetic energy density w(B) = integral_0^|B| H db in J/m3 (even, convex).

        The nonlinear MEC solver (WP13) uses it as the merit function of its line search."""
        a = np.abs(np.asarray(B, float))
        d = np.maximum(a - self.B_last, 0.0)
        inside = self._W_of_B(np.minimum(a, self.B_last))
        return np.where(a <= self.B_last, inside, self.W_last + self.H_last * d + d * d / (2 * MU0))

    def mu(self, B):
        """Absolute permeability mu = B / H(B) in H/m (even; mu(0) = initial permeability)."""
        a = np.abs(np.asarray(B, float))
        small = a < 1e-9
        safe = np.where(small, 1.0, a)
        return np.where(small, self.mu_initial, safe / np.where(small, 1.0, self.H(safe)))

    def mu_r(self, B):
        return self.mu(B) / MU0

    def dmu_dB(self, B):
        """d mu / d B = (H - B H'(B)) / H^2 (odd in B; zero at B = 0)."""
        B = np.asarray(B, float)
        a = np.abs(B)
        small = a < 1e-9
        safe = np.where(small, 1.0, a)
        h = self.H(safe)
        d = (h - safe * self.dH_dB(safe)) / h ** 2
        return np.where(small, 0.0, np.sign(B) * d)

    def nu(self, B):
        """Reluctivity nu = 1 / mu = H / B in m/H."""
        return 1.0 / self.mu(B)

    def dnu_dB(self, B):
        """d nu / d B = -mu'(B) / mu^2."""
        return -self.dmu_dB(B) / self.mu(B) ** 2

    def B(self, H):
        """Inverse curve B(H) (Newton on H(B); used for plots and checks)."""
        H = np.asarray(H, float)
        a = np.abs(H)
        b = np.interp(a, self.H_knots, self.B_knots)  # start on the knot polyline
        beyond = a > self.H_last
        b = np.where(beyond, self.B_last + MU0 * (a - self.H_last), b)
        for _ in range(50):
            r = self.H(b) - a
            step = r / self.dH_dB(b)
            b = np.clip(b - step, 0.0, None)
            if np.all(np.abs(step) <= 1e-12 * np.maximum(b, 1e-6)):
                break
        return np.sign(H) * b


# ---------------------------------------------------------------------------
# Iron loss
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LossCoefficients:
    """p = kh f B^(a + b B) + kc f^2 B^2 + ke f^1.5 B^1.5   [W/kg]."""

    kh: float
    a: float
    b: float
    kc: float
    ke: float
    f_max_fit_Hz: float
    max_rel_error: float      # over the points used for the fit
    rms_rel_error: float
    n_points: int

    def p(self, f, B):
        f = np.asarray(f, float)
        B = np.abs(np.asarray(B, float))
        return (self.kh * f * B ** (self.a + self.b * B)
                + self.kc * f ** 2 * B ** 2 + self.ke * f ** 1.5 * B ** 1.5)

    def components(self, f, B) -> dict:
        f = np.asarray(f, float)
        B = np.abs(np.asarray(B, float))
        return {"hysteresis": self.kh * f * B ** (self.a + self.b * B),
                "eddy": self.kc * f ** 2 * B ** 2,
                "excess": self.ke * f ** 1.5 * B ** 1.5}


def loss_points(table: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Flatten a datasheet loss table into (f, B, p) arrays, dropping nulls."""
    f_list, B_list, P = table["f_Hz"], table["B_T"], table["p_W_per_kg"]
    if len(P) != len(B_list) or any(len(row) != len(f_list) for row in P):
        raise ValueError("Loss table shape does not match its f_Hz and B_T axes.")
    f, B, p = [], [], []
    for Bi, row in zip(B_list, P):
        for fj, pij in zip(f_list, row):
            if pij is not None:
                if pij <= 0:
                    raise ValueError("Loss values must be positive.")
                f.append(fj), B.append(Bi), p.append(pij)
    return np.array(f, float), np.array(B, float), np.array(p, float)


def classical_eddy_coefficient(thickness_m: float, resistivity_ohm_m: float, density_kg_m3: float) -> float:
    """kc = pi^2 d^2 / (6 rho_e rho_m), classical lamination eddy-current loss (W/kg per Hz^2 T^2)."""
    return np.pi ** 2 * thickness_m ** 2 / (6 * resistivity_ohm_m * density_kg_m3)


def fit_loss(f, B, p, *, f_max: float = 1000.0, B_min: float = 0.2,
             min_resolution: float = 0.02) -> LossCoefficients:
    """Fit the modified Bertotti model to loss points.

    Points are used when f <= f_max, B >= B_min and the datasheet rounding
    (half a unit in the last printed digit, estimated from the value) is at
    most ``min_resolution`` of the value; very small rounded values carry no
    useful information about the curve shape.
    """
    f, B, p = (np.asarray(x, float) for x in (f, B, p))
    keep = (f <= f_max) & (B >= B_min) & (_rounding(p) / p <= min_resolution)
    if keep.sum() < 6:
        raise ValueError("Too few usable loss points to fit (need at least 6).")
    f, B, p = f[keep], B[keep], p[keep]

    def model(x):
        lkh, a, b, lkc, lke = x
        return (np.exp(lkh) * f * B ** (a + b * B) + np.exp(lkc) * f ** 2 * B ** 2
                + np.exp(lke) * f ** 1.5 * B ** 1.5)

    def resid(x):
        return np.log(model(x) / p)

    # Start: hysteresis from the lowest frequency, small eddy and excess.
    x0 = np.array([np.log(0.02), 1.8, 0.1, np.log(5e-5), np.log(1e-4)])
    lb = [np.log(1e-6), 1.0, -0.5, np.log(1e-9), np.log(1e-9)]
    ub = [np.log(1.0), 3.0, 1.5, np.log(1e-2), np.log(1e-1)]
    sol = least_squares(resid, x0, bounds=(lb, ub), method="trf", x_scale="jac",
                        xtol=1e-12, ftol=1e-12, max_nfev=5000)
    rel = model(sol.x) / p - 1
    lkh, a, b, lkc, lke = sol.x
    return LossCoefficients(kh=float(np.exp(lkh)), a=float(a), b=float(b), kc=float(np.exp(lkc)),
                            ke=float(np.exp(lke)), f_max_fit_Hz=float(f_max),
                            max_rel_error=float(np.max(np.abs(rel))),
                            rms_rel_error=float(np.sqrt(np.mean(rel ** 2))), n_points=int(keep.sum()))


def _rounding(p: np.ndarray) -> np.ndarray:
    """Half a unit in the last significant digit, assuming 3 significant figures
    or 2 decimals, whichever is coarser (typical datasheet printing)."""
    sig3 = 0.5 * 10.0 ** (np.floor(np.log10(p)) - 2)
    return np.maximum(sig3, 0.005)


class LossModel:
    """Variable-coefficient Bertotti loss model fitted row by row to a loss table."""

    def __init__(self, f, B, p, *, max_rounding: float = 0.05):
        f, B, p = (np.asarray(x, float) for x in (f, B, p))
        use = _rounding(p) / p <= max_rounding
        rows = sorted(set(B[use]))
        if len(rows) < 2:
            raise ValueError("Loss table needs at least two usable flux-density rows.")
        kh, c, e, full = [], [], [], []
        for b in rows:
            i = use & (B == b)
            fi, pi = f[i], p[i]
            A = np.column_stack([fi, fi ** 2 * b ** 2, fi ** 1.5 * b ** 1.5]) / pi[:, None]
            if i.sum() >= 3 and fi.min() <= 200.0:  # need a low-f point to pin hysteresis
                x, _ = nnls(A, np.ones(i.sum()))
                full.append(True)
            else:
                x = np.array([np.nan, np.nan, np.nan])
                full.append(False)
            kh.append(x[0]), c.append(x[1]), e.append(x[2])
        rows, kh, c, e, full = map(np.array, (rows, kh, c, e, full))
        if not full.any():
            raise ValueError("No loss-table row has three or more usable frequencies.")
        # Rows with too few frequencies: nearest full row's eddy/excess, fit kh only.
        fr = np.where(full)[0]
        for k in np.where(~full)[0]:
            j = fr[np.argmin(np.abs(fr - k))]
            c[k], e[k] = c[j], e[j]
            i = use & (B == rows[k])
            fi, pi = f[i], p[i]
            rest = c[k] * fi ** 2 * rows[k] ** 2 + e[k] * fi ** 1.5 * rows[k] ** 1.5
            w = 1 / pi
            kh[k] = max(np.sum(w ** 2 * fi * (pi - rest)) / np.sum(w ** 2 * fi ** 2), 1e-12)
        kh = np.maximum(kh, 1e-12)
        self.B_rows, self.kh_rows, self.c_rows, self.e_rows, self.full_rows = rows, kh, c, e, full
        self._lkh = PchipInterpolator(np.log(rows), np.log(kh), extrapolate=False)
        lb, lk = np.log(rows), np.log(kh)
        self._slope_lo = (lk[1] - lk[0]) / (lb[1] - lb[0])
        self._slope_hi = (lk[-1] - lk[-2]) / (lb[-1] - lb[-2])
        rel = self.p(f[use], B[use]) / p[use] - 1
        self.max_rel_error = float(np.max(np.abs(rel)))
        self.rms_rel_error = float(np.sqrt(np.mean(rel ** 2)))
        self.n_points = int(use.sum())

    def _kh(self, B):
        lb = np.log(np.maximum(B, 1e-6))
        b0, b1 = np.log(self.B_rows[0]), np.log(self.B_rows[-1])
        inside = self._lkh(np.clip(lb, b0, b1))
        lo = np.log(self.kh_rows[0]) + self._slope_lo * (lb - b0)
        hi = np.log(self.kh_rows[-1]) + self._slope_hi * (lb - b1)
        return np.exp(np.where(lb < b0, lo, np.where(lb > b1, hi, inside)))

    def coefficients(self, B) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """(kh, kc, ke) at flux density B, so that p = kh f + kc f^2 + ke f^1.5."""
        B = np.abs(np.asarray(B, float))
        c = np.interp(B, self.B_rows, self.c_rows)
        e = np.interp(B, self.B_rows, self.e_rows)
        return self._kh(B), c * B ** 2, e * B ** 1.5

    def p(self, f, B):
        f = np.asarray(f, float)
        kh, kc, ke = self.coefficients(B)
        return np.where(np.abs(np.asarray(B, float)) > 0, kh * f + kc * f ** 2 + ke * f ** 1.5, 0.0)

    def components(self, f, B) -> dict:
        f = np.asarray(f, float)
        kh, kc, ke = self.coefficients(B)
        return {"hysteresis": kh * f, "eddy": kc * f ** 2, "excess": ke * f ** 1.5}


# ---------------------------------------------------------------------------
# Steel grade
# ---------------------------------------------------------------------------

@dataclass
class Steel:
    name: str
    description: str
    thickness_mm: float
    density_kg_m3: float
    resistivity_ohm_m: float
    bh_data: dict
    loss_table: dict
    Js_T: float | None = None
    source: str = ""
    status: str = ""
    alias_of: str | None = field(default=None, compare=False)

    @cached_property
    def bh(self) -> BHCurve:
        d = self.bh_data
        return BHCurve(d["H_A_per_m"], d["values_T"], d.get("quantity", "B"), self.Js_T)

    @cached_property
    def loss(self) -> LossModel:
        """Variable-coefficient Bertotti model (used for loss calculation)."""
        return LossModel(*loss_points(self.loss_table))

    @cached_property
    def loss_global(self) -> LossCoefficients:
        """Single-formula modified Bertotti fit (summary / comparison only)."""
        return fit_loss(*loss_points(self.loss_table))

    @property
    def kc_classical(self) -> float:
        return classical_eddy_coefficient(self.thickness_mm * 1e-3, self.resistivity_ohm_m, self.density_kg_m3)

    def loss_density(self, f, B):
        """Specific iron loss in W/kg for sinusoidal flux of peak B at frequency f."""
        return self.loss.p(f, B)

    # Convenience pass-throughs used by the MEC.
    def H(self, B):
        return self.bh.H(B)

    def mu(self, B):
        return self.bh.mu(B)

    def dmu_dB(self, B):
        return self.bh.dmu_dB(B)
