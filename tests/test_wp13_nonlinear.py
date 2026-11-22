"""WP13: nonlinear MEC solver on the mesh (loop-flux) formulation (D38, D48)."""

import math
import time
from pathlib import Path

import numpy as np
import pytest
from scipy.integrate import quad
from scipy.optimize import brentq

from fluxpathsim import materials
from fluxpathsim.model import MotorDesign
from fluxpathsim.mec import builder
from fluxpathsim.mec.network import MU0, Network
from fluxpathsim.mec.rotor_networks import rotor_part
from fluxpathsim.mec.solver import ConvergenceError, solve_mesh, solve_nonlinear

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
BH = materials.library().steel("M19-29G").bh
IRON_PREFIXES = ("tip", "body", "yoke", "r.cap_r", "r.cap_t", "r.rib", "r.ryoke")


class LinearCurve:
    """B-H 'curve' of constant permeability (linear-limit check)."""

    def __init__(self, mu_r):
        self.mu = MU0 * mu_r

    def H(self, B):
        return np.asarray(B, float) / self.mu

    def dH_dB(self, B):
        return np.full_like(np.asarray(B, float), 1.0 / self.mu)

    def w(self, B):
        return np.asarray(B, float) ** 2 / (2 * self.mu)


def core_gap(F, l=0.2, A=4e-4, g=0.5e-3):
    n = Network()
    n.reluctance("a", "b", length_m=l, area_m2=A, bh=BH, Fs=F, name="core")
    n.reluctance("b", "a", g / (MU0 * A), name="gap")
    return n


def cp3_circuit(F):
    """CP3 evidence circuit (D38): coil, iron core, air gap in parallel with a thin saturable bridge."""
    n = Network()
    n.reluctance("0", "1", 1e-3, Fs=F, name="coil")
    n.reluctance("1", "X", length_m=0.2, area_m2=4e-4, bh=BH, name="core")
    n.reluctance("X", "0", 0.5e-3 / (MU0 * 4e-4), name="gap")
    n.reluctance("X", "0", length_m=0.002, area_m2=1e-5, bh=BH, name="bridge")
    return n


def ten_branch(F=800.0, bh=BH):
    """10 branches: two coils, a magnet, a flux source, iron in three loops, an air gap and a leakage path."""
    n = Network()
    n.reluctance("g", "a", 1e-2, Fs=F, name="coil1")
    n.reluctance("a", "b", length_m=0.10, area_m2=2e-4, bh=bh, name="leg1")
    n.reluctance("b", "c", length_m=0.05, area_m2=1e-4, bh=bh, name="neck")
    n.reluctance("c", "g", 0.4e-3 / (MU0 * 2e-4), name="gap")
    n.reluctance("b", "d", length_m=0.08, area_m2=2e-4, bh=bh, name="leg2")
    n.magnet("d", "g", lm_m=4e-3, area_m2=2e-4, Hc_A_m=1.2 / (MU0 * 1.05), mu_r=1.05, name="magnet")
    n.reluctance("c", "d", length_m=0.002, area_m2=4e-6, bh=bh, name="bridge")
    n.reluctance("a", "g", 5e7, name="leak")
    n.reluctance("d", "e", length_m=0.06, area_m2=1.5e-4, bh=bh, Fs=-0.5 * F, name="coil2")
    n.flux_source("e", "g", 1e-5, name="src")
    return n


def saturable_motor_network(path, i_d, i_q, k=0):
    d = MotorDesign.load(BENCH / path)
    bh = materials.library().steel(d.materials.steel).bh
    sp = builder.build_stator_part(d)
    rp = rotor_part(d, sp)
    th = sp.phi_A + k * sp.tau / 3
    net = builder.assemble(sp, rp, th, builder.park_currents(i_d, i_q, sp.p * (th - sp.phi_A)))
    for br in net.branches:
        if br.kind == "reluctance" and br.area_m2 and br.name.startswith(IRON_PREFIXES):
            br.bh = bh
    return d, net


# -- materials hook ------------------------------------------------------------------------------

@pytest.mark.parametrize("B", [0.3, 1.2, 1.9, 2.4, 3.5, -1.5])
def test_energy_density_matches_quadrature(B):
    k = np.concatenate([BH.B_knots[BH.B_knots < abs(B)], [abs(B)]])      # integrate knot to knot
    ref = sum(quad(lambda b: float(BH.H(b)), a, c, epsabs=0, epsrel=1e-13)[0] for a, c in zip(k[:-1], k[1:]))
    assert float(BH.w(B)) == pytest.approx(ref, rel=1e-12)


