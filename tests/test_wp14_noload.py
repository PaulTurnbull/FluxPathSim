"""WP14: nonlinear motor network, no load, torque cross-check (D50)."""

import math
from pathlib import Path

import numpy as np
import pytest

from fluxpathsim import materials
from fluxpathsim.mec import builder, machine
from fluxpathsim.mec.network import MU0
from fluxpathsim.mec.rotor_networks import rotor_part
from fluxpathsim.model import MotorDesign

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
REF_V, REF_I = "ref_v_prius2004.ipm.json", "ref_i_oilpump.ipm.json"


def load(f):
    return MotorDesign.load(BENCH / f)


class LinearCurve:
    def __init__(self, mu_r):
        self.m = MU0 * mu_r

    def H(self, B):
        return np.asarray(B, float) / self.m

    def dH_dB(self, B):
        return np.full_like(np.asarray(B, float), 1.0 / self.m)

    def w(self, B):
        return np.asarray(B, float) ** 2 / (2 * self.m)

    def mu(self, B):
        return np.full_like(np.asarray(B, float), self.m)


@pytest.fixture(scope="module")
def parts():
    out = {}
    for f in (REF_V, REF_I):
        d = load(f)
        out[f] = (d, *machine.machine_parts(d))
    return out


@pytest.fixture(scope="module")
def noload(parts):
    return {f: machine.no_load(sp, rp, n=24) for f, (d, sp, rp) in parts.items()}


# -- builder -------------------------------------------------------------------------------------

@pytest.mark.parametrize("f", [REF_V, REF_I])
def test_saturable_branches_cover_all_iron(parts, f):
    d, sp, rp = parts[f]
    net = builder.assemble(sp, rp, sp.phi_A, np.zeros(3))
    sat = {b.name for b in net.branches if b.bh is not None}
    iron_prefixes = ("tip", "body", "yoke", "r.cap_r", "r.cap_t", "r.rib", "r.ryoke", "r.bridge", "r.post")
    for b in net.branches:
        if b.name.startswith(iron_prefixes):
            assert b.name in sat, b.name
        if b.name.startswith(("r.magnet", "r.slotair", "r.barrier", "gap", "slot", "open")):
            assert b.name not in sat, b.name
    assert not any(b.kind == "flux_source" for b in net.branches)


def test_default_bridge_models():
    d = load(REF_V)
    sp = builder.build_stator_part(d)
    assert rotor_part(d, sp).info["bridge_model"] == "flux_source"
    sps = builder.build_stator_part(d, saturable=True)
    assert rotor_part(d, sps, saturable=True).info["bridge_model"] == "saturable"
    rp = rotor_part(d, sp, bridge_model="saturable")                 # saturable bridges in linear iron
    assert sum(b.bh is not None for b in rp.net.branches) == 2


@pytest.mark.parametrize("f", [REF_V, REF_I])
def test_linear_steel_limit_reproduces_wp11_wp12(f):
    """Saturable builders with a linear 'curve' at the steel's mu_r(1.0 T) and the linear bridge treatment
    give the WP11 / WP12 linear parameters."""
    d = load(f)
    mu = float(materials.library().steel(d.materials.steel).bh.mu_r(1.0))
    sp0 = builder.build_stator_part(d)
    ref = builder.linear_parameters(sp0, rotor_part(d, sp0))
    sp, rp = machine.machine_parts(d, saturable=True, bh=LinearCurve(mu), bridge_model="flux_source")
    nl = builder.linear_parameters(sp, rp)
    for a, b in ((nl.psi_m, ref.psi_m), (nl.Ld, ref.Ld), (nl.Lq, ref.Lq)):
        assert a == pytest.approx(b, rel=1e-8)


# -- no load -------------------------------------------------------------------------------------

@pytest.mark.parametrize("f", [REF_V, REF_I])
@pytest.mark.parametrize("cur", [(0.0, 0.0), (-1.0, 0.0), (0.0, 1.0), (-0.7, 0.7)])
def test_conservation_every_solve(parts, f, cur):
    d, sp, rp = parts[f]
    I = d.operating.Imax_A
    for k in range(3):
        fl = builder.flux_linkage(sp, rp, sp.phi_A + k * sp.tau / 3, cur[0] * I, cur[1] * I)
        s = fl.solution
        assert s.info["converged"] and not s.info["fallback_used"]
        assert s.kcl_residual < 1e-12 and s.kvl_residual < 1e-8


def test_prius_no_load_values(noload):
    nl = noload[REF_V]
    # N28EH (D51), segmented rotor (D83): 0.1777; D89: 0.1795; measured 0.1671 (+7.4 %); FEMM 2-D 0.1822 (-1.5 %)
    assert nl.psi_1 == pytest.approx(0.1795, rel=0.01)
    assert nl.lambda_d_avg == pytest.approx(nl.psi_1, rel=0.01)
    assert 2.0 < nl.peak_B["rotor bridge"] < 2.4                          # saturated
    assert nl.peak_B["rotor q-axis rib"] < 0.05                           # no q flux at no load
    assert 0.8 < nl.peak_B["stator tooth body"] < 1.6
    assert all(0.8 < b < 1.25 for b in nl.magnet_B.values())


def test_saturation_lowers_psi_vs_linear(parts, noload):
    d = parts[REF_V][0]
    lin = machine.no_load(*machine.machine_parts(d, saturable=False), n=24)
    assert noload[REF_V].psi_1 < lin.psi_1
    assert noload[REF_V].psi_1 > 0.85 * lin.psi_1


