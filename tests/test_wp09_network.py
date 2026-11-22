"""WP09: generic MEC network and linear solvers (nodal and mesh must agree)."""

import math
import random
import time

import numpy as np
import pytest

from fluxpathsim.mec.network import MU0, Network
from fluxpathsim.mec.solver import solve_linear, solve_mesh, solve_nodal

METHODS = ["mesh", "nodal"]


# ---- closed-form circuits ---------------------------------------------------------------------

@pytest.mark.parametrize("method", METHODS)
def test_c_core_closed_form(method):
    A, mur, lc, g, NI = 4e-4, 2500.0, 0.24, 0.8e-3, 350.0
    net = Network("C-core")
    segs = ["n0", "n1", "n2", "n3"]
    for a, b in zip(segs, segs[1:]):
        net.reluctance(a, b, length_m=lc / 4, area_m2=A, mu_r=mur, key="core")
    net.reluctance("n3", "g", length_m=g, area_m2=A, name="gap")
    net.mmf_source("g", "n0", NI, R=lc / 4 / (MU0 * mur * A), name="coil", area_m2=A)
    Rt = lc / (MU0 * mur * A) + g / (MU0 * A)
    s = solve_linear(net, method)
    assert s.flux("gap") == pytest.approx(NI / Rt, rel=1e-12)
    assert s.mmf_drop("gap") == pytest.approx(NI / Rt * g / (MU0 * A), rel=1e-12)
    assert s.B("gap") == pytest.approx(NI / Rt / A, rel=1e-12)
    L = NI / Rt / 350.0 * 1.0                                       # flux per ampere-turn: L = N^2 / Rt
    assert L == pytest.approx(1 / Rt)
    assert s.by_key()["core"] == pytest.approx(NI / Rt / A)


@pytest.mark.parametrize("method", METHODS)
def test_series_parallel(method):
    R1, R2, R3, F = 3e5, 7e5, 2e5, 120.0
    net = Network()
    net.mmf_source("a", "b", F, R=R3, name="src")
    net.reluctance("b", "a", R1, name="R1")
    net.reluctance("b", "a", R2, name="R2")
    tot = F / (R3 + R1 * R2 / (R1 + R2))
    s = solve_linear(net, method)
    assert s.flux("src") == pytest.approx(tot, rel=1e-12)
    assert s.flux("R1") == pytest.approx(tot * R2 / (R1 + R2), rel=1e-12)
    assert s.psi["a"] - s.psi["b"] == pytest.approx(-tot * R1 * R2 / (R1 + R2), rel=1e-12)


@pytest.mark.parametrize("method", METHODS)
def test_flux_source_with_parallel_reluctance(method):
    net = Network()
    net.flux_source("a", "b", 2e-4, name="S")
    net.reluctance("b", "a", 5e5, name="R")
    s = solve_linear(net, method)
    assert s.flux("R") == pytest.approx(2e-4) and s.psi["b"] - s.psi["a"] == pytest.approx(2e-4 * 5e5)


@pytest.mark.parametrize("method", METHODS)
def test_magnet_norton_equals_thevenin(method):
    """Magnet as MMF source Hc lm with internal reluctance == flux source Br A with parallel permeance."""
    lm, Am, mur, Br, Rg = 3e-3, 2e-4, 1.05, 1.2, 4e5
    Hc = Br / (MU0 * mur)
    t = Network()
    t.magnet("m", "g", lm_m=lm, area_m2=Am, Hc_A_m=Hc, mu_r=mur, name="mag")
    t.reluctance("g", "m", Rg, name="gap")
    n = Network()
    n.flux_source("m", "g", Br * Am, name="Phi_r")
    n.reluctance("g", "m", lm / (MU0 * mur * Am), name="Rm")   # internal permeance, return direction
    n.reluctance("g", "m", Rg, name="gap")
    Rm = lm / (MU0 * mur * Am)
    expect = Br * Am * Rm / (Rm + Rg)
    assert solve_linear(t, method).flux("gap") == pytest.approx(expect, rel=1e-12)
    assert solve_linear(n, method).flux("gap") == pytest.approx(expect, rel=1e-12)


@pytest.mark.parametrize("method", METHODS)
def test_anti_periodic_single_loop(method):
    """One MMF source closing on its own anti-periodic image: the full ring has +F and -F, so no flux,
    and the potential is fixed without a reference node (psi = -F/2)."""
    net = Network()
    net.mmf_source("a", "a_img", 10.0, R=1e5, name="src")
    net.periodic("a_img", "a", anti=True)
    s = solve_linear(net, method)
    t = net.topology()
    assert t.reference == () and s.flux("src") == pytest.approx(0, abs=1e-15)
    assert s.psi["a"] == pytest.approx(-5.0) and s.psi["a_img"] == pytest.approx(5.0)


