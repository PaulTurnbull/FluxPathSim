"""WP19: torque-speed envelope (MTPA / FW / MTPV regions, base speed, max power) and efficiency map."""

import math
import time
from pathlib import Path

import numpy as np
import pytest
from scipy.optimize import brentq

from fluxpathsim import performance as perf
from fluxpathsim.fluxmap import FluxMapSettings, analytic_flux_map
from fluxpathsim.model import MotorDesign

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
REF_V, REF_I = "ref_v_prius2004.ipm.json", "ref_i_oilpump.ipm.json"
PSI, LD, LQ, P, IM, VM = 0.1, 1e-3, 3e-3, 4, 200.0, 150.0


def analytic(Rs=0.0):
    return perf.PMMachine(analytic_flux_map(PSI, LD, LQ, P, 1.2 * IM), Rs, VM, IM)


def exact_max_torque(rpm):
    """Analytic envelope of the linear machine with Rs = 0: MTPA, FW (circle x ellipse), MTPV."""
    dL = LQ - LD
    i_d = (PSI - math.sqrt(PSI ** 2 + 8 * dL ** 2 * IM ** 2)) / (4 * dL)
    i_q = math.sqrt(IM ** 2 - i_d ** 2)
    T = lambda a, b: 1.5 * P * (PSI * b + (LD - LQ) * a * b)
    w = P * rpm * 2 * math.pi / 60
    if rpm == 0 or w * math.hypot(PSI + LD * i_d, LQ * i_q) <= VM:
        return T(i_d, i_q), "MTPA"
    lam = VM / w
    a, b = PSI / LD, 1 / LD - 1 / LQ
    ld = (a - math.sqrt(a * a + 8 * b * b * lam * lam)) / (4 * b)
    lq = math.sqrt(lam * lam - ld * ld)
    vd, vq = (ld - PSI) / LD, lq / LQ
    if math.hypot(vd, vq) <= IM:
        return 1.5 * P * (ld * vq - lq * vd), "MTPV"
    f = lambda x: (PSI + LD * x) ** 2 + (LQ * math.sqrt(IM ** 2 - x ** 2)) ** 2 - lam ** 2
    x = brentq(f, -IM, i_d)
    return T(x, math.sqrt(IM ** 2 - x ** 2)), "FW"


def test_analytic_envelope():
    m = analytic()
    rpm = np.linspace(0, 12000, 41)
    env = perf.envelope(m, rpm)
    for r, op in zip(rpm, env.points):
        T, reg = exact_max_torque(r)
        assert op.T_em == pytest.approx(T, rel=5e-3)
        if reg != "MTPA" or r < 0.99 * env.base_speed_rpm:
            assert op.region == reg or (reg == "MTPA" and op.region == "FW" and abs(r - env.base_speed_rpm) < 1)
    assert env.region[0] == "MTPA" and env.region[-1] == "MTPV"
    assert "FW" in env.region


def test_analytic_boundaries_and_max_power():
    m = analytic()
    env = perf.envelope(m, rpm_max=12000, n=61)
    dL = LQ - LD
    i_d = (PSI - math.sqrt(PSI ** 2 + 8 * dL ** 2 * IM ** 2)) / (4 * dL)
    i_q = math.sqrt(IM ** 2 - i_d ** 2)
    nb = VM / math.hypot(PSI + LD * i_d, LQ * i_q) / P * 60 / (2 * math.pi)
    assert env.base_speed_rpm == pytest.approx(nb, rel=5e-3)
    assert env.boundaries["FW"] == pytest.approx(nb, rel=5e-3)

    def mtpv_I(n):
        w = P * n * 2 * math.pi / 60
        lam = VM / w
        a, b = PSI / LD, 1 / LD - 1 / LQ
        ld = (a - math.sqrt(a * a + 8 * b * b * lam * lam)) / (4 * b)
        return math.hypot((ld - PSI) / LD, math.sqrt(lam * lam - ld * ld) / LQ)

    n_on = brentq(lambda n: mtpv_I(n) - IM, 1000, 50000)
    assert env.boundaries["MTPV"] == pytest.approx(n_on, rel=5e-3)
    # max power: dense analytic scan
    rr = np.linspace(100, 12000, 4000)
    Pa = np.array([exact_max_torque(r)[0] * r * 2 * math.pi / 60 for r in rr])
    assert env.max_power_W == pytest.approx(Pa.max(), rel=5e-3)


