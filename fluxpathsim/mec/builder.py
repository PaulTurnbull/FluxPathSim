"""MEC network builder (WP10: stator part, air gap, flux linkage).

The machine network is a **stator part** plus a **rotor part** joined through the
air gap (D31). Both cover the smallest repeating sector (D4: ``Ns`` slots, with
periodic or anti-periodic boundaries); flux linkages are scaled to the whole
machine.

Stator part (per tooth j of the sector; tooth j is centred at phi_j = j tau)
---------------------------------------------------------------------------
Nodes ``s.T{j}`` (tooth face at the bore), ``s.M{j}`` (tip / body junction),
``s.Y{j}`` (tooth root on the yoke). Branches, flux positive radially outward:

* tip ``T -> M`` and body ``M -> Y`` (WP04 regions; the body carries the coil MMF
  F_j = sum_m N[m, j] i_m, N = tooth turns from WP08);
* yoke segment ``Y{j} -> Y{j+1}`` (centred on slot j);
* slot leakage across slot j: winding + wedge region between ``M{j}`` and
  ``M{j+1}``, opening between ``T{j}`` and ``T{j+1}``. Permeance coefficients are
  the exact energy integrals over the D5 slot profile:
  lambda_w = int (A(y) / A)^2 / b(y) dy over the winding region (conductors
  uniformly spread; 1/3 h/b for a rectangle), lambda_wedge = int dy / b(y),
  lambda_o = hto / bso.

The sector's last node of each ring is the boundary image of the first
(anti-periodic sectors flip sign).

Air gap
-------
Each tooth owns a window of one slot pitch of bore arc, centred on the tooth;
the windows tile the bore and see the Carter-corrected gap g kc (spec §2.1).
Surface magnets (WP36): the rotor surface nodes are on the magnets, so the gap
is g + sleeve and the branch length kc (g + ts + hm / mu_r) - hm / mu_r: the
Carter coefficient for the whole magnetic gap, less the magnet's own reluctance
(a rotor branch).
The gap permeance between tooth j and a rotor surface segment is
mu0 L r_g overlap / (g kc), r_g = (Dsi - g) / 2, using the angular overlap of the
window with the segment rotated by the rotor angle. Overlaps across the sector
boundary connect to the segment's periodic image (with the anti-periodic sign).
Only positive overlaps make branches, so no gap reluctance is unbounded (D38).

Rotor part interface (D31)
--------------------------
:class:`RotorPart`: a :class:`~fluxpathsim.mec.network.Network` whose surface is
tiled by named nodes with angular spans (rotor frame, pole 0 centred on +y)
over one sector angle, plus its own boundary links. WP10 provides a smooth
iron rotor (analytic tests) and a two-level salient test rotor; WP11 / WP12 add
the bar and V rotors.

Flux linkage and Park transform
-------------------------------
lambda_m = (Q / Ns) sum_j N[m, j] Phi_body_j + L_end i_m (end-winding leakage,
WP08). Phase B / C axes lie 120 / 240 electrical degrees ahead of A in the
direction of increasing angle. Electrical angle theta_e = p (theta_r - phi_A),
phi_A = phase A magnetic axis, so the rotor d-axis (pole 0) lines up with phase
A at theta_e = 0. Amplitude-invariant transform:
i_m = i_d cos(theta_e - m 2pi/3) - i_q sin(theta_e - m 2pi/3).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from fluxpathsim.mec.network import MU0, Network, Solution

TWO_PI_3 = 2 * math.pi / 3


# ---------------------------------------------------------------------------
# Slot leakage permeance coefficients
# ---------------------------------------------------------------------------

def slot_leakage_coefficients(slot, n: int = 2001, stack: tuple | None = None) -> dict:
    """Permeance coefficients (dimensionless, x mu0 L) of the D5 slot: winding region, wedge, opening.
    ``stack`` = (y0, y1): bar windings (D108), the current flows uniformly between heights y0 and y1 above the slot
    bottom (the bar stack); above it the full slot current is enclosed, below it none."""
    (xw, yw), (xb, yb) = slot.wedge_corner, slot.bottom_corner
    y = np.linspace(0.0, yb - yw, n)                          # height above the slot bottom
    b = 2 * (xb + (xw - xb) * y / (yb - yw))                  # width (linear between bottom and wedge top)
    if stack is not None:
        y0, y1 = stack
        frac = np.clip((y - y0) / (y1 - y0), 0.0, 1.0)        # share of the slot current below height y
        lam_w = float(np.trapezoid(frac ** 2 / b, y))
    else:
        # winding area below height y (from the bottom), trapezoid
        A_y = (2 * xb + b) / 2 * y
        lam_w = float(np.trapezoid((A_y / A_y[-1]) ** 2 / b, y))
    b1, b2 = slot.opening_width, 2 * xw
    h_wedge = slot.h_wedge
    lam_wedge = 0.0 if h_wedge <= 0 else (h_wedge / b1 if abs(b2 - b1) < 1e-12 else
                                          h_wedge * math.log(b2 / b1) / (b2 - b1))
    # opening: from the bore to the tip level at the opening width (mean height = area / width)
    h_open = slot.area_opening / slot.opening_width
    lam_o = h_open / slot.opening_width
    return {"winding": lam_w, "wedge": lam_wedge, "opening": lam_o}


# ---------------------------------------------------------------------------
# Parts
# ---------------------------------------------------------------------------

@dataclass
class RotorPart:
    net: Network
    surface: list                   # [(node, phi_start, phi_end)] rotor frame, tiling one sector angle
    sector_angle: float
    antiperiodic: bool
    name: str = "rotor"
    info: dict = field(default_factory=dict)


@dataclass
class StatorPart:
    net: Network
    Ns: int                         # teeth in the sector
    Q: int
    tau: float                      # slot pitch angle
    r_gap_m: float
    P_per_rad: float                # gap permeance per radian of window overlap (H/rad)
    N: np.ndarray                   # (3, Ns) tooth turns of the sector
    N_full: np.ndarray              # (3, Q)
    p: int
    phi_A: float                    # phase A magnetic axis (mechanical, rad)
    L_end_H: float
    antiperiodic: bool
    sector_angle: float
    leakage: dict
    info: dict = field(default_factory=dict)

    @property
    def multiplier(self) -> float:
        return self.Q / self.Ns


def _boundary(net: Network, ring: str, Ns: int, anti: bool) -> None:
    net.periodic(f"{ring}{Ns}", f"{ring}0", anti=anti)


def build_stator_part(design, mu_r_iron: float | None = None, slot_leakage: bool = True,
                      end_leakage: bool = True, full_machine: bool = False, saturable: bool = False,
                      bh=None) -> StatorPart:
    """Stator part for a design. Linear (default): iron mu_r constant, default the steel's mu_r at 1.0 T.
    ``saturable`` (WP14): tooth tips, bodies and yoke segments follow the steel's B-H curve (or ``bh``);
    mu_r_iron then only sets the starting point of the nonlinear solve.
    ``full_machine`` models all Q slots (periodic ring) instead of the smallest sector (for tests)."""
    from fluxpathsim import materials
    from fluxpathsim.model import derived

    der = derived(design)
    if der.stator is None or der.winding is None:
        raise ValueError("Stator geometry or winding is invalid; see check().")
    geo, wres, s = der.stator, der.winding, design.stator
    sec = der.sector
    Q = s.Q
    Ns = Q if full_machine else sec.slots
    anti = False if full_machine else sec.antiperiodic
    tau = 2 * math.pi / Q
    L = s.L_mm * 1e-3
    kst = design.materials.kst
    steel_bh = materials.library().steel(design.materials.steel).bh
    if mu_r_iron is None:
        mu_r_iron = float(steel_bh.mu_r(1.0))
    curve = (bh if bh is not None else steel_bh) if saturable else None

    net = Network("stator")
    iron = lambda reg: dict(length_m=reg.length_mm * 1e-3, area_m2=reg.width_mm * 1e-3 * L * kst, mu_r=mu_r_iron,
                            bh=curve)
    segs = geo.body_segments                     # tapered teeth (bar slots, D108): series segments, tip end first
    for j in range(Ns):
        net.reluctance(f"s.T{j}", f"s.M{j}", name=f"tip{j}", key=f"stator.tooth_tip[{j}]", **iron(geo.tooth_tip))
        if segs:
            nodes = [f"s.M{j}"] + [f"s.B{j}_{i}" for i in range(1, len(segs))] + [f"s.Y{j}"]
            for i, reg in enumerate(segs):                # the first segment keeps the name body{j} (coil MMF)
                net.reluctance(nodes[i], nodes[i + 1], name=f"body{j}" if i == 0 else f"body{j}_{i}",
                               key=f"stator.tooth_body[{j}]", **iron(reg))
        else:
            net.reluctance(f"s.M{j}", f"s.Y{j}", name=f"body{j}", key=f"stator.tooth_body[{j}]",
                           **iron(geo.tooth_body))
        net.reluctance(f"s.Y{j}", f"s.Y{j + 1}", name=f"yoke{j}", key=f"stator.yoke[{j}]", **iron(geo.yoke))
    bars = getattr(wres, "bars", None)
    lam = slot_leakage_coefficients(geo.slot, stack=None if bars is None else
                                    (bars.liner_mm, bars.liner_mm + bars.n_bars * bars.pitch_mm))
    if slot_leakage:
        P_in = MU0 * L * (lam["winding"] + lam["wedge"])
        P_o = MU0 * L * lam["opening"]
        for j in range(Ns):
            net.reluctance(f"s.M{j}", f"s.M{j + 1}", 1 / P_in, name=f"slot{j}", key=f"stator.slot[{j}]")
            net.reluctance(f"s.T{j}", f"s.T{j + 1}", 1 / P_o, name=f"open{j}", key=f"stator.slot[{j}]")
        for ring in ("s.M", "s.T"):
            _boundary(net, ring, Ns, anti)
    _boundary(net, "s.Y", Ns, anti)

    xy = {}
    for j in range(Ns + 1):
        ph = j * tau
        for name, rad in (("T", geo.inputs.Ri), ("M", geo.inputs.Ri + geo.tooth_tip.length_mm),
                          ("Y", geo.r_yoke_mean_mm)):
            xy[f"s.{name}{j}"] = (rad * 1e-3 * math.sin(ph), rad * 1e-3 * math.cos(ph))
        r_b = geo.inputs.Ri + geo.tooth_tip.length_mm
        for i, reg in enumerate(segs[:-1], start=1):
            r_b += reg.length_mm
            xy[f"s.B{j}_{i}"] = (r_b * 1e-3 * math.sin(ph), r_b * 1e-3 * math.cos(ph))
    r_g = (s.Dsi_mm - s.g_mm) / 2 * 1e-3
    g_e = s.g_mm * 1e-3 * der.carter
    if design.rotor.topology == "SPM":          # WP36: gap to the magnet surface, Carter for g + ts + hm / mu_r
        from fluxpathsim.model import _magnet_state, spm_gap_mm
        mag = _magnet_state(design)
        g_air = s.g_mm + design.rotor.sleeve_mm
        r_g = (s.Dsi_mm / 2 - g_air / 2) * 1e-3
        g_e = spm_gap_mm(design, mag.mu_r if mag is not None else 1.05, der.carter)[1] * 1e-3
    N_full = wres.tooth_turns
    p = design.winding.poles // 2
    phi = tau * np.arange(Q)
    phi_A = float(np.angle(np.sum(N_full[0] * np.exp(1j * p * phi)))) / p
    return StatorPart(net=net, Ns=Ns, Q=Q, tau=tau, r_gap_m=r_g, P_per_rad=MU0 * L * r_g / g_e,
                      N=N_full[:, :Ns], N_full=N_full, p=p, phi_A=phi_A,
                      L_end_H=wres.L_end_H if end_leakage else 0.0, antiperiodic=anti,
                      sector_angle=Ns * tau, leakage=lam,
                      info={"mu_r_iron": mu_r_iron, "carter": der.carter, "g_eff_m": g_e, "L_m": L, "xy": xy,
                            "saturable": saturable})


def smooth_rotor_part(sp: StatorPart, n_seg: int | None = None, R_tan: float = 1e-3) -> RotorPart:
    """Smooth iron rotor surface (analytic tests): segments joined by tiny tangential reluctances."""
    n = n_seg or 4 * sp.Ns
    net = Network("smooth rotor")
    width = sp.sector_angle / n
    surface = []
    for k in range(n):
        net.reluctance(f"S{k}", f"S{k + 1}", R_tan, name=f"tan{k}")
        surface.append((f"S{k}", -sp.tau / 2 + k * width, -sp.tau / 2 + (k + 1) * width))
    net.periodic(f"S{n}", "S0", anti=sp.antiperiodic)
    return RotorPart(net, surface, sp.sector_angle, sp.antiperiodic, "smooth")


def salient_test_rotor_part(sp: StatorPart, n_per_pole: int = 8, R_low: float = 1e3, R_high: float = 5e6) -> RotorPart:
    """Two-level salient rotor for tests: surface segments reach a back-iron ring through a low
    reluctance near each pole's d-axis and a high one near the q-axis (pattern repeats every pole)."""
    p = sp.p
    pitch = math.pi / p
    n = int(round(sp.sector_angle / pitch)) * n_per_pole
    width = sp.sector_angle / n
    net = Network("salient test rotor")
    surface = []
    for k in range(n):
        a = -pitch / 2 + k * width
        c = a + width / 2
        rel = (c + pitch / 2) % pitch - pitch / 2                 # position relative to the nearest pole centre
        R = R_low if abs(rel) < pitch / 4 else R_high
        net.reluctance(f"S{k}", f"C{k}", R, name=f"rad{k}")
        net.reluctance(f"C{k}", f"C{k + 1}", 1e2, name=f"back{k}")
        surface.append((f"S{k}", a, a + width))
    net.periodic(f"C{n}", "C0", anti=sp.antiperiodic)
    return RotorPart(net, surface, sp.sector_angle, sp.antiperiodic, "salient test")