# ---- sector models equal the full machine (D4) ---------------------------------------------------

def ladder(Q, p, k_range, closing=None, Rg_pattern=4):
    """Stator yoke ring y, teeth with sinusoidal MMF, gap to a rotor ring r. ``closing`` adds boundary images."""
    net = Network(f"ladder Q{Q} p{p}")
    ks = list(k_range)
    for k in ks:
        F = 100 * math.cos(p * 2 * math.pi * k / Q + 0.3)
        net.mmf_source(f"y{k}", f"g{k}", F, R=2e4 * (1 + 0.1 * (k % 2)), name=f"tooth{k}", key="tooth")
        net.reluctance(f"g{k}", f"r{k}", 3e6 * (1 + 0.5 * math.cos(2 * math.pi * k / Rg_pattern)), name=f"gap{k}")
    for k in ks:
        nxt = k + 1 if closing else (k + 1) % Q
        net.reluctance(f"y{k}", f"y{nxt}", 5e4, name=f"yoke{k}")
        net.reluctance(f"r{k}", f"r{nxt}", 8e4, name=f"rotor{k}")
        net.reluctance(f"g{k}", f"g{nxt}", 4e7, name=f"tip{k}")
    if closing:
        n, anti = closing
        for ring in "ygr":
            net.periodic(f"{ring}{n}", f"{ring}0", anti=anti)
    return net


@pytest.mark.parametrize("method", METHODS)
@pytest.mark.parametrize("Q, p, n, anti", [(12, 1, 6, True), (12, 2, 6, False), (12, 3, 2, True),
                                           (24, 2, 6, True), (18, 3, 6, False)])
def test_sector_equals_full(method, Q, p, n, anti):
    full = solve_linear(ladder(Q, p, range(Q), Rg_pattern=n), method)
    sec = solve_linear(ladder(Q, p, range(n), closing=(n, anti), Rg_pattern=n), method)
    for k in range(n):
        for b in ("tooth", "gap", "yoke", "rotor", "tip"):
            assert sec.flux(f"{b}{k}") == pytest.approx(full.flux(f"{b}{k}"), rel=1e-9, abs=1e-15)
    if anti:          # potentials are absolute in an anti-periodic sector; full model has its own reference
        for k in range(n):
            d_full = full.psi[f"y{k}"] - full.psi[f"r{k}"]
            assert sec.psi[f"y{k}"] - sec.psi[f"r{k}"] == pytest.approx(d_full, rel=1e-9)
        assert sec.psi[f"y{n}"] == pytest.approx(-sec.psi["y0"])
    assert sec.kcl_residual < 1e-12 and full.kcl_residual < 1e-12


# ---- sub-networks (D31) --------------------------------------------------------------------------

def test_include_joins_at_interface_nodes():
    one = ladder(12, 2, range(6), closing=(6, False), Rg_pattern=6)
    stator, rotor = Network("stator"), Network("rotor")
    for k in range(6):
        F = 100 * math.cos(2 * 2 * math.pi * k / 12 + 0.3)
        stator.mmf_source(f"y{k}", f"g{k}", F, R=2e4 * (1 + 0.1 * (k % 2)), name=f"tooth{k}")
        stator.reluctance(f"y{k}", f"y{k + 1}", 5e4, name=f"yoke{k}")
        stator.reluctance(f"g{k}", f"g{k + 1}", 4e7, name=f"tip{k}")
        stator.reluctance(f"g{k}", f"air{k}", 3e6 * (1 + 0.5 * math.cos(2 * math.pi * k / 6)), name=f"gap{k}")
        rotor.reluctance(f"s{k}", f"s{k + 1}", 8e4, name=f"rotor{k}")
    for ring in "yg":
        stator.periodic(f"{ring}6", f"{ring}0")
    rotor.periodic("s6", "s0")
    machine = Network("machine")
    machine.include(stator)
    machine.include(rotor, prefix="rot.", join={f"s{k}": f"air{k}" for k in range(6)})
    a, b = solve_linear(one), solve_linear(machine)
    for k in range(6):
        assert b.flux(f"tooth{k}") == pytest.approx(a.flux(f"tooth{k}"), rel=1e-12)
        assert b.flux(f"rot.rotor{k}") == pytest.approx(a.flux(f"rotor{k}"), rel=1e-12)


# ---- random networks: conservation and agreement --------------------------------------------------

