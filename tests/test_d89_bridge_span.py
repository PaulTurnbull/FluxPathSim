"""D89: no air-gap window over the bridge spans (rotor surface above the end barriers)."""

import math
from pathlib import Path

import pytest

from fluxpathsim import api
from fluxpathsim.mec import builder, machine
from fluxpathsim.model import derived

ROOT = Path(__file__).resolve().parents[1]
DESIGNS = ["benchmarks/ref_v_prius2004.ipm.json", "benchmarks/ref_i_oilpump.ipm.json",
           "benchmarks/ref_h_hairpin.ipm.json"]


def _spans(d, rp):
    g = derived(d).rotor
    psi, p_ot, p_ob = g.inputs.psi, g.phi_OT, g.phi_OB
    n = int(round(rp.sector_angle / (2 * psi)))
    return psi, p_ot, p_ob, n


def _covered(surface):
    iv = sorted((a, b) for _, a, b in surface)
    return iv


@pytest.mark.parametrize("path", DESIGNS)
def test_surface_skips_bridge_spans(path):
    d = api.load(ROOT / path)
    sp, rp = machine.machine_parts(d, saturable=True)
    assert rp.info["bridge_span_gap"] is False
    psi, p_ot, p_ob, n = _spans(d, rp)
    for _, a, b in rp.surface:
        for k in range(n):
            ck = 2 * psi * k
            for s0, s1 in ((ck - p_ob, ck - p_ot), (ck + p_ot, ck + p_ob)):
                assert min(b, s1) - max(a, s0) <= 1e-12, "a gap span overlaps a bridge span"
    # what is left tiles the sector exactly: total = sector - 2 n (phi_OB - phi_OT), no overlaps
    iv = _covered(rp.surface)
    for (a0, b0), (a1, b1) in zip(iv, iv[1:]):
        assert a1 >= b0 - 1e-12
    total = sum(b - a for a, b in iv)
    assert total == pytest.approx(rp.sector_angle - 2 * n * (p_ob - p_ot), rel=1e-12)


@pytest.mark.parametrize("path", DESIGNS)
def test_v1_tiling_kept_as_option(path):
    d = api.load(ROOT / path)
    sp, rp = machine.machine_parts(d, saturable=True, bridge_span_gap=True)
    assert rp.info["bridge_span_gap"] is True
    total = sum(b - a for _, a, b in rp.surface)
    assert total == pytest.approx(rp.sector_angle, rel=1e-12)


def test_fix_lowers_armature_reaction_not_magnet_flux():
    """Fix 1 raises lambda_d under negative id (less armature reaction) and lowers the small-current lambda_q
    (Prius, Ref-I); the no-load flux rises slightly (towards FEMM), by under 6 % at one position."""
    for path in DESIGNS[:2]:
        d = api.load(ROOT / path)
        sp, rp = machine.machine_parts(d, saturable=True)
        _, rp1 = machine.machine_parts(d, saturable=True, bridge_span_gap=True)
        Imax = d.operating.Imax_A
        th = 0.0
        new = builder.flux_linkage(sp, rp, th, -0.5 * Imax, 0.25 * Imax)
        old = builder.flux_linkage(sp, rp1, th, -0.5 * Imax, 0.25 * Imax)
        assert new.lambda_d > old.lambda_d
        q_new = builder.flux_linkage(sp, rp, th, 0.0, 0.1 * Imax).lambda_q
        q_old = builder.flux_linkage(sp, rp1, th, 0.0, 0.1 * Imax).lambda_q
        assert q_new < q_old
        p_new = builder.flux_linkage(sp, rp, th, 0.0, 0.0).lambda_d
        p_old = builder.flux_linkage(sp, rp1, th, 0.0, 0.0).lambda_d
        assert 0.0 < p_new / p_old - 1 < 0.06
