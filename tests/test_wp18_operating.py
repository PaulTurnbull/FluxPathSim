"""WP18: operating-point solver — fixed (I, gamma), MTPA, max torque under limits, torque request at minimum
current, machine-type dispatch (D61, D62). Analytic linear machine to 0.5 % (plan), reference motors for
consistency."""

import math
from pathlib import Path

import numpy as np
import pytest
from scipy.optimize import brentq

from fluxpathsim import performance as perf
from fluxpathsim.fluxmap import FluxMapSettings, analytic_flux_map
from fluxpathsim.model import MotorDesign, derived

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
REF_V, REF_I = "ref_v_prius2004.ipm.json", "ref_i_oilpump.ipm.json"

PSI, LD, LQ, P, IM, VM = 0.1, 1e-3, 3e-3, 4, 200.0, 150.0      # psi_m / Ld = 100 A < Imax: MTPV exists


def analytic(Rs=0.0):
    return perf.PMMachine(analytic_flux_map(PSI, LD, LQ, P, 1.2 * IM), Rs, VM, IM)


def mtpa_exact(I):
    dL = LQ - LD
    i_d = (PSI - math.sqrt(PSI ** 2 + 8 * dL ** 2 * I ** 2)) / (4 * dL)
    i_q = math.sqrt(I ** 2 - i_d ** 2)
    return i_d, i_q, 1.5 * P * (PSI * i_q + (LD - LQ) * i_d * i_q)


def mtpv_exact(rpm):
    """Maximum torque on the flux circle |lambda| = Vmax / omega (Rs = 0)."""
    w = P * rpm * 2 * math.pi / 60
    lam = VM / w
    a, b = PSI / LD, 1 / LD - 1 / LQ
    ld = (a - math.sqrt(a * a + 8 * b * b * lam * lam)) / (4 * b)
    lq = math.sqrt(lam * lam - ld * ld)
    i_d, i_q = (ld - PSI) / LD, lq / LQ
    return i_d, i_q, 1.5 * P * (ld * i_q - lq * i_d)


def rpm_of(w_e):
    return w_e / P * 60 / (2 * math.pi)


# --- analytic machine ------------------------------------------------------------------------------------------

@pytest.mark.parametrize("I", [5.0, 50.0, 120.0, 200.0])
def test_mtpa_angle_and_torque(I):
    m = analytic()
    g, i_d, i_q, T = m.mtpa(I)
    ed, eq, eT = mtpa_exact(I)
    assert g == pytest.approx(math.degrees(math.atan2(-ed, eq)), rel=5e-3, abs=1e-4)
    assert T == pytest.approx(eT, rel=5e-3)
    assert (i_d, i_q) == pytest.approx((ed, eq), rel=1e-4, abs=1e-6)


def test_base_speed_and_corner_torque():
    m = analytic()
    ed, eq, eT = mtpa_exact(IM)
    nb = rpm_of(VM / math.hypot(PSI + LD * ed, LQ * eq))
    assert m.base_speed() == pytest.approx(nb, rel=5e-3)
    op = m.max_torque(0.999 * nb)
    assert op.region == "MTPA" and op.T_em == pytest.approx(eT, rel=5e-3)


def test_base_speed_with_resistance():
    """With Rs the base speed solves |Rs i + j omega lambda| = Vmax: check by direct evaluation."""
    m = analytic(Rs=0.05)
    nb = m.base_speed()
    _, i_d, i_q, _ = m.mtpa(IM)
    assert float(m.voltage(i_d, i_q, nb)) == pytest.approx(VM, rel=1e-9)
    assert nb < analytic().base_speed()


@pytest.mark.parametrize("rpm", [3000.0, 5000.0, 10000.0, 30000.0])
def test_mtpv_points(rpm):
    m = analytic()
    op = m.max_torque(rpm)
    ed, eq, eT = mtpv_exact(rpm)
    assert math.hypot(ed, eq) < IM
    assert op.region == "MTPV"
    assert op.T_em == pytest.approx(eT, rel=5e-3)
    assert (op.i_d, op.i_q) == pytest.approx((ed, eq), rel=5e-3)
    assert op.V == pytest.approx(VM, rel=1e-6)


def test_flux_weakening_point_on_both_limits():
    """Between base speed and MTPV onset: on the current circle and the voltage ellipse."""
    m = analytic()
    rpm = 1.5 * m.base_speed()
    op = m.max_torque(rpm)
    assert op.region == "FW"
    assert op.I == pytest.approx(IM, rel=1e-6) and op.V == pytest.approx(VM, rel=1e-6)
    # analytic FW point: intersection of the circle with the ellipse (Rs = 0), the larger-torque root
    w = P * rpm * 2 * math.pi / 60
    f = lambda i_d: (PSI + LD * i_d) ** 2 + (LQ * math.sqrt(IM ** 2 - i_d ** 2)) ** 2 - (VM / w) ** 2
    i_d = brentq(f, -IM, mtpa_exact(IM)[0])
    i_q = math.sqrt(IM ** 2 - i_d ** 2)
    assert op.T_em == pytest.approx(1.5 * P * (PSI * i_q + (LD - LQ) * i_d * i_q), rel=5e-3)


def test_mtpv_onset():
    """MTPV starts where the MTPV current reaches Imax (analytic onset to 0.5 %)."""
    m = analytic()
    n_on = brentq(lambda n: math.hypot(*mtpv_exact(n)[:2]) - IM, 1000, 50000)
    assert m.max_torque(0.995 * n_on).region == "FW"
    assert m.max_torque(1.005 * n_on).region == "MTPV"