# ---------------------------------------------------------------------------
# Assembly and flux linkage
# ---------------------------------------------------------------------------

def _overlap(a0, a1, b0, b1) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def gap_branches(sp: StatorPart, rp: RotorPart, theta_r: float) -> list[tuple[int, str, int, float]]:
    """(tooth, rotor node, sector shift m, permeance) for every positive window / segment overlap."""
    if abs(rp.sector_angle - sp.sector_angle) > 1e-9:
        raise ValueError("Stator and rotor parts cover different sector angles.")
    S = sp.sector_angle
    acc: dict = {}
    for j in range(sp.Ns):
        w0, w1 = j * sp.tau - sp.tau / 2, j * sp.tau + sp.tau / 2
        for node, a, b in rp.surface:               # a node may own several spans (e.g. a q-rib's halves)
            for m in range(-2, 3):
                ov = _overlap(w0, w1, a + theta_r + m * S, b + theta_r + m * S)
                if ov > 1e-9 * sp.tau:
                    acc[(j, node, m)] = acc.get((j, node, m), 0.0) + sp.P_per_rad * ov
    return [(j, node, m, P) for (j, node, m), P in acc.items()]


def assemble(sp: StatorPart, rp: RotorPart, theta_r: float, i_abc) -> Network:
    """Full linear network for rotor angle theta_r (mechanical, rad) and phase currents (A)."""
    net = Network("machine")
    net.include(sp.net)
    net.include(rp.net, prefix="r.")
    F = sp.N.T @ np.asarray(i_abc, float)                          # tooth MMF (A)
    for j in range(sp.Ns):
        net.branch(f"body{j}").Fs = float(F[j])
    images = set()
    for j, node, m, P in gap_branches(sp, rp, theta_r):
        target = f"r.{node}"
        if sp.antiperiodic and m % 2:
            img = f"{target}~"
            if img not in images:
                net.periodic(img, target, anti=True)
                images.add(img)
            target = img
        net.reluctance(f"s.T{j}", target, 1 / P, name=f"gap{j}_{node}_{m}", key=f"gap[{j}]")
    return net