# -- analytic checks ----------------------------------------------------------------------------

@pytest.mark.parametrize("F", [5.0, 50.0, 500.0, 2000.0, 1e4, 1e5, 1e6])
def test_single_saturable_branch_vs_bisection(F):
    s = core_gap(F).solve()
    B_ref = brentq(lambda B: 0.2 * float(BH.H(B)) + 0.5e-3 * B / MU0 - F, 0, 20, xtol=1e-15, rtol=1e-15)
    assert s.info["converged"] and not s.info["fallback_used"]
    assert s.B("core") == pytest.approx(B_ref, rel=1e-8)
    assert s.mmf_drop("core") == pytest.approx(0.2 * float(BH.H(B_ref)) - F, rel=1e-7, abs=1e-6 * F)


def test_linear_limit_matches_linear_mesh_solver_in_one_step():
    lin = ten_branch(bh=LinearCurve(800.0))
    ref = Network()
    for br in lin.branches:                      # same network with the curve replaced by its reluctance
        if br.bh is not None:
            ref.reluctance(br.a, br.b, br.length_m / (MU0 * 800.0 * br.area_m2), Fs=br.Fs, name=br.name)
        elif br.kind == "flux_source":
            ref.flux_source(br.a, br.b, br.Phi, name=br.name)
        else:
            ref.reluctance(br.a, br.b, br.R, Fs=br.Fs, name=br.name)
    s, r = solve_nonlinear(lin, guess=np.zeros(len(lin.branches))), solve_mesh(ref)
    assert s.info["iterations"] == 1
    assert np.allclose(s.phi, r.phi, rtol=1e-10, atol=1e-18)


def test_ten_branch_network_newton_vs_fixed_point():
    for F in (50.0, 800.0, 8000.0):
        nt = solve_nonlinear(ten_branch(F))
        fp = solve_nonlinear(ten_branch(F), algorithm="fixed_point")
        assert nt.info["method"] == "newton" and fp.info["method"] == "fixed_point"
        assert fp.info["iterations"] > nt.info["iterations"]
        assert np.allclose(nt.phi, fp.phi, rtol=1e-7, atol=1e-7 * np.max(np.abs(nt.phi)))
        assert nt.kcl_residual < 1e-12 and nt.kvl_residual < 1e-8
        assert nt.flux("src") == pytest.approx(1e-5)


def test_odd_symmetry():
    a, b = core_gap(1500.0).solve(), core_gap(-1500.0).solve()
    assert np.allclose(a.phi, -b.phi, rtol=1e-10)


# -- robustness ----------------------------------------------------------------------------------

@pytest.mark.parametrize("F", [50, 200, 500, 1000, 2000, 5000, 1e4, 2e4, 5e4])
def test_cp3_bridge_circuit_converges_without_fallback(F):
    s = cp3_circuit(F).solve()
    assert s.info["converged"] and not s.info["fallback_used"]
    assert s.info["iterations"] <= 15
    # KVL around both loops with the exact branch laws
    core, bridge = s.B("core"), s.B("bridge")
    gap_drop = s.mmf_drop("gap")
    assert 0.2 * float(BH.H(core)) + gap_drop + 1e-3 * s.flux("coil") == pytest.approx(F, rel=1e-8)
    assert 0.002 * float(BH.H(bridge)) == pytest.approx(gap_drop, rel=1e-7)


def test_convergence_from_deep_saturation_start():
    n = cp3_circuit(300.0)
    ref = n.solve()
    for k in (1e2, 1e4, -1e4):                     # start with every flux scaled far into saturation
        s = n.solve(guess=k * ref.phi)
        assert s.info["converged"] and not s.info["fallback_used"]
        assert np.allclose(s.phi, ref.phi, rtol=1e-8)


def test_warm_start_from_previous_solution():
    n1 = ten_branch(800.0)
    s1 = n1.solve()
    n2 = ten_branch(820.0)
    cold, warm = n2.solve(), n2.solve(guess=s1)
    assert warm.info["iterations"] < cold.info["iterations"]
    assert np.allclose(warm.phi, cold.phi, rtol=1e-8)


def test_fallback_and_convergence_error():
    s = cp3_circuit(2000.0).solve(max_iter=1)
    assert s.info["converged"] and s.info["fallback_used"] and s.info["method"] == "fixed_point"
    with pytest.raises(ConvergenceError) as e:
        cp3_circuit(2000.0).solve(max_iter=1, fallback=False)
    assert not e.value.solution.info["converged"]
    s = cp3_circuit(2000.0).solve(max_iter=1, fallback=False, raise_on_fail=False)
    assert not s.info["converged"] and len(s.info["residual_history"]) == 2


