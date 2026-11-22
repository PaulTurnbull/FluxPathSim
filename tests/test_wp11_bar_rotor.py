"""WP11: bar-rotor network (linear): psi_m, Ld, Lq, symmetry, torque sign, sanity estimate, trends."""

import io
import math
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pytest

from fluxpathsim.mec.builder import build_stator_part, flux_linkage, linear_parameters
from fluxpathsim.mec.plot import draw_network
from fluxpathsim.mec.rotor_networks import rotor_part
from fluxpathsim.model import MotorDesign, _magnet_state, derived

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"


def ref_i(**rotor):
    d = MotorDesign.load(BENCH / "ref_i_oilpump.ipm.json")
    if rotor:
        data = d.model_dump()
        data["rotor"].update(rotor)
        d = MotorDesign.model_validate(data)
    return d


def prius_bar():
    """Prius stator with a bar rotor (V at 180 deg without post -> bar of width 2 wm, same dm, lm, tb)."""
    d = MotorDesign.load(BENCH / "ref_v_prius2004.ipm.json")
    data = d.model_dump()
    r = data["rotor"]
    data["rotor"] = dict(topology="I", lm_mm=r["lm_mm"], wm_mm=34.0, magnet_fill=1.0, dm_mm=r["dm_mm"],
                         tb_mm=r["tb_mm"], Dsh_mm=r["Dsh_mm"])
    return MotorDesign.model_validate(data)


DESIGNS = {"ref_i": ref_i, "prius_bar": prius_bar}


@pytest.fixture(params=list(DESIGNS), scope="module")
def machine(request):
    d = DESIGNS[request.param]()
    sp = build_stator_part(d)
    return d, sp, rotor_part(d, sp)


def torque(sp, f):
    i_d, i_q = f.i_dq
    return 1.5 * sp.p * (f.lambda_d * i_q - f.lambda_q * i_d)


# ---- symmetry and signs ---------------------------------------------------------------------------

def test_magnet_flux_on_d_axis_and_positive(machine):
    d, sp, rp = machine
    f = flux_linkage(sp, rp, sp.phi_A, 0.0, 0.0)
    assert f.lambda_d > 0                                              # pole 0 is north on the d-axis
    assert abs(f.lambda_q) < 1e-9 * f.lambda_d                          # symmetric position: no q flux
    g = flux_linkage(sp, rp, sp.phi_A + math.pi / sp.p, 0.0, 0.0)       # one pole pitch on
    assert np.allclose(g.lambda_abc, -f.lambda_abc, rtol=1e-9)          # phases see the opposite pole
    assert g.lambda_d == pytest.approx(f.lambda_d, rel=1e-9)            # the d-axis follows the north pole


def test_q_current_gives_no_d_flux_change_at_symmetric_position(machine):
    d, sp, rp = machine
    f0 = flux_linkage(sp, rp, sp.phi_A, 0.0, 0.0)
    fq = flux_linkage(sp, rp, sp.phi_A, 0.0, 20.0)
    assert fq.lambda_d == pytest.approx(f0.lambda_d, rel=1e-9)


def test_torque_sign_flips_with_iq(machine):
    d, sp, rp = machine
    for th in (sp.phi_A, sp.phi_A + 0.3 * sp.tau):
        tp = torque(sp, flux_linkage(sp, rp, th, -5.0, 20.0))
        tn = torque(sp, flux_linkage(sp, rp, th, -5.0, -20.0))
        if th == sp.phi_A:
            assert tp > 0 and tn == pytest.approx(-tp, rel=1e-9)
        else:
            assert tp > 0 > tn


def test_lambda_q_averages_to_zero_at_no_load(machine):
    d, sp, rp = machine
    vals = [flux_linkage(sp, rp, sp.phi_A + k * (2 * math.pi / sp.p) / 24, 0, 0).lambda_q for k in range(24)]
    psi = flux_linkage(sp, rp, sp.phi_A, 0, 0).lambda_d
    assert abs(np.mean(vals)) < 1e-6 * psi


# ---- parameters -------------------------------------------------------------------------------------

def test_ipm_saliency_and_linearity(machine):
    d, sp, rp = machine
    lp = linear_parameters(sp, rp, n_theta=3)
    assert lp.Lq > 1.3 * lp.Ld > 0 and lp.psi_m > 0
    lp10 = linear_parameters(sp, rp, n_theta=3, i_test=10.0)
    assert lp10.Ld == pytest.approx(lp.Ld, rel=1e-9) and lp10.Lq == pytest.approx(lp.Lq, rel=1e-9)
    assert abs(lp.Ldq) < 1e-2 * lp.Lq                                  # averaged cross term small (3 positions)