@dataclass(frozen=True)
class FluxLinkage:
    theta_r: float
    theta_e: float
    i_dq: tuple
    i_abc: np.ndarray
    lambda_abc: np.ndarray
    lambda_d: float
    lambda_q: float
    solution: Solution


def park_currents(i_d: float, i_q: float, theta_e: float) -> np.ndarray:
    return np.array([i_d * math.cos(theta_e - m * TWO_PI_3) - i_q * math.sin(theta_e - m * TWO_PI_3)
                     for m in range(3)])


def park(x_abc, theta_e: float) -> tuple[float, float]:
    c = [math.cos(theta_e - m * TWO_PI_3) for m in range(3)]
    s = [math.sin(theta_e - m * TWO_PI_3) for m in range(3)]
    return 2 / 3 * float(np.dot(c, x_abc)), -2 / 3 * float(np.dot(s, x_abc))


def flux_linkage(sp: StatorPart, rp: RotorPart, theta_r: float, i_d: float, i_q: float,
                 method: str = "mesh", **solve_kw) -> FluxLinkage:
    """Phase and dq flux linkage at rotor angle theta_r and dq currents. Saturable parts are solved with the
    nonlinear mesh solver (WP13); ``solve_kw`` (tol, guess, ...) go to it."""
    theta_e = sp.p * (theta_r - sp.phi_A)
    i_abc = park_currents(i_d, i_q, theta_e)
    sol = assemble(sp, rp, theta_r, i_abc).solve(method, **solve_kw)
    phi_body = np.array([sol.flux(f"body{j}") for j in range(sp.Ns)])
    lam = sp.multiplier * (sp.N @ phi_body) + sp.L_end_H * i_abc
    ld, lq = park(lam, theta_e)
    return FluxLinkage(theta_r, theta_e, (i_d, i_q), i_abc, lam, ld, lq, sol)


