"""MEC solvers.

Linear (WP09): the same network solved two ways, which must agree.

* **Nodal** (node potentials psi): (A_R P A_R^T) psi = -A_R P Fs - A_F Phi_s,
  P = 1/R, with one reference node per connected part that has no anti-periodic
  loop.
* **Mesh** (loop fluxes): phi = B^T phi_L; fundamental loops from the spanning
  tree; flux-source branches are co-tree links with known loop flux;
  (B_u R B_u^T) phi_u = B_u (Fs - R B_f^T Phi_f).

Nonlinear (WP13): Newton-Raphson with analytic Jacobian on the **mesh (loop-flux)
formulation** (decision D38, CP3; spec §2.4 deviation). Each iron branch's
reluctance is then a smooth, monotone function of its own flux (H(B), which the
materials library provides with its derivative), and the iteration stays well
behaved in saturation where the nodal form becomes stiff.

Credit: Roy Schultz (Ford, GE) identified in the mid-1990s that nodal MEC
formulations become stiff near saturation and can fail to converge, and that a
flux-based formulation avoids this; his observations, shared with Paul Turnbull
at the time, predate the published comparisons (Derbas, Williams, Koenig and
Pekarek, IEEE Trans. Energy Conversion 24(2), 2009; Bash, Williams and Pekarek,
ibid. 25(2), 2010). The nodal linear solver is kept for cross-checks.
"""

from __future__ import annotations

import numpy as np
import scipy.sparse as sp
import scipy.sparse.linalg as spla

from fluxpathsim.mec.network import Network, Solution


def _vectors(net: Network):
    R = np.array([br.R if br.kind == "reluctance" else 0.0 for br in net.branches])
    Fs = np.array([br.Fs if br.kind == "reluctance" else 0.0 for br in net.branches])
    Phi = np.array([br.Phi if br.kind == "flux_source" else 0.0 for br in net.branches])
    is_src = np.array([br.kind == "flux_source" for br in net.branches])
    return R, Fs, Phi, is_src


def _finish(net: Network, method: str, phi: np.ndarray, psi_canon: np.ndarray, info: dict,
            Fphi: np.ndarray | None = None) -> Solution:
    """Package a solution. Fphi = the branch law's MMF (R phi, or l H(phi/A) for saturable branches)."""
    t = net.topology()
    drop = t.A.T @ psi_canon
    psi = {}
    for n in net.nodes:
        c, s = t.alias[n]
        psi[n] = s * float(psi_canon[t.index[c]])
    kcl = t.A @ phi
    scale = max(np.max(np.abs(phi)), 1e-300)
    R, Fs, _, is_src = _vectors(net)
    if Fphi is None:
        Fphi = R * phi
    kvl = t.loops[:, ~is_src] @ (Fphi - Fs)[~is_src] if len(t.loops) else np.zeros(0)
    # loops of flux-source links contain the (free) source drop: only reluctance-only loops are checked
    loop_ok = ~np.any(np.abs(t.loops[:, is_src]) > 0, axis=1) if len(t.loops) else np.zeros(0, bool)
    dscale = max(np.max(np.abs(drop)), np.max(np.abs(Fs)), 1e-300)
    return Solution(net, method, phi, drop, psi, float(np.max(np.abs(kcl)) / scale),
                    float(np.max(np.abs(kvl[loop_ok]), initial=0.0) / dscale), info)


def solve_nodal(net: Network) -> Solution:
    t = net.topology()
    R, Fs, Phi, is_src = _vectors(net)
    nN = len(t.nodes)
    keep = np.array([r for r in range(nN) if r not in set(t.reference)], dtype=int)
    P = np.where(is_src, 0.0, 1.0 / np.where(R > 0, R, 1.0))
    Ar = t.A[keep]
    K = (Ar @ sp.diags(P) @ Ar.T).tocsc()
    rhs = -(Ar @ (P * Fs)) - (Ar @ Phi)
    psi = np.zeros(nN)
    if len(keep):
        psi[keep] = spla.spsolve(K, rhs) if K.shape[0] > 1 else rhs / K.toarray()[0, 0]
    drop = t.A.T @ psi
    phi = np.where(is_src, Phi, P * (drop + Fs))
    return _finish(net, "nodal", phi, psi, {"unknowns": len(keep)})


