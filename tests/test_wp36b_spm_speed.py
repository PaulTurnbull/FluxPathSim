"""WP36b (D127): surface-magnet speed — at least 5 rotor cells, the small 5 x 7 x 5 flux map for surface magnets,
and the control mode "id0" (id = 0 below base speed, field weakening above)."""

import math
from pathlib import Path

import numpy as np
import pytest

from fluxpathsim import api, fluxmap
from fluxpathsim import performance as perf
from fluxpathsim.fluxmap import FluxMapSettings, analytic_flux_map, default_settings, map_key
from fluxpathsim.mec.rotor_networks import SPM_MIN_CELLS, spm_cells
from fluxpathsim.model import MotorDesign

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
RPM = 2 * math.pi / 60


def load(name):
    return MotorDesign.load(BENCH / name)


def with_operating(d, **kw):
    return d.model_copy(update={"operating": d.operating.model_copy(update=kw)})


# ---- rotor cells ---------------------------------------------------------------------------------------------

@pytest.mark.parametrize("two_theta_over_quarter", [0.5, 2.0, 4.4, 5.4, 6.6, 9.0, 13.2, 20.0])
def test_spm_cells_rule(two_theta_over_quarter):
    tau = math.radians(30.0)
    theta = two_theta_over_quarter * (tau / 4) / 2
    n = spm_cells(theta, tau)
    assert n % 2 == 1 and n >= SPM_MIN_CELLS == 5
    assert n >= round(two_theta_over_quarter) - 1           # about a quarter slot pitch per cell
    assert 2 * theta / n <= 1.15 * tau / 4 or n == SPM_MIN_CELLS


def test_ref_s_has_five_cells():
    from fluxpathsim.mec.machine import machine_parts
    sp, rp = machine_parts(load("ref_s_servo.ipm.json"), saturable=False)
    assert rp.info["n_cap"] == 5 and len(rp.net.nodes) == 117          # 177 with the D125 floor of 9


# ---- default maps and keys -----------------------------------------------------------------------------------

def test_default_settings_by_topology():
    s = default_settings(load("ref_s_servo.ipm.json"))
    assert (s.n_id, s.n_iq, s.n_theta) == (5, 7, 5)
    v = default_settings(load("ref_v_prius2004.ipm.json"))
    assert v == FluxMapSettings() and (v.n_id, v.n_iq, v.n_theta) == (21, 21, 5)
    assert default_settings() == FluxMapSettings()


def test_keys_ipm_unchanged_spm_versioned(monkeypatch):
    v, s = load("ref_v_prius2004.ipm.json"), load("ref_s_servo.ipm.json")
    assert map_key(v) == map_key(v, FluxMapSettings())                # IPM default = explicit 21 x 21 x 5
    assert map_key(s) == map_key(s, FluxMapSettings(n_id=5, n_iq=7))
    assert map_key(s) != map_key(s, FluxMapSettings())
    kv, ks = map_key(v), map_key(s)
    monkeypatch.setattr(fluxmap, "SPM_NETWORK_VERSION", fluxmap.SPM_NETWORK_VERSION + 1)
    assert map_key(v) == kv and map_key(s) != ks                     # the network revision keys SPM maps only


def test_small_map_shape_and_time():
    fm = fluxmap.flux_map(load("ref_s_servo.ipm.json"), cache=False)
    assert fm.id_A.shape == (6,) and fm.id_A[-1] > 0                  # 5 points to id = 0, one past it (Q8)
    assert fm.iterations.size == 6 * 7 * 5                            # 210 solves


# ---- id = 0 control on an analytic linear machine --------------------------------------------------------------

PSI, LD, LQ, P, IM, VM, RS = 0.08, 1.2e-3, 2.0e-3, 4, 100.0, 120.0, 0.05     # psi / Ld = 67 A < Imax: MTPV