def winding_function_inductance(sp: StatorPart) -> float:
    """Independent reference (no network): d-axis air-gap inductance of the staircase winding function
    with infinitely permeable iron and a smooth rotor, L_d = (2/3) sum_j P_t F_j^2 per unit i_d
    (energy: W = (3/4) L_d i_d^2 = 1/2 sum_j P_t F_j^2), over all Q teeth."""
    P_t = sp.P_per_rad * sp.tau
    F = sp.N_full.T @ park_currents(1.0, 0.0, 0.0)
    F = F - F.mean()
    return 2 / 3 * P_t * float(np.sum(F ** 2))


# ---------------------------------------------------------------------------
# Linear machine parameters
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class LinearParameters:
    psi_m: float                 # magnet flux linkage, lambda_d at i = 0 (Wb)
    Ld: float                    # (lambda_d(i_d) - psi_m) / i_d at i_q = 0 (H)
    Lq: float                    # lambda_q(i_q) / i_q at i_d = 0 (H)
    Ldq: float                   # lambda_d(i_q) / i_q (cross term; 0 for a symmetric rotor position)
    positions: tuple             # rotor angles used (mechanical, rad)
    per_position: tuple          # (psi_m, Ld, Lq) at each position

    @property
    def saliency(self) -> float:
        return self.Lq / self.Ld

    @property
    def characteristic_current_A(self) -> float:
        return self.psi_m / self.Ld


def linear_parameters(sp: StatorPart, rp: RotorPart, n_theta: int = 3, i_test: float = 1.0,
                      method: str = "mesh") -> LinearParameters:
    """psi_m, Ld, Lq of the linear network, averaged over n_theta rotor positions spread over one slot pitch
    from the d-axis-aligned position (spec §2.3). Linear: the result does not depend on i_test."""
    rows, pos = [], []
    for k in range(n_theta):
        th = sp.phi_A + k * sp.tau / n_theta
        f0 = flux_linkage(sp, rp, th, 0.0, 0.0, method)
        fd = flux_linkage(sp, rp, th, -i_test, 0.0, method)
        fq = flux_linkage(sp, rp, th, 0.0, i_test, method)
        rows.append((f0.lambda_d, (fd.lambda_d - f0.lambda_d) / -i_test, (fq.lambda_q - f0.lambda_q) / i_test,
                     (fq.lambda_d - f0.lambda_d) / i_test))
        pos.append(th)
    a = np.array(rows)
    return LinearParameters(float(a[:, 0].mean()), float(a[:, 1].mean()), float(a[:, 2].mean()),
                            float(a[:, 3].mean()), tuple(pos), tuple(map(tuple, a[:, :3])))
