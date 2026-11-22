"""WP10: stator network, air gap, flux linkage and Park transform; smooth-rotor inductance and slot leakage."""

import json
import math
import time
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest
from scipy.integrate import quad

from fluxpathsim.mec.builder import (build_stator_part, flux_linkage, gap_branches, park, park_currents,
                                 salient_test_rotor_part, slot_leakage_coefficients, smooth_rotor_part,
                                 winding_function_inductance)
from fluxpathsim.model import MotorDesign, derived
from fluxpathsim.winding import build_layout

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
MU0 = 4e-7 * math.pi
INF_IRON = 1e7


def load(name, **winding):
    d = MotorDesign.load(BENCH / f"{name}.ipm.json")
    if winding:
        data = json.loads(d.to_json())
        data["winding"].update(winding)
        d = MotorDesign.model_validate(data)
    return d


# Ref-V (48/8 single layer), Ref-I (9/6 FSCW), and the Ref-V stator as a 48/8 double-layer 5/6 winding,
# and the Ref-I stator rewound 9/8 (FSCW with no sector symmetry: t = 1).
CASES = {
    "ref_v": lambda: load("ref_v_prius2004"),
    "ref_i": lambda: load("ref_i_oilpump"),
    "ref_v_dl56": lambda: load("ref_v_prius2004", layers=2, coil_pitch_slots=5, Nph=64),
    "ref_i_9s8p": lambda: load("ref_i_oilpump", poles=8, Nph=45),
}


@pytest.fixture(params=list(CASES), scope="module")
def design(request):
    return CASES[request.param]()


def textbook_inductance(d, sp) -> tuple[float, float]:
    """Classical air-gap inductance: L_m1 = (6/pi) mu0 r L (kw1 Nph / p)^2 / (g kc), times (1 + sigma_delta),
    sigma_delta = sum over MMF harmonics n = t k (k not a multiple of 3, n != p) of (p kw_n / (n kw_p))^2."""
    der = derived(d)
    lay = der.winding.layout
    p, Q, Nph = d.winding.poles // 2, d.stator.Q, d.winding.Nph
    t = math.gcd(Q, p)
    kw1 = lay.winding_factor(p)
    Lm1 = 6 / math.pi * MU0 * sp.r_gap_m * sp.info["L_m"] * (kw1 * Nph / p) ** 2 / sp.info["g_eff_m"]
    sig = sum((p * lay.winding_factor(t * k) / (t * k * kw1)) ** 2
              for k in range(1, 6000) if k % 3 and t * k != p)
    return Lm1, sig


# ---- smooth rotor: magnetizing inductance --------------------------------------------------------

def test_smooth_rotor_inductance_vs_textbook(design):
    sp = build_stator_part(design, mu_r_iron=INF_IRON, slot_leakage=False, end_leakage=False)
    rp = smooth_rotor_part(sp, R_tan=1e-6)
    fd = flux_linkage(sp, rp, 0.0, 1.0, 0.0)
    Lm1, sig = textbook_inductance(design, sp)
    assert fd.lambda_d == pytest.approx(Lm1 * (1 + sig), rel=0.03)          # spec WP10: within 3 %
    assert fd.lambda_d == pytest.approx(Lm1 * (1 + sig), rel=5e-4)          # actual agreement
    assert fd.lambda_d == pytest.approx(winding_function_inductance(sp), rel=1e-4)


def test_differential_leakage_known_values():
    """sigma_delta for q = 2 full pitch is 2.85 % (classical tables); 9s/6p tooth coils 46.2 %."""
    for name, expect in (("ref_v", 0.0284), ("ref_i", 0.462)):
        d = CASES[name]()
        _, sig = textbook_inductance(d, build_stator_part(d, mu_r_iron=INF_IRON))
        assert sig == pytest.approx(expect, abs=5e-4)


def test_smooth_rotor_is_round(design):
    sp = build_stator_part(design, mu_r_iron=INF_IRON, slot_leakage=False, end_leakage=False)
    rp = smooth_rotor_part(sp, R_tan=1e-6)
    ref = flux_linkage(sp, rp, 0.0, 1.0, 0.0).lambda_d
    for th in (0.0, 0.37 * sp.tau, 1.9 * sp.tau):
        fd, fq = flux_linkage(sp, rp, th, 1.0, 0.0), flux_linkage(sp, rp, th, 0.0, 1.0)
        assert fd.lambda_d == pytest.approx(ref, rel=1e-9) and fq.lambda_q == pytest.approx(ref, rel=1e-9)
        assert abs(fd.lambda_q) < 1e-9 * ref and abs(fq.lambda_d) < 1e-9 * ref


