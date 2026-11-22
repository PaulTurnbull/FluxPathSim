"""WP12: V-rotor network (linear): symmetry, V(180 deg, no post) = bar, center post, bridge models, trends."""

import math
from pathlib import Path

import numpy as np
import pytest

from fluxpathsim.mec.builder import build_stator_part, flux_linkage, linear_parameters
from fluxpathsim.mec.rotor_networks import rotor_part
from fluxpathsim.model import MotorDesign, _magnet_state, derived

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"


def prius(**rotor):
    d = MotorDesign.load(BENCH / "ref_v_prius2004.ipm.json")
    if rotor:
        data = d.model_dump()
        data["rotor"].update(rotor)
        d = MotorDesign.model_validate(data)
    return d


def as_bar(d, wm_bar):
    data = d.model_dump()
    r = data["rotor"]
    data["rotor"] = dict(topology="I", lm_mm=r["lm_mm"], wm_mm=wm_bar, magnet_fill=r["magnet_fill"],
                         dm_mm=r["dm_mm"], tb_mm=r["tb_mm"], Dsh_mm=r["Dsh_mm"])
    return MotorDesign.model_validate(data)


DESIGNS = {"prius": lambda: prius(), "prius_with_post": lambda: prius(tc_mm=2.0),
           "prius_120deg": lambda: prius(alpha_deg=120.0, wm_mm=16.0)}


@pytest.fixture(params=list(DESIGNS), scope="module")
def machine(request):
    d = DESIGNS[request.param]()
    sp = build_stator_part(d)
    return d, sp, rotor_part(d, sp)


def lp(d, n=3, **kw):
    sp = build_stator_part(d)
    return linear_parameters(sp, rotor_part(d, sp, **kw), n_theta=n)


# ---- V at 180 deg without a center post reduces to the bar (spec WP12: within 2 %) -------------------------

@pytest.mark.parametrize("bridge_model", ["flux_source", "magnet_reduction"])
def test_v180_no_post_equals_bar(bridge_model):
    v = prius(alpha_deg=180.0, tc_mm=0.0, wm_mm=17.0)
    b = as_bar(v, 34.0)
    gv, gb = derived(v).rotor, derived(b).rotor
    assert gv.corners.OT == pytest.approx(gb.corners.OT) and gv.regions["bridge"] == gb.regions["bridge"]
    pv, pb = lp(v, bridge_model=bridge_model), lp(b, bridge_model=bridge_model)
    for attr in ("psi_m", "Ld", "Lq"):
        assert getattr(pv, attr) == pytest.approx(getattr(pb, attr), rel=0.02)
    assert pv.psi_m == pytest.approx(pb.psi_m, rel=1e-3)                      # actually much closer


# ---- symmetry, signs, reciprocity (as WP11) ---------------------------------------------------------------

def test_symmetry_and_signs(machine):
    d, sp, rp = machine
    f = flux_linkage(sp, rp, sp.phi_A, 0.0, 0.0)
    assert f.lambda_d > 0 and abs(f.lambda_q) < 1e-9 * f.lambda_d
    s = f.solution
    side = lambda t: sum(s.flux(b.name) for b in s.network.branches if b.name.startswith(f"r.magnet0_{t}"))
    assert side("L") == pytest.approx(side("R"), rel=1e-9)                     # both halves alike (D83 segments)
    g = flux_linkage(sp, rp, sp.phi_A + math.pi / sp.p, 0.0, 0.0)
    assert np.allclose(g.lambda_abc, -f.lambda_abc, rtol=1e-9)
    t = lambda x: 1.5 * sp.p * (x.lambda_d * x.i_dq[1] - x.lambda_q * x.i_dq[0])
    tp, tn = t(flux_linkage(sp, rp, sp.phi_A, -50.0, 100.0)), t(flux_linkage(sp, rp, sp.phi_A, -50.0, -100.0))
    assert tp > 0 and tn == pytest.approx(-tp, rel=1e-9)


def test_reciprocity_and_linearity(machine):
    d, sp, rp = machine
    th = sp.phi_A + 0.37 * sp.tau
    f0, fd, fq = (flux_linkage(sp, rp, th, *i) for i in ((0, 0), (1.0, 0), (0, 1.0)))
    assert (fq.lambda_d - f0.lambda_d) == pytest.approx(fd.lambda_q - f0.lambda_q, rel=1e-6, abs=1e-12)
    a, b = linear_parameters(sp, rp, 3), linear_parameters(sp, rp, 3, i_test=50.0)
    assert a.Ld == pytest.approx(b.Ld, rel=1e-9) and a.Lq == pytest.approx(b.Lq, rel=1e-9)


def test_saliency(machine):
    d, sp, rp = machine
    p = linear_parameters(sp, rp, 3)
    assert p.Lq > 2.0 * p.Ld > 0


def test_sector_equals_full_machine():
    d = prius()
    sec, full = build_stator_part(d), build_stator_part(d, full_machine=True)
    th = sec.phi_A + 0.4 * sec.tau
    a = flux_linkage(sec, rotor_part(d, sec), th, -100.0, 150.0)
    b = flux_linkage(full, rotor_part(d, full), th, -100.0, 150.0)
    assert a.lambda_d == pytest.approx(b.lambda_d, rel=1e-9) and a.lambda_q == pytest.approx(b.lambda_q, rel=1e-9)