def test_ref_i_no_load(noload):
    nl = noload[REF_I]
    assert nl.psi_1 == pytest.approx(0.0163, rel=0.02)                   # D89; FEMM 2-D 0.0171
    assert nl.peak_B["rotor bridge"] > 2.0
    assert max(nl.harmonics.values()) < 0.05


def test_back_emf_scaling(noload):
    nl = noload[REF_V]
    e1, e2 = nl.back_emf(1000), nl.back_emf(3000)
    w = 4 * 1000 * 2 * math.pi / 60
    assert e1["E1_phase_rms_V"] == pytest.approx(w * nl.psi_1 / math.sqrt(2))
    assert e1["E1_LL_rms_V"] == pytest.approx(math.sqrt(3) * e1["E1_phase_rms_V"])
    assert e2["E_LL_rms_V"] == pytest.approx(3 * e1["E_LL_rms_V"])
    assert e1["E_phase_rms_V"] >= e1["E1_phase_rms_V"] * 0.999
    assert e1["frequency_Hz"] == pytest.approx(1000 / 60 * 4)


def test_no_load_phase_waveform_is_balanced(noload):
    lam = noload[REF_V].lambda_abc
    # zero-sequence (triplen) content: FEMM 2-D 6.2 % of the peak (WP07 noload run); MEC 9.7 % since D89 (0.4 % with
    # the v1 tiling, which smoothed the surface flux over the bridge spans)
    assert np.max(np.abs(lam.sum(axis=1))) < 0.12 * np.max(np.abs(lam))
    shift = len(lam) // 3                                                 # B lags A by 120 deg elec.
    assert np.allclose(np.roll(lam[:, 0], -shift), lam[:, 2], atol=0.02 * np.max(np.abs(lam))) or \
        np.allclose(np.roll(lam[:, 0], shift), lam[:, 2], atol=0.02 * np.max(np.abs(lam)))


def test_solve_time_reported(noload):
    """Target 20 ms per operating-point solve (plan WP14); asserted loosely for slow test machines."""
    for f, nl in noload.items():
        assert np.median(nl.solve_ms) < 60.0
        assert max(nl.iterations) <= 20


# -- bridge models (D41) ---------------------------------------------------------------------------

@pytest.mark.parametrize("bm,kw", [("flux_source", {}), ("magnet_reduction", {"bridge_ratio": None}),
                                   ("magnet_reduction", {})])
def test_bridge_models_close_to_full_nonlinear(parts, noload, bm, kw):
    d = parts[REF_V][0]
    x = machine.no_load(*machine.machine_parts(d, bridge_model=bm, **kw), n=24)
    assert abs(x.psi_1 / noload[REF_V].psi_1 - 1) < 0.07


# -- torque ----------------------------------------------------------------------------------------

@pytest.mark.parametrize("f,cur", [(REF_V, (-150.0, 200.0)), (REF_I, (-20.0, 30.0))])
def test_torque_cross_check_nonlinear(parts, f, cur):
    d, sp, rp = parts[f]
    tc = machine.torque_check(sp, rp, *cur, n=31)
    assert tc.rel_diff < 0.015
    assert tc.T_dq_avg > 0


def test_torque_cross_check_linear_ref_i():
    d = load(REF_I)
    sp, rp = machine.machine_parts(d, saturable=False, bridge_model="linear")
    tc = machine.torque_check(sp, rp, -20.0, 30.0, n=31)
    assert tc.rel_diff < 0.01


def test_torque_sign_and_zero(parts):
    d, sp, rp = parts[REF_I]
    th = sp.phi_A + 0.3 * sp.tau
    t_pos = machine.torque_dq(builder.flux_linkage(sp, rp, th, 0.0, 20.0), sp.p)
    t_neg = machine.torque_dq(builder.flux_linkage(sp, rp, th, 0.0, -20.0), sp.p)
    assert t_pos > 0 > t_neg
    assert machine.torque_dq(builder.flux_linkage(sp, rp, th, 0.0, 0.0), sp.p) == 0.0


def test_coenergy_refuses_flux_sources():
    d = load(REF_I)
    sp, rp = machine.machine_parts(d, bridge_model="flux_source")
    sol = builder.assemble(sp, rp, sp.phi_A, np.zeros(3)).solve()
    with pytest.raises(ValueError, match="flux-source"):
        machine.coenergy(sol)


def test_coenergy_linear_matches_half_flux_times_mmf():
    """Single coil on a core and gap: W' = 1/2 F phi for a linear circuit."""
    from fluxpathsim.mec.network import Network
    n = Network()
    n.reluctance("a", "b", 1e5, Fs=100.0)
    n.reluctance("b", "a", 3e5)
    s = n.solve()
    assert machine.coenergy(s) == pytest.approx(0.5 * 100.0 * s.phi[0])


# -- drawing --------------------------------------------------------------------------------------

def test_full_machine_keys_and_drawing(parts):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from fluxpathsim.geometry.draw import draw_cross_section, motor_patches
    from fluxpathsim.model import derived

    d, sp, rp = parts[REF_V]
    sol = builder.flux_linkage(sp, rp, sp.phi_A, 0.0, 0.0).solution
    B = machine.full_machine_keys(sol.by_key(), sp, rp)
    der = derived(d)
    iron = [p for p in motor_patches(der.stator, der.rotor) if p.kind == "iron"]
    missing = [p.key for p in iron if not any(k in B for k in p.lookup_keys())]
    assert not missing                                    # every iron polygon of the full motor has a value
    ax = draw_cross_section(d, view="full", B=B)
    plt.close(ax.figure)