def test_reciprocity_at_any_position(machine):
    d, sp, rp = machine
    th = sp.phi_A + 0.37 * sp.tau
    f0 = flux_linkage(sp, rp, th, 0, 0)
    fd, fq = flux_linkage(sp, rp, th, 1.0, 0), flux_linkage(sp, rp, th, 0, 1.0)
    Ldq, Lqd = fq.lambda_d - f0.lambda_d, fd.lambda_q - f0.lambda_q
    assert Ldq == pytest.approx(Lqd, rel=1e-6, abs=1e-12)


def hand_psi_m(d) -> float:
    """Independent estimate: magnet + Carter gap per pole, saturated bridges (2.0 T) as fixed leakage,
    barrier leakage ignored, rectangular field over the pole-cap arc, psi_m = kw1 Nph Phi_1."""
    der = derived(d)
    g, s = der.rotor, d.stator
    m = _magnet_state(d)
    L, r, p = s.L_mm * 1e-3, (s.Dsi_mm - s.g_mm) / 2e3, d.winding.poles // 2
    Am = g.magnet_face_mm * 1e-3 * L
    Phi_b = 2 * 2.0 * g.regions["bridge"].width_mm * 1e-3 * L * d.materials.kst * g.inputs.fill
    Ag = 2 * g.phi_OT * r * L
    Phi_g = (m.Br_T * Am - Phi_b) / (1 + m.mu_r * Am * s.g_mm * 1e-3 * der.carter / (g.inputs.lm * 1e-3 * Ag))
    B1 = 4 / math.pi * Phi_g / Ag * math.sin(g.phi_OT / g.inputs.psi * math.pi / 2)
    return der.winding.kw1 * d.winding.Nph * 2 * B1 * r * L / p


def test_psi_m_vs_analytic_estimate(machine):
    """Spec WP11: within 15 % (sanity). Barrier leakage, which the estimate omits, lowers the network value."""
    d, sp, rp = machine
    lp = linear_parameters(sp, rp, n_theta=3)
    est = hand_psi_m(d)
    assert lp.psi_m == pytest.approx(est, rel=0.15)
    assert lp.psi_m < est


def test_ref_i_values():
    d = ref_i()
    sp = build_stator_part(d)
    lp = linear_parameters(sp, rotor_part(d, sp), n_theta=3)
    # D89 (no gap window over the bridge spans); v1 tiling: 16.39 mWb, 0.704 mH, 1.319 mH
    assert lp.psi_m == pytest.approx(16.80e-3, rel=0.01)
    assert lp.Ld == pytest.approx(0.629e-3, rel=0.02) and lp.Lq == pytest.approx(1.167e-3, rel=0.02)


# ---- trends -------------------------------------------------------------------------------------------

def _lp(d):
    sp = build_stator_part(d)
    return linear_parameters(sp, rotor_part(d, sp), n_theta=3)


def test_magnet_fill_scales_psi_m():
    vals = [_lp(ref_i(magnet_fill=f)).psi_m for f in (0.0, 0.5, 1.0)]
    assert vals[0] == pytest.approx(0, abs=1e-9) and vals[1] == pytest.approx(vals[2] / 2, rel=0.02)


def test_hotter_magnet_lower_psi_m():
    d = ref_i()
    hot = MotorDesign.model_validate({**d.model_dump(), "materials": {**d.materials.model_dump(), "Tm_C": 150.0}})
    assert _lp(hot).psi_m < _lp(d).psi_m


def test_thicker_bridge_more_leakage():
    assert _lp(ref_i(tb_mm=1.2)).psi_m < _lp(ref_i(tb_mm=0.7)).psi_m


def test_bridge_models_and_include_magnets():
    d = ref_i()
    sp = build_stator_part(d)
    sat = linear_parameters(sp, rotor_part(d, sp), n_theta=1)
    lin = linear_parameters(sp, rotor_part(d, sp, bridge_model="linear"), n_theta=1)
    assert lin.psi_m < 0.7 * sat.psi_m                     # unsaturated linear bridges short the magnet
    off = linear_parameters(sp, rotor_part(d, sp, include_magnets=False), n_theta=1)
    assert off.psi_m == pytest.approx(0, abs=1e-12)
    with pytest.raises(ValueError, match="bridge_model"):
        rotor_part(d, sp, bridge_model="magic")