def test_nodal_equals_mesh(machine):
    d, sp, rp = machine
    a = flux_linkage(sp, rp, sp.phi_A + 0.1, -30.0, 70.0, "mesh")
    b = flux_linkage(sp, rp, sp.phi_A + 0.1, -30.0, 70.0, "nodal")
    assert a.lambda_d == pytest.approx(b.lambda_d, rel=1e-9) and a.lambda_q == pytest.approx(b.lambda_q, rel=1e-9)


# ---- center post and bridge treatments ---------------------------------------------------------------------

def test_post_flux_and_magnet_reduction_strip():
    d = prius(tc_mm=2.0)
    sp = build_stator_part(d)
    s = flux_linkage(sp, rotor_part(d, sp), sp.phi_A, 0, 0).solution
    kst, L = 0.94, 83.56e-3
    assert s.flux("r.post0") == pytest.approx(2.0 * 2.0e-3 * L * kst)            # B_sat tc L kst, cap -> yoke
    assert s.flux("r.bridge0_L") == pytest.approx(2.0 * 1.5e-3 * L * kst)
    rp = rotor_part(d, sp, bridge_model="magnet_reduction", bridge_ratio=None)
    Br = _magnet_state(d).Br_T
    w = (18.9e-3 - 2.0 / Br * (1.5e-3 + 1.0e-3) * kst)                          # per magnet: tb + tc/2
    assert rp.info["magnet_width_m"] == pytest.approx(w)
    names = {b.name for b in rp.net.branches}
    assert not any(n.startswith(("post", "bridge")) for n in names)


def test_no_post_has_no_post_branch():
    d = prius(tc_mm=0.0)
    rp = rotor_part(d, build_stator_part(d))
    assert not any(b.name.startswith("post") for b in rp.net.branches)


def test_bridge_models_agree_and_linear_shorts(machine):
    d, sp, rp = machine
    fs = linear_parameters(sp, rp, 3)
    mr = linear_parameters(sp, rotor_part(d, sp, bridge_model="magnet_reduction", bridge_ratio=None), 3)
    li = linear_parameters(sp, rotor_part(d, sp, bridge_model="linear"), 3)
    assert mr.psi_m == pytest.approx(fs.psi_m, rel=0.005) and mr.Lq == pytest.approx(fs.Lq, rel=1e-3)
    assert li.psi_m < 0.8 * fs.psi_m


# ---- trends and sanity -------------------------------------------------------------------------------------------

def test_post_and_angle_trends():
    base = lp(prius(tc_mm=2.0))
    assert lp(prius(tc_mm=0.0)).psi_m > base.psi_m                             # post leaks magnet flux
    assert lp(prius(tc_mm=3.0)).psi_m < base.psi_m
    assert lp(prius(tc_mm=2.0, magnet_fill=0.5)).psi_m == pytest.approx(base.psi_m / 2, rel=0.03)
    assert lp(prius(magnet_fill=0.0)).psi_m == pytest.approx(0.0, abs=1e-9)


def hand_psi_m(d) -> float:
    """Magnet + Carter gap per pole; saturated bridges and post (2.0 T) as fixed leakage; barrier leakage
    ignored; rectangular field over the pole-cap arc; psi_m = kw1 Nph Phi_1."""
    der = derived(d)
    g, s = der.rotor, d.stator
    m = _magnet_state(d)
    L, r, p = s.L_mm * 1e-3, (s.Dsi_mm - s.g_mm) / 2e3, d.winding.poles // 2
    Am = g.magnet_face_mm * 1e-3 * L
    leak = 2.0 * L * d.materials.kst * (2 * g.regions["bridge"].width_mm + g.inputs.tc) * 1e-3 * g.inputs.fill
    Ag = 2 * g.phi_OT * r * L
    Phi_g = (m.Br_T * Am - leak) / (1 + m.mu_r * Am * s.g_mm * 1e-3 * der.carter / (g.inputs.lm * 1e-3 * Ag))
    B1 = 4 / math.pi * Phi_g / Ag * math.sin(g.phi_OT / g.inputs.psi * math.pi / 2)
    return der.winding.kw1 * d.winding.Nph * 2 * B1 * r * L / p


def test_psi_m_vs_hand_estimate(machine):
    d, sp, rp = machine
    assert linear_parameters(sp, rp, 3).psi_m == pytest.approx(hand_psi_m(d), rel=0.15)


def test_prius_linear_values_recorded():
    """Linear values for the record. CP4 reviewed psi_m 0.2175 Wb with N38UH; since CP5 Ref-V uses N28EH (D51),
    which changes psi_m only (Ld, Lq do not depend on Br in the linear model). D89 (no gap window over the bridge
    spans): v1 tiling gave 0.1785 Wb, 2.310 mH, 6.941 mH."""
    p = lp(prius())
    assert p.psi_m == pytest.approx(0.1823, rel=0.005)             # Ref-V from ORNL Fig. 21 (D45), N28EH (D51), D89
    assert p.Ld == pytest.approx(2.079e-3, rel=0.01) and p.Lq == pytest.approx(5.876e-3, rel=0.01)