def machines():
    fm = analytic_flux_map(PSI, LD, LQ, P, 1.2 * IM)
    return perf.PMMachine(fm, RS, VM, IM), perf.PMMachine(fm, RS, VM, IM, control_law="id0")


def test_law_and_mtpa():
    mt, z = machines()
    assert z.law(IM) == (0.0, 0.0, IM, pytest.approx(1.5 * P * PSI * IM, rel=1e-9))
    assert z.mtpa(IM) == mt.mtpa(IM)                       # mtpa() stays the true MTPA under either law
    assert mt.law(IM) == mt.mtpa(IM)
    assert mt.mtpa(IM)[1] < -1.0                           # this machine is salient: MTPA has id < 0
    with pytest.raises(ValueError):
        perf.PMMachine(z.fm, RS, VM, IM, control_law="maxwell")


def test_id0_base_speed_closed_form():
    _, z = machines()
    # |v| = Vmax at id = 0, iq = Imax: (w Lq I)^2 + (Rs I + w psi)^2 = Vmax^2
    a, b, c = (LQ * IM) ** 2 + PSI ** 2, 2 * RS * IM * PSI, (RS * IM) ** 2 - VM ** 2
    w = (-b + math.sqrt(b * b - 4 * a * c)) / (2 * a)
    assert z.base_speed() == pytest.approx(w / P / RPM, rel=1e-9)
    mt, _ = machines()
    assert mt.base_speed() != pytest.approx(z.base_speed(), rel=1e-3)


def test_id0_envelope():
    _, z = machines()
    nb = z.base_speed()
    below = z.max_torque(0.98 * nb)
    assert below.region == "id=0" and below.i_d == 0.0 and below.i_q == pytest.approx(IM)
    at = z.max_torque(nb * (1 + 1e-6))
    assert at.T_em == pytest.approx(below.T_em, rel=1e-4)                 # continuous at base speed
    fw = z.max_torque(1.5 * nb)
    assert fw.region == "FW" and fw.i_d < 0          # (torque may rise: this test machine is salient, Lq > Ld)
    assert fw.V == pytest.approx(VM, rel=1e-6) and fw.I == pytest.approx(IM, rel=1e-9)
    # the smallest -id that holds the voltage: a slightly smaller angle breaks the voltage limit
    g = math.radians(fw.gamma_deg - 1e-3)
    assert float(z.voltage(-IM * math.sin(g), IM * math.cos(g), 1.5 * nb)) > VM
    assert fw.T_em <= z._max_torque_search(1.5 * nb).T_em * (1 + 1e-7)
    hi = z.max_torque(8 * nb)
    assert hi is not None and hi.region == "MTPV"


def test_id0_torque_requests():
    _, z = machines()
    nb = z.base_speed()
    T = 0.5 * z.law(IM)[3]
    op = z.torque_request(T, 0.5 * nb, shaft=False)
    assert op.region == "id=0" and op.i_d == 0.0 and op.T_em == pytest.approx(T, rel=1e-9)
    fw = z.torque_request(T, 3 * nb, shaft=False)
    assert fw.region == "FW" and fw.i_d < 0 and fw.T_em == pytest.approx(T, rel=1e-6)
    gen = z.torque_request(-T, 0.5 * nb, shaft=False)
    assert gen.i_d == 0.0 and gen.i_q < 0 and gen.T_em == pytest.approx(-T, rel=1e-9)


# ---- schema, run, results ----------------------------------------------------------------------------------------

def test_schema_accepts_id0_and_defaults():
    d = load("ref_s_servo.ipm.json")
    assert d.operating.control == "envelope"               # Ref-S stays on MTPA (Q1)
    z = with_operating(d, control="id0")
    assert MotorDesign.model_validate_json(z.model_dump_json()).operating.control == "id0"
    assert perf.control_law(z) == "id0" and perf.control_law(d) == "mtpa"