def random_network(rng, n_nodes, extra, n_src, anti_link):
    net = Network("random")
    names = [f"n{i}" for i in range(n_nodes)]
    for i in range(1, n_nodes):                                    # random spanning tree of reluctances
        j = rng.randrange(i)
        net.reluctance(names[i], names[j], 10 ** rng.uniform(3, 9), Fs=rng.uniform(-50, 50) * (rng.random() < 0.4))
    for _ in range(extra):
        i, j = rng.sample(range(n_nodes), 2)
        net.reluctance(names[i], names[j], 10 ** rng.uniform(3, 9), Fs=rng.uniform(-50, 50) * (rng.random() < 0.3))
    for _ in range(n_src):
        i, j = rng.sample(range(n_nodes), 2)
        net.flux_source(names[i], names[j], rng.uniform(-1e-4, 1e-4))
    if anti_link:
        i, j = rng.sample(range(n_nodes), 2)
        net.reluctance(names[i], "img", 10 ** rng.uniform(3, 9), Fs=rng.uniform(-50, 50))
        net.periodic("img", names[j], anti=rng.random() < 0.7)
    return net


def test_random_networks_conserve_flux_and_agree():
    rng = random.Random(9)
    for _ in range(60):
        net = random_network(rng, rng.randint(2, 60), rng.randint(0, 80), rng.randint(0, 4), rng.random() < 0.5)
        m, n = solve_mesh(net), solve_nodal(net)
        assert m.kcl_residual < 1e-9 and n.kcl_residual < 1e-9          # node flux balance (spec §7.1)
        assert m.kvl_residual < 1e-9 and n.kvl_residual < 1e-9
        scale = max(np.max(np.abs(m.phi)), 1e-30)
        assert np.max(np.abs(m.phi - n.phi)) / scale < 1e-9
        assert np.allclose(m.drop, n.drop, rtol=1e-6, atol=1e-9 * max(1.0, np.max(np.abs(n.drop))))


def test_loop_basis_is_kernel_of_incidence():
    rng = random.Random(3)
    net = random_network(rng, 40, 50, 3, True)
    t = net.topology()
    assert np.allclose(t.A @ t.loops.T, 0, atol=1e-12)
    assert len(t.tree) + len(t.cotree) == len(net.branches)
    assert len(t.cotree) == len(net.branches) - np.linalg.matrix_rank(t.A.toarray())


# ---- errors --------------------------------------------------------------------------------------

def test_errors():
    net = Network()
    with pytest.raises(ValueError, match="positive"):
        net.reluctance("a", "b", -1.0)
    with pytest.raises(ValueError, match="itself"):
        net.reluctance("a", "a", 1.0)
    net.reluctance("a", "b", 1.0, name="x")
    with pytest.raises(ValueError, match="Duplicate"):
        net.reluctance("a", "b", 1.0, name="x")
    with pytest.raises(ValueError, match="different"):
        net.periodic("a", "a")
    net.periodic("b2", "a")
    with pytest.raises(ValueError, match="cycle"):
        net.periodic("a", "b2")
    cut = Network()
    cut.reluctance("a", "b", 1.0)
    cut.reluctance("c", "d", 1.0)
    cut.flux_source("b", "c", 1e-3)
    with pytest.raises(ValueError, match="cut set"):
        cut.topology()
    with pytest.raises(ValueError, match="method"):
        solve_linear(net, "spice")
    with pytest.raises(ValueError, match="Interface node"):
        Network().include(net, join={"zz": "a"})


# ---- size and timing -------------------------------------------------------------------------------

def test_machine_sized_network_time():
    """About 150 nodes / 300 branches, the spec's upper size: report solve times (target 20 ms per
    nonlinear solve, so the linear solve must be a small fraction of that)."""
    net = ladder(48, 4, range(48))
    for k in range(48):                                             # extra rotor layer
        net.reluctance(f"r{k}", f"q{k}", 1e5, name=f"rr{k}")
        net.reluctance(f"q{k}", f"q{(k + 1) % 48}", 2e5, name=f"qq{k}")
    net.topology()
    out = {}
    for m in METHODS:
        t0 = time.perf_counter()
        for _ in range(20):
            solve_linear(net, m)
        out[m] = (time.perf_counter() - t0) / 20
    t0 = time.perf_counter()
    net._topo = None
    net.topology()
    out["topology"] = time.perf_counter() - t0
    print({k: f"{v * 1e3:.2f} ms" for k, v in out.items()}, len(net.nodes), "nodes", len(net.branches), "branches")
    assert all(v < 0.05 for v in out.values())