def test_finite_iron_lowers_inductance():
    d = CASES["ref_v"]()
    hi = build_stator_part(d, mu_r_iron=INF_IRON, slot_leakage=False, end_leakage=False)
    lo = build_stator_part(d, mu_r_iron=500.0, slot_leakage=False, end_leakage=False)
    L_hi = flux_linkage(hi, smooth_rotor_part(hi, R_tan=1e-6), 0, 1, 0).lambda_d
    L_lo = flux_linkage(lo, smooth_rotor_part(lo, R_tan=1e-6), 0, 1, 0).lambda_d
    assert 0.7 * L_hi < L_lo < L_hi                   # mu_r 500: iron drop on the long yoke path


# ---- slot leakage ------------------------------------------------------------------------------------

def _slot(xw, yw, xb, yb, bo, h_wedge, hto):
    return SimpleNamespace(wedge_corner=(xw, yw), bottom_corner=(xb, yb), opening_width=bo, h_wedge=h_wedge,
                           area_opening=bo * hto, y_tip=yw - h_wedge)


def test_leakage_coefficients_rectangle_textbook():
    b, h, bo, hto, hw = 6.0, 24.0, 2.0, 1.0, 1.5
    lam = slot_leakage_coefficients(_slot(b / 2, 50.0, b / 2, 50.0 + h, bo, hw, hto))
    assert lam["winding"] == pytest.approx(h / (3 * b), rel=1e-6)            # h / 3b
    assert lam["wedge"] == pytest.approx(hw * math.log(b / bo) / (b - bo))   # tapered wedge, full MMF
    assert lam["opening"] == pytest.approx(hto / bo)                         # h0 / b0


def test_leakage_coefficient_trapezoid_independent():
    b_top, b_bot, h = 4.0, 8.0, 20.0
    lam = slot_leakage_coefficients(_slot(b_top / 2, 40.0, b_bot / 2, 40.0 + h, 2.0, 1.0, 1.0))
    b = lambda y: b_bot + (b_top - b_bot) * y / h                            # y from the bottom
    A = lambda y: (b_bot + b(y)) / 2 * y
    ref = quad(lambda y: (A(y) / A(h)) ** 2 / b(y), 0, h)[0]
    assert lam["winding"] == pytest.approx(ref, rel=1e-6)


def test_slot_leakage_in_network(design):
    """Delta L_d from the slot-leakage branches = (2/3) sum over all slots of P_slot (slot ampere-turns)^2
    at i_d = 1 (energy), computed from the winding layout alone."""
    kw = dict(mu_r_iron=INF_IRON, end_leakage=False)
    with_l, without = build_stator_part(design, slot_leakage=True, **kw), build_stator_part(design,
                                                                                            slot_leakage=False, **kw)
    dL = (flux_linkage(with_l, smooth_rotor_part(with_l, R_tan=1e-6), 0, 1, 0).lambda_d -
          flux_linkage(without, smooth_rotor_part(without, R_tan=1e-6), 0, 1, 0).lambda_d)
    der = derived(design)
    lam = with_l.leakage
    P = MU0 * with_l.info["L_m"] * (lam["winding"] + lam["wedge"] + lam["opening"])
    lay, Nc, a = der.winding.layout, der.winding.turns_per_coil, design.winding.a
    n_slot = (lay.C.sum(axis=2) * Nc / a).T @ park_currents(1.0, 0.0, 0.0)  # slot ampere-turns per slot
    assert dL == pytest.approx(2 / 3 * P * float(np.sum(n_slot ** 2)), rel=3e-4)   # difference of two ~1e-5 results


def test_prius_slot_leakage_closed_form():
    """Single layer, full pitch: no mutual slot leakage, so L_slot,dq = (Q / 3) mu0 L Nc^2 lambda."""
    d = CASES["ref_v"]()
    kw = dict(mu_r_iron=INF_IRON, end_leakage=False)
    a, b = build_stator_part(d, slot_leakage=True, **kw), build_stator_part(d, slot_leakage=False, **kw)
    dL = (flux_linkage(a, smooth_rotor_part(a, R_tan=1e-6), 0, 1, 0).lambda_d -
          flux_linkage(b, smooth_rotor_part(b, R_tan=1e-6), 0, 1, 0).lambda_d)
    lam = sum(a.leakage.values())
    assert dL == pytest.approx(48 / 3 * MU0 * 83.56e-3 * 9 ** 2 * lam, rel=3e-4)


def test_end_leakage_adds_to_both_axes():
    d = CASES["ref_v"]()
    a = build_stator_part(d, mu_r_iron=INF_IRON, end_leakage=True)
    b = build_stator_part(d, mu_r_iron=INF_IRON, end_leakage=False)
    for i_d, i_q, attr in ((1, 0, "lambda_d"), (0, 1, "lambda_q")):
        x = getattr(flux_linkage(a, smooth_rotor_part(a, R_tan=1e-6), 0.1, i_d, i_q), attr)
        y = getattr(flux_linkage(b, smooth_rotor_part(b, R_tan=1e-6), 0.1, i_d, i_q), attr)
        assert x - y == pytest.approx(derived(d).winding.L_end_H, rel=1e-9)