def test_torque_request_min_current_brute_force():
    m = analytic()
    for rpm, T in [(500.0, 150.0), (3000.0, 50.0), (6000.0, 20.0)]:
        op = m.torque_request(T, rpm, shaft=False)
        I = np.linspace(0.5, IM, 1500)
        g = np.radians(np.linspace(0, 90, 3000))
        Ig, gg = np.meshgrid(I, g, indexing="ij")
        i_d, i_q = -Ig * np.sin(gg), Ig * np.cos(gg)
        w = P * rpm * 2 * math.pi / 60
        Tg = 1.5 * P * ((PSI + LD * i_d) * i_q - LQ * i_q * i_d)
        Vg = w * np.hypot(PSI + LD * i_d, LQ * i_q)
        Imin = float(np.min(np.where((Tg >= T) & (Vg <= VM), Ig, np.inf)))
        assert op.T_em == pytest.approx(T, rel=1e-5)
        assert op.V <= VM * (1 + 1e-6) and op.I <= IM
        assert op.I == pytest.approx(Imin, rel=2e-3)
        assert op.I <= Imin * (1 + 1e-6)


def test_torque_request_regions_and_infeasible():
    m = analytic()
    assert m.torque_request(100.0, 300.0, shaft=False).region == "MTPA"
    assert m.torque_request(100.0, 1500.0, shaft=False).region == "MTPA"            # MTPA current still fits
    assert m.torque_request(200.0, 1500.0, shaft=False).region == "FW"              # max at 1500 rpm: 210 N m
    assert m.torque_request(1.2 * mtpa_exact(IM)[2], 100.0, shaft=False) is None      # above corner torque
    assert m.torque_request(100.0, 6000.0, shaft=False) is None                       # above envelope
    z = m.torque_request(0.0, 1000.0, shaft=False)
    assert z.I == 0.0 and z.T_em == 0.0


def test_generating_request():
    m = analytic(Rs=0.02)
    op = m.torque_request(-100.0, 800.0, shaft=False)
    assert op.T_em == pytest.approx(-100.0, rel=1e-5)
    assert op.i_q < 0 and op.i_d <= 0
    assert op.P_shaft < 0 and op.P_in < 0 and 0 < op.efficiency < 1


def test_fixed_I_gamma_and_flags():
    m = analytic()
    op = m.point_I_gamma(150.0, 30.0, 4000.0)
    assert op.region == "fixed"
    assert op.i_d == pytest.approx(-75.0) and op.i_q == pytest.approx(150 * math.cos(math.radians(30)))
    assert op.gamma_deg == pytest.approx(30.0)
    assert op.current_ok and not op.voltage_ok
    assert m.point_I_gamma(250.0, 30.0, 100.0).current_ok is False


def test_power_balance_and_power_factor():
    m = analytic(Rs=0.03)
    op = m.point(-80.0, 120.0, 1200.0)
    assert op.P_in == pytest.approx(op.P_shaft + op.losses["total"], rel=1e-12)
    assert op.losses["copper"] == pytest.approx(1.5 * 0.03 * (80 ** 2 + 120 ** 2))
    pf = (op.v_d * op.i_d + op.v_q * op.i_q) / (op.V * op.I)
    assert op.power_factor == pytest.approx(pf)
    assert op.efficiency == pytest.approx(op.P_shaft / op.P_in)
    assert op.V_LL_rms == pytest.approx(op.V * math.sqrt(1.5))


def test_imax_beyond_map_rejected():
    with pytest.raises(ValueError, match="exceeds the flux map"):
        perf.PMMachine(analytic_flux_map(PSI, LD, LQ, P, 150.0), 0.0, VM, IM)


def test_dispatch():
    assert "pm" in perf._MACHINES
    with pytest.raises(ValueError, match="No performance model"):
        perf.machine_model(None, kind="induction")


def test_v_max():
    d = MotorDesign.load(BENCH / REF_V)
    assert perf.v_max(d) == pytest.approx(0.95 * 500 / math.sqrt(3))


# --- reference motors --------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def machines():
    s = FluxMapSettings(n_id=11, n_iq=11, n_theta=3)
    return {f: perf.machine_model(MotorDesign.load(BENCH / f), map_settings=s, cache=False) for f in (REF_V, REF_I)}


def test_reference_motor_consistency(machines):
    for f, m in machines.items():
        d = MotorDesign.load(BENCH / f)
        assert m.Rs == pytest.approx(derived(d).winding.Rs_ohm)
        nb = m.base_speed()
        assert 0 < nb < d.operating.speed_max_rpm
        lo, hi = m.max_torque(0.9 * nb), m.max_torque(1.5 * nb)
        assert lo.region == "MTPA" and lo.I == pytest.approx(m.Imax)
        assert hi.V == pytest.approx(m.Vmax, rel=1e-6) and hi.T_em < lo.T_em
        assert hi.region in ("FW", "MTPV")
        top = m.max_torque(d.operating.speed_max_rpm)
        assert top.V == pytest.approx(m.Vmax, rel=1e-6) and top.T_em > 0
        # shaft torque request: loss drag included
        T = 0.3 * lo.T_em
        op = m.torque_request(T, 0.8 * nb)
        assert op.T_shaft == pytest.approx(T, rel=1e-6)
        assert op.T_em > op.T_shaft
        assert op.P_in == pytest.approx(op.P_shaft + op.losses["total"], rel=1e-9)
        assert 0.5 < op.efficiency < 1.0


def test_reference_max_torque_is_on_a_limit(machines):
    """Above base speed the maximum lies on the voltage limit (no interior optimum)."""
    for m in machines.values():
        nb = m.base_speed()
        for k in (1.2, 2.0, 3.0, 4.0):
            op = m.max_torque(k * nb)
            if op is not None:
                assert op.V == pytest.approx(m.Vmax, rel=1e-6)
                assert op.I <= m.Imax * (1 + 1e-9)
