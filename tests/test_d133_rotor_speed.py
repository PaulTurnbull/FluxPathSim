"""D133: rotor surface-speed design check (structural rule of thumb until a stress model exists).

Above 100 m/s at maximum speed: fillets in the magnet slots and a structural FEA recommended (fatigue). Above
120 m/s: risk of structural failure, structural FEA required. Surface magnets: same limits, retention wording.
"""

import math

import pytest

from benchmarks import benchmark_set as BS
from fluxpathsim import api
from fluxpathsim.fluxmap import FluxMapSettings
from fluxpathsim.model import derived
from fluxpathsim.results import (ROTOR_SPEED_FAILURE_MPS, ROTOR_SPEED_FATIGUE_MPS, _rotor_speed_flag,
                                 rotor_surface_speed_mps)

FAST = api.RunOptions(map_settings=FluxMapSettings(n_id=9, n_iq=9, n_theta=3), noload_positions=24, cache=False)


def at_speed(d, v_mps):
    """Copy of design d with the maximum speed set for a rotor surface speed of v_mps."""
    d2 = d.model_copy(deep=True)
    d2.operating.speed_max_rpm = v_mps * 60.0 / (math.pi * derived(d).Dr_mm * 1e-3)
    return d2


def test_surface_speed_formula():
    d = BS.load("ref_v_prius2004")
    v = rotor_surface_speed_mps(d)
    assert v == pytest.approx(math.pi * derived(d).Dr_mm / 1000 * d.operating.speed_max_rpm / 60, rel=1e-12)
    assert v == pytest.approx(50.4, abs=0.1)                  # Prius: 160.4 mm at 6000 rpm


def test_thresholds_ipm():
    d = BS.load("ref_v_prius2004")
    assert _rotor_speed_flag(at_speed(d, 99.0)) is None
    assert _rotor_speed_flag(at_speed(d, ROTOR_SPEED_FATIGUE_MPS)) is None      # "exceeds": strictly above
    f = _rotor_speed_flag(at_speed(d, 110.0))
    assert f.level == "warning" and f.code == "rotor_speed"
    assert f.value == pytest.approx(110.0) and f.limit == ROTOR_SPEED_FATIGUE_MPS
    assert "fillets in the magnet slots" in f.message and "fatigue" in f.message
    assert _rotor_speed_flag(at_speed(d, ROTOR_SPEED_FAILURE_MPS)).limit == ROTOR_SPEED_FATIGUE_MPS
    f = _rotor_speed_flag(at_speed(d, 125.0))
    assert f.level == "warning" and f.limit == ROTOR_SPEED_FAILURE_MPS
    assert "risk of structural failure" in f.message and "required" in f.message


def test_thresholds_spm_wording():
    d = BS.load("ref_s_servo")
    f = _rotor_speed_flag(at_speed(d, 110.0))
    assert f is not None and "sleeve" in f.message and "magnet slots" not in f.message
    f = _rotor_speed_flag(at_speed(d, 130.0))
    assert "sleeve" in f.message and "structural failure" in f.message


def test_reference_designs():
    """Ref-H / Ref-W (148.6 mm at 14,000 rpm, about 109 m/s) get the fatigue warning; the Prius does not."""
    assert _rotor_speed_flag(BS.load("ref_v_prius2004")) is None
    for name in ("ref_h_hairpin", "ref_w_doublev"):
        f = _rotor_speed_flag(BS.load(name))
        assert f is not None and f.limit == ROTOR_SPEED_FATIGUE_MPS and f.value == pytest.approx(108.9, abs=0.1)


def test_flag_in_a_run():
    d = at_speed(BS.load("ref_i_oilpump"), 125.0)
    res = api.run(d, FAST)
    f = {x.code: x for x in res.flags}["rotor_speed"]
    assert f.limit == ROTOR_SPEED_FAILURE_MPS
    assert "rotor_speed" not in {x.code for x in api.run(BS.load("ref_i_oilpump"), FAST).flags}
