"""D83: segmented magnet bottoms / tops in the rotor network (n_yoke, n_top; default 3 per face), so the flux
follows the network lines under and over the magnets. None or 0 gives the v1 network."""

import numpy as np
import pytest

from fluxpathsim import api
from fluxpathsim.fluxmap import averaging_positions
from fluxpathsim.mec import builder, machine

REF_V = "benchmarks/ref_v_prius2004.ipm.json"
REF_I = "benchmarks/ref_i_oilpump.ipm.json"


def lam(d, n, i_d=0.0, i_q=0.0, **kw):
    sp, rp = machine.machine_parts(d, saturable=True, n_yoke=n, n_top=n, **kw)
    pos = averaging_positions(sp, 3)
    v = [builder.flux_linkage(sp, rp, th, i_d, i_q) for th in pos]
    return np.mean([x.lambda_d for x in v]), np.mean([x.lambda_q for x in v]), rp


@pytest.mark.parametrize("path", [REF_V, REF_I])
def test_segmented_network_is_sound(path):
    d = api.load(path)
    pm0, _, rp0 = lam(d, None)
    pm, lq0, rp = lam(d, 4)
    assert len(rp.net.branches) > len(rp0.net.branches)
    assert abs(pm / pm0 - 1) < 0.06                   # same magnet flux to within a few percent
    assert abs(lq0) < 1e-3 * abs(pm)                  # no q flux at no load
    # every magnet-top node gets at least one pole-cap branch (no idle magnet segment)
    caps = {}
    for b in rp.net.branches:
        if b.name.startswith(("cap_r", "r.cap_r")):
            for n in (b.a, b.b):
                caps[n] = caps.get(n, 0) + 1
    tops = {n for b in rp.net.branches for n in (b.a, b.b) if n.startswith("T")}
    assert tops and all(caps.get(n, 0) >= 1 for n in tops)


def test_default_is_three_segments_and_zero_is_v1():
    d = api.load(REF_V)
    sp, rp = machine.machine_parts(d, saturable=True)
    assert rp.info["n_yoke"] == rp.info["n_top"] == 3 and rp.info["n_cap"] >= 13
    _, rp3 = machine.machine_parts(d, saturable=True, n_yoke=3, n_top=3)
    assert [b.name for b in rp.net.branches] == [b.name for b in rp3.net.branches]
    _, v1 = machine.machine_parts(d, saturable=True, n_yoke=0, n_top=0)
    _, v1b = machine.machine_parts(d, saturable=True, n_yoke=None, n_top=None)
    assert [b.name for b in v1.net.branches] == [b.name for b in v1b.net.branches]
    nodes = {n for b in v1.net.branches for n in (b.a, b.b)}
    assert "YC0" in nodes and not any(n.startswith(("T", "Y0")) for n in nodes)


def test_segments_must_match_and_raise_the_cap_grid():
    d = api.load(REF_V)
    sp = machine.machine_parts(d, saturable=True)[0]
    from fluxpathsim.mec.rotor_networks import rotor_part
    with pytest.raises(ValueError):
        rotor_part(d, sp, saturable=True, n_yoke=3, n_top=4)
    assert rotor_part(d, sp, saturable=True, n_yoke=0, n_top=4).info["n_cap"] >= 17


def test_helpers():
    from fluxpathsim.mec.segments import face_nodes, node_under_ray, ray_fraction
    fn = face_nodes("T", (0.0, 10.0), (4.0, 10.0), 4)
    assert [n for n, _ in fn] == ["T0", "T1", "T2", "T3"] and fn[0][1] == (0.5, 10.0)
    import math
    assert ray_fraction(math.atan2(1.0, 10.0), (0.0, 10.0), (4.0, 10.0)) == pytest.approx(0.25)
    assert node_under_ray(math.atan2(1.2, 10.0), (0.0, 10.0), (4.0, 10.0), ["T0", "T1", "T2", "T3"]) == "T1"
    assert node_under_ray(1.5, (0.0, 10.0), (4.0, 10.0), ["T0", "T1"]) == "T1"        # clamped


def test_cross_saturation_moves_towards_femm():
    """Prius q_1 (id 0, iq Imax): FEMM lambda_d 138.5 mWb (WP07 run); v1 92 mWb; segmented about 108."""
    d = api.load(REF_V)
    ld0, _, _ = lam(d, 0, 0.0, 198.930198)
    ld4, _, _ = lam(d, 4, 0.0, 198.930198)
    assert ld4 > ld0 + 0.010