def solve_mesh(net: Network) -> Solution:
    t = net.topology()
    R, Fs, Phi, is_src = _vectors(net)
    B = t.loops
    nB = len(net.branches)
    link_src = is_src[t.cotree] if len(t.cotree) else np.zeros(0, bool)
    Bu, Bf = B[~link_src], B[link_src]
    phi_f = Phi[t.cotree[link_src]] if link_src.any() else np.zeros(0)
    phi = Bf.T @ phi_f if len(phi_f) else np.zeros(nB)
    if len(Bu):
        Bus = sp.csr_matrix(Bu)
        K = (Bus @ sp.diags(R) @ Bus.T).tocsc()
        rhs = Bus @ (Fs - R * phi)
        phi_u = spla.spsolve(K, rhs) if K.shape[0] > 1 else rhs / K.toarray()[0, 0]
        phi = phi + Bu.T @ np.atleast_1d(phi_u)
    # potentials: integrate drops along the tree (A_T^T psi_red = drop_T)
    drop = np.where(is_src, 0.0, R * phi - Fs)
    nN = len(t.nodes)
    keep = np.array([r for r in range(nN) if r not in set(t.reference)], dtype=int)
    psi = np.zeros(nN)
    if len(keep):
        AT = t.A[keep][:, t.tree].T.tocsc()
        psi[keep] = spla.splu(AT).solve(drop[t.tree])
    return _finish(net, "mesh", phi, psi, {"unknowns": int(len(Bu))})


def _potentials(net: Network, drop: np.ndarray) -> np.ndarray:
    """Node potentials from the branch drops along the spanning tree (A_T^T psi_red = drop_T)."""
    t = net.topology()
    nN = len(t.nodes)
    keep = np.array([r for r in range(nN) if r not in set(t.reference)], dtype=int)
    psi = np.zeros(nN)
    if len(keep):
        AT = t.A[keep][:, t.tree].T.tocsc()
        psi[keep] = spla.splu(AT).solve(drop[t.tree])
    return psi


def solve_linear(net: Network, method: str = "mesh") -> Solution:
    if method == "mesh":
        return solve_mesh(net)
    if method == "nodal":
        return solve_nodal(net)
    raise ValueError("method must be 'mesh' or 'nodal'.")


# ---------------------------------------------------------------------------------------------
# Nonlinear solve (WP13, D38)
# ---------------------------------------------------------------------------------------------

class ConvergenceError(RuntimeError):
    """The nonlinear solve did not converge; ``.solution`` holds the last iterate and its diagnostics."""

    def __init__(self, message: str, solution: Solution):
        super().__init__(message)
        self.solution = solution


class _Laws:
    """Vectorised branch laws F(phi) (MMF drop the branch absorbs), dF/dphi and stored energy.

    Linear branch: F = R phi, energy R phi^2 / 2. Saturable branch: F = l H(phi / A),
    dF/dphi = (l / A) dH/dB, energy = l A w(phi / A). Branches sharing one B-H curve are evaluated together."""

    def __init__(self, net: Network):
        br = net.branches
        self.R = np.array([b.R if b.kind == "reluctance" else 0.0 for b in br])
        self.Fs = np.array([b.Fs if b.kind == "reluctance" else 0.0 for b in br])
        self.nl = np.array([b.bh is not None for b in br])
        self.l = np.array([b.length_m if b.bh is not None else 0.0 for b in br])
        self.A = np.array([b.area_m2 if b.bh is not None else 1.0 for b in br])
        groups: dict = {}
        for k, b in enumerate(br):
            if b.bh is not None:
                groups.setdefault(id(b.bh), (b.bh, []))[1].append(k)
        self.groups = [(bh, np.array(ix, dtype=int)) for bh, ix in groups.values()]
        self.has_energy = all(callable(getattr(bh, "w", None)) for bh, _ in self.groups)

    def F(self, phi):
        F = self.R * phi
        dF = self.R.copy()
        for bh, ix in self.groups:
            B = phi[ix] / self.A[ix]
            F[ix] = self.l[ix] * bh.H(B)
            dF[ix] = self.l[ix] / self.A[ix] * bh.dH_dB(B)
        return F, dF

    def energy(self, phi):
        lin = ~self.nl
        W = 0.5 * float(np.sum(self.R[lin] * phi[lin] ** 2)) - float(np.sum(self.Fs * phi))
        for bh, ix in self.groups:
            W += float(np.sum(self.l[ix] * self.A[ix] * bh.w(phi[ix] / self.A[ix])))
        return W

    def secant(self, phi):
        """Secant reluctance F / phi (the 'permeability update' of the fixed-point method)."""
        Rs = self.R.copy()
        for bh, ix in self.groups:
            B = phi[ix] / self.A[ix]
            mu = bh.mu(B) if callable(getattr(bh, "mu", None)) else np.where(
                np.abs(B) > 1e-12, B / np.where(np.abs(B) > 1e-12, bh.H(B), 1.0), 1.0 / bh.dH_dB(0.0))
            Rs[ix] = self.l[ix] / (mu * self.A[ix])
        return Rs