def test_run_ref_s_id0():
    d = load("ref_s_servo.ipm.json")
    r = api.run(with_operating(d, control="id0"), api.RunOptions(cache=False))
    m = api.run(d, api.RunOptions(cache=False))
    assert r.mode == "id0" and r.rated.region == "id=0" and r.rated.i_d == 0.0
    assert m.rated.region == "MTPA" and m.rated.i_d < 0
    assert r.base_speed_rpm < m.base_speed_rpm             # Ref-S: 3610 vs 3772 rpm (MTPA uses a little -id)
    assert r.rated.T_em == pytest.approx(m.rated.T_em, rel=0.02)
    assert r.envelope.max_power_W == pytest.approx(m.envelope.max_power_W, rel=0.005)   # same FW above base
    flag = {f.code: f for f in r.flags}["reluctance_torque"]
    assert flag.value == pytest.approx({f.code: f for f in m.flags}["reluctance_torque"].value, rel=1e-9)
    assert r.timings["flux_map_s"] < 10                    # 210 solves (about 1 s on Paul's PC)


@pytest.mark.slow
@pytest.mark.parametrize("k", [1.0, 3.0])
def test_small_map_refinement_gate(k):
    """5 x 7 x 5 against 21 x 21 x 5 on Ref-S under id = 0, at 1 x and 3 x Imax (deep saturation)."""
    d = load("ref_s_servo.ipm.json")
    d = with_operating(d, control="id0", Imax_A=k * d.operating.Imax_A)
    small = perf.machine_model(d, cache=False)
    fine = perf.machine_model(d, map_settings=FluxMapSettings(), cache=False)
    assert small.fm.iterations.size == 210 and fine.fm.iterations.size == 2415
    rel = lambda a, b: abs(a / b - 1)
    assert rel(small.fm.psi_m, fine.fm.psi_m) < 5e-3
    assert rel(small.law(small.Imax)[3], fine.law(fine.Imax)[3]) < 5e-3
    assert rel(small.base_speed(), fine.base_speed()) < 5e-3
    nmax = d.operating.speed_max_rpm
    for n in np.linspace(500, nmax, 6):
        assert rel(small.max_torque(float(n)).T_shaft, fine.max_torque(float(n)).T_shaft) < 5e-3
    Tq = fine.law(fine.Imax)[3]
    for n in (1000.0, 3000.0, nmax):
        for f in (0.25, 0.75):
            a, b = small.torque_request(f * Tq, n), fine.torque_request(f * Tq, n)
            if a is None or b is None:                     # beyond the envelope at this speed: for both maps
                assert a is None and b is None
                continue
            assert abs(a.efficiency - b.efficiency) < 2e-3


# ---- window run settings -----------------------------------------------------------------------------------------

def test_run_settings_small_map_and_prefs():
    from fluxpathsim_gui.prefs import Preferences
    from fluxpathsim_gui.run import RunSettings
    s, v = load("ref_s_servo.ipm.json"), load("ref_v_prius2004.ipm.json")
    rs = RunSettings(grid_points=15, n_theta=3)
    assert rs.spm_small_map
    assert (rs.map_settings(s).n_id, rs.map_settings(s).n_iq, rs.map_settings(s).n_theta) == (5, 7, 3)
    assert (rs.map_settings(v).n_id, rs.map_settings(v).n_iq) == (15, 15)
    assert rs.map_settings() == FluxMapSettings(n_id=15, n_iq=15, n_theta=3)
    off = RunSettings(grid_points=15, n_theta=3, spm_small_map=False)
    assert off.map_settings(s).n_id == 15 and off.options(s).map_settings.n_iq == 15
    p = Preferences()
    p.run = off
    assert Preferences.from_dict(p.to_dict()).run.spm_small_map is False
    assert Preferences.from_dict({"run": {"grid_points": 21}}).run.spm_small_map is True     # older preference files


def test_control_choice_label():
    from fluxpathsim_gui.forms import CHOICE_LABELS
    assert "id0" in CHOICE_LABELS["operating.control"]