# ---- sector = full machine, salient rotor, reciprocity ------------------------------------------------

@pytest.mark.parametrize("name", ["ref_v", "ref_i", "ref_v_dl56"])
def test_sector_equals_full_machine_salient(name):
    d = CASES[name]()
    sec = build_stator_part(d)
    full = build_stator_part(d, full_machine=True)
    assert sec.Ns < full.Ns
    for th in (0.0, 0.31 * sec.tau, 2.6 * sec.tau):
        for i_d, i_q in ((10.0, 0.0), (0.0, 10.0), (-7.0, 4.0)):
            a = flux_linkage(sec, salient_test_rotor_part(sec), th, i_d, i_q)
            b = flux_linkage(full, salient_test_rotor_part(full), th, i_d, i_q)
            assert a.lambda_d == pytest.approx(b.lambda_d, rel=1e-9, abs=1e-15)
            assert a.lambda_q == pytest.approx(b.lambda_q, rel=1e-9, abs=1e-15)
            assert np.allclose(a.lambda_abc, b.lambda_abc, rtol=1e-9, atol=1e-15)


def test_salient_rotor_saliency_and_reciprocity(design):
    sp = build_stator_part(design)
    rp = salient_test_rotor_part(sp)
    th = 0.23 * sp.tau
    d1, q1 = flux_linkage(sp, rp, th, 1.0, 0.0), flux_linkage(sp, rp, th, 0.0, 1.0)
    assert d1.lambda_d > 1.05 * q1.lambda_q          # d-axis = low reluctance (9s/8p: large harmonic leakage dilutes it)
    assert d1.lambda_q == pytest.approx(q1.lambda_d, rel=1e-6, abs=1e-12 * d1.lambda_d)   # L_qd = L_dq
    both = flux_linkage(sp, rp, th, 1.0, 1.0)                                # linearity / superposition
    assert both.lambda_d == pytest.approx(d1.lambda_d + q1.lambda_d, rel=1e-9)


def test_nodal_and_mesh_agree(design):
    sp = build_stator_part(design)
    rp = salient_test_rotor_part(sp)
    a = flux_linkage(sp, rp, 0.4 * sp.tau, 3.0, -2.0, method="mesh")
    b = flux_linkage(sp, rp, 0.4 * sp.tau, 3.0, -2.0, method="nodal")
    assert a.lambda_d == pytest.approx(b.lambda_d, rel=1e-9) and a.lambda_q == pytest.approx(b.lambda_q, rel=1e-9)


# ---- Park, phase axis, gap windows ---------------------------------------------------------------------

def test_park_round_trip():
    for th in (0.0, 0.7, 2.9, -1.3):
        i = park_currents(3.0, -2.0, th)
        assert abs(i.sum()) < 1e-12 and park(i, th) == pytest.approx((3.0, -2.0))


def test_d_current_aligns_with_phase_a_at_theta_e_zero(design):
    sp = build_stator_part(design)
    i = park_currents(1.0, 0.0, 0.0)
    assert i == pytest.approx([1.0, -0.5, -0.5])
    phi = sp.tau * np.arange(sp.Q)
    F = sp.N_full.T @ i
    ang = float(np.angle(np.sum(F * np.exp(1j * sp.p * phi)))) / sp.p        # MMF fundamental axis
    assert math.remainder(ang - sp.phi_A, 2 * math.pi / sp.p) == pytest.approx(0, abs=1e-9)


def test_gap_windows_tile_and_conserve_permeance(design):
    sp = build_stator_part(design)
    rp = smooth_rotor_part(sp)
    for th in (0.0, 0.123, 1.0):
        total = sum(P for _, _, _, P in gap_branches(sp, rp, th))
        assert total == pytest.approx(sp.P_per_rad * sp.sector_angle, rel=1e-9)
        per_tooth = np.zeros(sp.Ns)
        for j, _, _, P in gap_branches(sp, rp, th):
            per_tooth[j] += P
        assert np.allclose(per_tooth, sp.P_per_rad * sp.tau)


# ---- timing ----------------------------------------------------------------------------------------------

def test_assembly_and_solve_time():
    d = CASES["ref_v"]()
    sp = build_stator_part(d)
    rp = salient_test_rotor_part(sp)
    t0 = time.perf_counter()
    for k in range(10):
        flux_linkage(sp, rp, 0.01 * k, 100.0, 50.0)
    dt = (time.perf_counter() - t0) / 10
    print(f"assemble + linear solve + flux linkage: {dt * 1e3:.1f} ms")
    assert dt < 0.2