def test_input_validation():
    n = Network()
    with pytest.raises(ValueError, match="length_m and area_m2"):
        n.reluctance("a", "b", 1.0, bh=BH)
    with pytest.raises(ValueError, match="H"):
        n.reluctance("a", "b", length_m=0.1, area_m2=1e-4, bh=object())
    with pytest.raises(ValueError, match="mesh"):
        core_gap(100.0).solve(method="nodal")
    with pytest.raises(ValueError, match="algorithm"):
        core_gap(100.0).solve(algorithm="secant")
    n2 = Network()                                   # nonlinear options on a linear network
    n2.reluctance("a", "b", 1.0, Fs=1.0)
    n2.reluctance("b", "a", 1.0)
    with pytest.raises(TypeError):
        n2.solve(tol=1e-6)
    # default starting R of a saturable branch = secant reluctance at 1.0 T
    br = Network().reluctance("a", "b", length_m=0.1, area_m2=1e-4, bh=BH)
    assert br.R == pytest.approx(0.1 * float(BH.H(1.0)) / 1e-4)


def test_sub_network_include_keeps_curves():
    big = Network()
    big.include(core_gap(700.0), prefix="x.")
    assert big.branch("x.core").bh is BH
    assert big.solve().B("x.core") == pytest.approx(core_gap(700.0).solve().B("core"), rel=1e-12)


def test_timing_150_node_grid():
    """12 x 13 grid of saturable iron (156 nodes, ~300 branches) with coils and air gaps."""
    n = Network()
    nx, ny = 12, 13
    rng = np.random.default_rng(1)
    for i in range(nx):
        for j in range(ny):
            if i + 1 < nx:
                n.reluctance(f"n{i}_{j}", f"n{i + 1}_{j}", length_m=0.01, area_m2=1e-4 * (0.5 + rng.random()),
                             bh=BH, Fs=300.0 if j == 0 else 0.0, name=f"h{i}_{j}")
            if j + 1 < ny:
                if (i + j) % 5 == 0:
                    n.reluctance(f"n{i}_{j}", f"n{i}_{j + 1}", 0.3e-3 / (MU0 * 1e-4), name=f"g{i}_{j}")
                else:
                    n.reluctance(f"n{i}_{j}", f"n{i}_{j + 1}", length_m=0.01, area_m2=1e-4, bh=BH, name=f"v{i}_{j}")
    for j in range(ny):
        n.periodic(f"n{nx}_{j}", f"n0_{j}", anti=True)
        n.reluctance(f"n{nx - 1}_{j}", f"n{nx}_{j}", length_m=0.01, area_m2=1e-4, bh=BH, name=f"w{j}")
    assert len(n.topology().nodes) >= 150
    n.solve()                                                 # warm-up (imports, topology)
    t0 = time.perf_counter()
    s = n.solve()
    dt = (time.perf_counter() - t0) * 1e3
    assert s.info["converged"] and not s.info["fallback_used"]
    assert max(abs(s.B(b.name)) for b in n.branches if b.bh is not None) > 1.6     # genuinely saturated
    assert dt < 250.0                                         # reported in docs/nonlinear_solver_report.md


# -- motor networks with saturable iron ---------------------------------------------------------

@pytest.mark.parametrize("path", ["ref_v_prius2004.ipm.json", "ref_i_oilpump.ipm.json"])
@pytest.mark.parametrize("di,qi", [(0, 0), (0, 1), (-1, 0), (-0.7, 0.7), (0, 3), (3, 0)])
def test_motor_networks_converge(path, di, qi):
    d = MotorDesign.load(BENCH / path)
    I = d.operating.Imax_A
    _, net = saturable_motor_network(path, di * I, qi * I, k=1)
    s = net.solve()
    assert s.info["converged"] and not s.info["fallback_used"]
    assert s.info["iterations"] <= 20
    assert s.kcl_residual < 1e-12 and s.kvl_residual < 1e-8
    assert s.info["saturable_branches"] > 20


def test_saturation_lowers_motor_flux_linkage_vs_linear():
    """Saturable iron can only carry less flux than the same network at the unsaturated linear mu_r."""
    _, net = saturable_motor_network("ref_v_prius2004.ipm.json", 0.0, 325.0)
    s = net.solve()
    lin = solve_mesh(net)                    # linear solve at the stored R (mu_r at 1.0 T)
    bodies = [b.name for b in net.branches if b.name.startswith("body")]
    nl = sum(abs(s.flux(b)) for b in bodies)
    li = sum(abs(lin.flux(b)) for b in bodies)
    assert nl < li