def test_envelope_arrays_and_table():
    env = perf.envelope(analytic(), rpm_max=6000, n=7)
    assert env.T_shaft.shape == (7,) and len(env.region) == 7 and len(env.table()) == 7
    assert np.all(np.diff(env.T_em) <= 1e-9)                        # non-increasing with speed
    assert np.all(env.V <= VM * (1 + 1e-6)) and np.all(env.I <= IM * (1 + 1e-9))
    with pytest.raises(ValueError):
        perf.envelope(analytic())


def test_analytic_efficiency_map_copper_only():
    """No iron or mechanical loss: efficiency = P / (P + 3/2 Rs I^2) at the minimum-current point."""
    Rs = 0.02
    m = analytic(Rs)
    em = perf.efficiency_map(m, rpm=[500.0, 1500.0, 3000.0], torque=[20.0, 80.0, 200.0, 320.0])
    for b, r in enumerate(em.rpm):
        for a, T in enumerate(em.torque):
            if T > em.T_max[b]:
                assert np.isnan(em.efficiency[a, b])
                continue
            P_ = T * r * 2 * math.pi / 60
            assert em.efficiency[a, b] == pytest.approx(P_ / (P_ + 1.5 * Rs * em.I[a, b] ** 2), rel=1e-9)
            op = m.torque_request(T, r)
            # the fast map (WP40, D135) solves the voltage-limit points exactly; the v1 search approximates them
            assert em.I[a, b] == pytest.approx(op.I, rel=1e-4) and em.I[a, b] <= op.I * (1 + 1e-6)
    assert em.info["unsolved_inside_envelope"] == 0
    assert em.region[0, 0] == "MTPA" and "FW" in set(em.region[:, 1]) | set(em.region[:, 2])
    e, r, T = em.peak()
    assert e == np.nanmax(em.efficiency)
    ex = perf.efficiency_map(m, rpm=[500.0, 1500.0, 3000.0], torque=[20.0, 80.0, 200.0, 320.0], method="exact")
    for b, r in enumerate(ex.rpm):                                 # the v1 algorithm, kept as the reference
        for a, T in enumerate(ex.torque):
            if np.isfinite(ex.I[a, b]):
                assert ex.I[a, b] == pytest.approx(m.torque_request(T, r).I)


@pytest.fixture(scope="module")
def machines():
    out = {}
    for f in (REF_V, REF_I):
        d = MotorDesign.load(BENCH / f)
        out[f] = (d, perf.machine_model(d, cache=False))             # default 21 x 21 x 5 maps
    return out


def test_envelope_50_speeds_under_2s(machines):
    """Plan: 50-speed envelope in under 2 s from cached maps (incl. losses at every point)."""
    for d, m in machines.values():
        t = time.perf_counter()
        env = perf.envelope(m, rpm_max=d.operating.speed_max_rpm, n=50, refine=False)
        assert time.perf_counter() - t < 2.0
        assert all(p is not None for p in env.points)


def test_reference_envelopes(machines):
    for d, m in machines.values():
        env = perf.envelope(m, rpm_max=d.operating.speed_max_rpm, n=25)
        assert env.region[0] == "MTPA" and env.region[-1] in ("FW", "MTPV")
        assert np.all(np.diff(env.T_em) <= 1e-6 * env.T_em[0])
        assert np.all(env.V <= m.Vmax * (1 + 1e-6)) and np.all(env.I <= m.Imax * (1 + 1e-9))
        assert 0 < env.base_speed_rpm < d.operating.speed_max_rpm
        assert env.max_power_W >= np.nanmax(env.P_shaft) - 1e-6
        assert np.all(env.T_shaft[1:] < env.T_em[1:])                 # loss drag above standstill
        hi = [p for p in env.points if p.region != "MTPA"]
        assert all(p.V == pytest.approx(m.Vmax, rel=1e-6) for p in hi)


def test_reference_efficiency_maps(machines):
    for d, m in machines.values():
        em = perf.efficiency_map(m, rpm_max=d.operating.speed_max_rpm, n_speed=6, n_torque=6)
        assert em.info["unsolved_inside_envelope"] == 0
        assert np.isfinite(em.efficiency).all()                     # filled to the envelope (D135)
        assert np.all(em.efficiency[0] == 0) and np.all(em.efficiency[:, 0] == 0)    # no shaft power
        inside = np.isfinite(em.efficiency) & (em.T_grid > 0) & (em.rpm[None, :] > 0)
        assert inside.sum() >= 10
        assert np.all((em.efficiency[inside] > 0.3) & (em.efficiency[inside] < 0.99))
        tot = sum(em.losses[k] for k in ("copper", "stator_teeth", "stator_yoke", "rotor_iron", "mechanical"))
        assert np.allclose(tot[inside], em.losses["total"][inside], rtol=1e-9)
        e, r, T = em.peak()
        assert 0.85 < e < 0.99