# ---- sector, solvers, overlay, timing ----------------------------------------------------------------------

def test_sector_equals_full_machine():
    d = prius_bar()
    sec = build_stator_part(d)
    full = build_stator_part(d, full_machine=True)
    for th in (sec.phi_A, sec.phi_A + 0.4 * sec.tau):
        a = flux_linkage(sec, rotor_part(d, sec), th, -30.0, 60.0)
        b = flux_linkage(full, rotor_part(d, full), th, -30.0, 60.0)
        assert a.lambda_d == pytest.approx(b.lambda_d, rel=1e-9) and a.lambda_q == pytest.approx(b.lambda_q, rel=1e-9)


def test_nodal_equals_mesh(machine):
    d, sp, rp = machine
    a = flux_linkage(sp, rp, sp.phi_A + 0.2, -3.0, 7.0, "mesh")
    b = flux_linkage(sp, rp, sp.phi_A + 0.2, -3.0, 7.0, "nodal")
    assert a.lambda_d == pytest.approx(b.lambda_d, rel=1e-9) and a.lambda_q == pytest.approx(b.lambda_q, rel=1e-9)


def test_no_load_flux_conserved_and_magnet_below_br(machine):
    d, sp, rp = machine
    f = flux_linkage(sp, rp, sp.phi_A, 0, 0)
    s = f.solution
    assert s.kcl_residual < 1e-9
    mags = [b.name for b in s.network.branches if b.name.startswith("r.magnet0")]     # D83: magnet segments
    for nm in mags:
        assert 0.5 * rp.info["Br_T"] < abs(s.B(nm)) < rp.info["Br_T"]      # operating point on the recoil line


def test_overlay_plot(machine):
    d, sp, rp = machine
    fig, ax = plt.subplots()
    draw_network(d, sp, rp, 0.0, ax=ax, solution=flux_linkage(sp, rp, 0.0, 0, 0).solution)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=50)
    plt.close(fig)
    assert buf.tell() > 5000


def test_time_per_solve(machine):
    d, sp, rp = machine
    t0 = time.perf_counter()
    for k in range(10):
        flux_linkage(sp, rp, sp.phi_A + 0.01 * k, -5.0, 10.0)
    dt = (time.perf_counter() - t0) / 10
    print(f"{d.name[:6]}: {dt * 1e3:.1f} ms per assemble + linear solve")
    assert dt < 0.2


# ---- Paul's bridge rule (D41) ----------------------------------------------------------------------------

def test_magnet_reduction_matches_flux_source(machine):
    """Removing the bridges and the magnet strip that saturates them (dw = B_sat/Br x tb per bridge) is
    equivalent to fixed bridge flux sources to within 0.5 %; the fixed 2:1 rule (Br ~ 1 T) is conservative
    for NdFeB with Br > 1 T."""
    d, sp, rp = machine
    fs = linear_parameters(sp, rp, n_theta=3)
    mr = linear_parameters(sp, rotor_part(d, sp, bridge_model="magnet_reduction", bridge_ratio=None), n_theta=3)
    r2 = linear_parameters(sp, rotor_part(d, sp, bridge_model="magnet_reduction", bridge_ratio=2.0), n_theta=3)
    assert mr.psi_m == pytest.approx(fs.psi_m, rel=0.005)
    assert mr.Ld == pytest.approx(fs.Ld, rel=0.005) and mr.Lq == pytest.approx(fs.Lq, rel=1e-3)   # strip: mu_r 1.05 -> air
    assert r2.psi_m < mr.psi_m                                     # Br at Tm > 1 T for both designs
    assert r2.psi_m == pytest.approx(mr.psi_m, rel=0.05)


def test_magnet_reduction_strip_width():
    d = ref_i()
    sp = build_stator_part(d)
    rp = rotor_part(d, sp, bridge_model="magnet_reduction", bridge_ratio=2.0)
    s = flux_linkage(sp, rp, sp.phi_A, 0, 0).solution
    area = sum(b.area_m2 for b in s.network.branches if b.name.startswith("r.magnet0"))   # D83 segments
    expected = (14.0 - 2 * 2.0 * 0.7 * 0.95) * 1e-3 * 40e-3           # wm - 2 bridges x 2 x tb x kst
    assert area == pytest.approx(expected)
    assert not any("bridge" in b.name for b in s.network.branches)