def _line_minimum(g, s_max: float = 1e6, iters: int = 60):
    """Root s* > 0 of the increasing function g(s) = dW/ds along a descent direction (g(0) < 0):
    bracket by doubling from s = 1, then Illinois false position. Returns (s*, evaluations)."""
    lo, glo = 0.0, g(0.0)
    hi, ghi = 1.0, g(1.0)
    n = 2
    while ghi < 0 and hi < s_max:
        lo, glo = hi, ghi
        hi *= 2.0
        ghi = g(hi)
        n += 1
    if ghi <= 0:
        return hi, n
    side = 0
    for _ in range(iters):
        s = (lo * ghi - hi * glo) / (ghi - glo)
        gs = g(s)
        n += 1
        if gs == 0 or (hi - lo) <= 1e-14 * hi:
            return s, n
        if gs < 0:
            lo, glo = s, gs
            if side == -1:
                ghi *= 0.5
            side = -1
        else:
            hi, ghi = s, gs
            if side == 1:
                glo *= 0.5
            side = 1
    return s, n


def solve_nonlinear(net: Network, *, tol: float = 1e-9, max_iter: int = 50, guess=None,
                    fallback: bool = True, algorithm: str = "newton", fp_max_iter: int = 2000,
                    raise_on_fail: bool = True) -> Solution:
    """Nonlinear MEC solve on the mesh (loop-flux) formulation (D38).

    Unknowns are the loop fluxes x of the fundamental loops whose link is not a flux source; branch
    fluxes are phi = phi_f + B_u^T x (KCL holds exactly at every iterate). The loop equations are
    r(x) = B_u (F(phi) - Fs) = 0 (KVL), the gradient of the convex stored-energy functional
    W(x) = sum_k integral F_k dphi - Fs . phi; the Jacobian B_u diag(dF/dphi) B_u^T is symmetric positive
    definite because every branch law is monotone.

    * ``algorithm="newton"`` (default): Newton-Raphson with the analytic Jacobian (l / A dH/dB per saturable
      branch) and a backtracking (Armijo) line search on W, which guarantees descent from any start,
      including deep saturation. If it has not converged after ``max_iter`` iterations and ``fallback``
      is set, the fixed-point method continues from the last iterate.
    * ``algorithm="fixed_point"``: secant-permeability iteration (solve the linear network with
      R_k = l / (mu(B_k) A)), taken as a search direction along which the convex energy is minimised
      exactly (the plain iteration oscillates where mu rises with B, the low-field part of the curve).
      Linear convergence, independent of dH/dB; kept as a fallback and as a cross-check.

    Convergence: max |r| <= tol x (largest MMF in the problem). ``guess``: a previous Solution of a network
    with the same topology, or a branch-flux vector (warm start for sweeps); default: the linear solve
    with each saturable branch at its stored R.

    Diagnostics in ``Solution.info``: converged, iterations, residual history, Newton line-search step
    cuts, fixed-point line-search evaluations,
    algorithm used ("method"), fallback used, unknowns, time_ms.
    """
    import time

    t0 = time.perf_counter()
    if algorithm not in ("newton", "fixed_point"):
        raise ValueError("algorithm must be 'newton' or 'fixed_point'.")
    t = net.topology()
    laws = _Laws(net)
    R, Fs, Phi, is_src = _vectors(net)
    Bfull = t.loops
    nB = len(net.branches)
    link_src = is_src[t.cotree] if len(t.cotree) else np.zeros(0, bool)
    Bu = sp.csr_matrix(Bfull[~link_src])
    Bf = Bfull[link_src]
    phi_f = Phi[t.cotree[link_src]] if link_src.any() else np.zeros(0)
    phi0 = Bf.T @ phi_f if len(phi_f) else np.zeros(nB)
    links_u = t.cotree[~link_src]
    nU = Bu.shape[0]

    def flux(x):
        return phi0 + Bu.T @ x

    # starting point
    if guess is None:
        if nU:
            K = (Bu @ sp.diags(R) @ Bu.T).tocsc()
            x = np.atleast_1d(spla.spsolve(K, Bu @ (Fs - R * phi0)) if nU > 1 else
                              (Bu @ (Fs - R * phi0)) / K.toarray()[0, 0])
        else:
            x = np.zeros(0)
    else:
        g = guess.phi if isinstance(guess, Solution) else np.asarray(guess, float)
        if g.shape != (nB,):
            raise ValueError("guess must be a Solution or branch-flux vector of this network's topology.")
        x = g[links_u].copy()          # loop flux of a fundamental loop = flux in its link

    phi = flux(x)
    F, dF = laws.F(phi)
    scale = max(float(np.max(np.abs(Fs), initial=0.0)), float(np.max(np.abs(F), initial=0.0)),
                float(np.max(np.abs(R * phi0), initial=0.0)), 1e-300)
    r = Bu @ (F - Fs)
    hist = [float(np.max(np.abs(r), initial=0.0)) / scale]
    cuts = evals = 0
    used = algorithm
    fell_back = False
    it = 0
    converged = hist[-1] <= tol or nU == 0

    def update_scale():
        return max(float(np.max(np.abs(Fs), initial=0.0)), float(np.max(np.abs(F), initial=0.0)), 1e-300)

    if algorithm == "newton" and not converged:
        W = laws.energy(phi) if laws.has_energy else None
        for it in range(1, max_iter + 1):
            J = (Bu @ sp.diags(dF) @ Bu.T).tocsc()
            try:
                dx = -spla.splu(J).solve(r) if nU > 1 else -r / J.toarray()[0, 0]
            except RuntimeError:                         # singular Jacobian (should not happen: SPD)
                break
            slope = float(r @ dx)                        # dW/ds at s = 0 (< 0: descent direction)
            s_, rn = 1.0, float(np.linalg.norm(r))
            while True:
                x_new = x + s_ * dx
                phi_new = flux(x_new)
                F_new, dF_new = laws.F(phi_new)
                r_new = Bu @ (F_new - Fs)
                if not np.all(np.isfinite(r_new)):
                    ok = False
                elif W is not None:
                    W_new = laws.energy(phi_new)
                    ok = W_new <= W + 1e-4 * s_ * slope + 1e-13 * max(abs(W), 1e-300) \
                        or float(np.linalg.norm(r_new)) < 0.5 * rn
                else:
                    ok = float(np.linalg.norm(r_new)) <= (1 - 1e-4 * s_) * rn
                if ok or s_ < 1e-10:
                    break
                s_ *= 0.5
                cuts += 1
            if not ok:
                break
            x, phi, F, dF, r = x_new, phi_new, F_new, dF_new, r_new
            if W is not None:
                W = laws.energy(phi)
            scale = update_scale()
            hist.append(float(np.max(np.abs(r))) / scale)
            if hist[-1] <= tol:
                converged = True
                break
        if not converged and fallback:
            used, fell_back = "fixed_point", True

    if used == "fixed_point" and not converged:
        for k in range(1, fp_max_iter + 1):
            # secant step: with K = B_u diag(F/phi) B_u^T, x_secant - x = -K^-1 r (an SPD-metric descent step)
            K = (Bu @ sp.diags(laws.secant(phi)) @ Bu.T).tocsc()
            dx = -(spla.splu(K).solve(r) if nU > 1 else r / K.toarray()[0, 0])
            s_, n_eval = _line_minimum(lambda st: float(dx @ (Bu @ (laws.F(flux(x + st * dx))[0] - Fs))))
            evals += n_eval
            phi_new = flux(x + s_ * dx)
            F_new, dF_new = laws.F(phi_new)
            r_new = Bu @ (F_new - Fs)
            W_new = None
            x, phi, F, dF, r = x + s_ * dx, phi_new, F_new, dF_new, r_new
            scale = update_scale()
            hist.append(float(np.max(np.abs(r))) / scale)
            it += 1
            if hist[-1] <= tol:
                converged = True
                break

    drop = np.where(is_src, 0.0, F - Fs)
    psi = _potentials(net, drop)
    info = {"converged": bool(converged), "iterations": int(it), "residual_history": hist,
            "line_search_cuts": int(cuts), "line_search_evaluations": int(evals), "method": used, "fallback_used": fell_back,
            "unknowns": int(nU), "saturable_branches": int(laws.nl.sum()),
            "time_ms": (time.perf_counter() - t0) * 1e3}
    sol = _finish(net, "mesh-nonlinear", phi, psi, info, Fphi=np.where(is_src, 0.0, F))
    if not converged and raise_on_fail:
        raise ConvergenceError(f"Nonlinear MEC solve did not converge ({used}, {it} iterations, "
                               f"relative residual {hist[-1]:.2e} > {tol:.0e}).", sol)
    return sol
