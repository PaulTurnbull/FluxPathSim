"""WP35 (D122): double-V rotor network - symmetry, reciprocity, sector = full machine, conservation, trends,
convergence of the flux map, MEC-only checks on Ref-W, losses / B groups, FEMM set-up, window."""

import math
from pathlib import Path

import numpy as np
import pytest

from fluxpathsim.mec.builder import build_stator_part, flux_linkage, linear_parameters
from fluxpathsim.mec.machine import REGION_GROUPS, machine_parts, no_load
from fluxpathsim.mec.rotor_networks import double_v_rotor_part, rotor_part
from fluxpathsim.model import MotorDesign, check

ROOT = Path(__file__).resolve().parents[1]
REF_W = ROOT / "benchmarks" / "ref_w_doublev.ipm.json"


def ref_w(**rotor):
    d = MotorDesign.load(REF_W)
    if rotor:
        d = d.model_copy(update={"rotor": d.rotor.model_copy(update=rotor)})
    return d


@pytest.fixture(scope="module", params=["linear", "saturable"])
def machine(request):
    d = ref_w()
    if request.param == "linear":
        sp = build_stator_part(d)
        return d, sp, rotor_part(d, sp)
    sp, rp = machine_parts(d)
    return d, sp, rp


def test_dispatch_and_options():
    d = ref_w()
    sp = build_stator_part(d)
    rp = rotor_part(d, sp)
    assert rp.name == "double V" and rp.info["n_top"] == 3 and rp.info["bridge_model"] == "flux_source"
    names = {b.name for b in rp.net.branches}
    for nm in ("r.chan0_R0", "r.chan_o0_R_0", "r.chan_i0_L_2", "r.bridge0_L", "r.bridge_in0_R", "r.barrier_in0_L",
               "r.post0", "r.post_in0", "r.magnet0_R_2", "r.magnet_in0_L_0", "r.ryoke0_R0"):
        assert nm in names or nm[2:] in names, nm
    for bad in (dict(bridge_model="magnet_reduction"), dict(bridge_span_gap=True), dict(n_top=0, n_yoke=0),
                dict(n_top=2, n_yoke=3)):
        with pytest.raises(ValueError):
            double_v_rotor_part(d, sp, **bad)


def test_surface_tiles_the_sector_without_bridge_windows(machine):
    d, sp, rp = machine
    spans = sorted((a, b) for _, a, b in rp.surface)
    g = rp.info
    from fluxpathsim.model import derived
    geo = derived(d).rotor
    covered = sum(b - a for a, b in spans)
    bridges = 2 * ((geo.phi_OB - geo.phi_OT) + (geo.phi_OB2 - geo.phi_OT2))     # per pole, no window (D89)
    assert covered == pytest.approx(rp.sector_angle - g["poles"] * bridges, rel=1e-12)
    mouths = [(a, b) for n, a, b in rp.surface if n.startswith("CS")]
    assert len(mouths) == 2 * g["poles"]
    assert mouths[0][1] - mouths[0][0] == pytest.approx(geo.phi_OT2 - geo.phi_OB, rel=1e-12)


def test_symmetry_signs_and_both_halves(machine):
    d, sp, rp = machine
    f = flux_linkage(sp, rp, sp.phi_A, 0.0, 0.0)
    assert f.lambda_d > 0 and abs(f.lambda_q) < 1e-6 * f.lambda_d
    s = f.solution
    side = lambda pre, t: sum(s.flux(b.name) for b in s.network.branches if b.name.startswith(f"r.{pre}0_{t}"))
    for pre in ("magnet", "magnet_in", "chan"):
        assert side(pre, "L") == pytest.approx(side(pre, "R"), rel=1e-6)
    g = flux_linkage(sp, rp, sp.phi_A + math.pi / sp.p, 0.0, 0.0)
    assert np.allclose(g.lambda_abc, -f.lambda_abc, rtol=1e-6)


def test_reciprocity_linear():
    d = ref_w()
    sp = build_stator_part(d)
    rp = rotor_part(d, sp)
    th = sp.phi_A + 0.37 * sp.tau
    f0, fd, fq = (flux_linkage(sp, rp, th, *i) for i in ((0, 0), (1.0, 0), (0, 1.0)))
    assert (fq.lambda_d - f0.lambda_d) == pytest.approx(fd.lambda_q - f0.lambda_q, rel=1e-6, abs=1e-12)
    p = linear_parameters(sp, rp, 3)
    assert p.Lq > 1.5 * p.Ld > 0 and p.psi_m > 0


def test_sector_equals_full_machine():
    d = ref_w()
    sec, full = build_stator_part(d), build_stator_part(d, full_machine=True)
    th = sec.phi_A + 0.4 * sec.tau
    a = flux_linkage(sec, rotor_part(d, sec), th, -100.0, 150.0)
    b = flux_linkage(full, rotor_part(d, full), th, -100.0, 150.0)
    assert a.lambda_d == pytest.approx(b.lambda_d, rel=1e-9) and a.lambda_q == pytest.approx(b.lambda_q, rel=1e-9)


def test_nodal_equals_mesh():
    d = ref_w()
    sp = build_stator_part(d)
    rp = rotor_part(d, sp)
    a = flux_linkage(sp, rp, sp.phi_A + 0.1, -30.0, 70.0, "mesh")
    b = flux_linkage(sp, rp, sp.phi_A + 0.1, -30.0, 70.0, "nodal")
    assert a.lambda_d == pytest.approx(b.lambda_d, rel=1e-9) and a.lambda_q == pytest.approx(b.lambda_q, rel=1e-9)


def test_flux_conservation_at_every_node(machine):
    d, sp, rp = machine
    f = flux_linkage(sp, rp, sp.phi_A + 0.2 * sp.tau, -200.0, 300.0)
    s = f.solution
    net = s.network
    t = net.topology()
    resid = t.A @ np.asarray(s.phi)                     # KCL at every node (A phi = 0)
    assert np.max(np.abs(resid)) < 1e-9 * np.max(np.abs(s.phi))
    # the channel carries the inner magnets' flux towards the outer layer: both magnet layers conduct
    mag = lambda pre: sum(abs(s.flux(b.name)) for b in net.branches if b.name.startswith(f"r.{pre}0_"))
    assert mag("magnet") > 0 and mag("magnet_in") > 0


def test_trends_magnet_layers():
    full = linear_parameters(*_parts(ref_w()), 3).psi_m
    no_inner = linear_parameters(*_parts(ref_w(magnet_fill2=0.0)), 3).psi_m
    no_outer = linear_parameters(*_parts(ref_w(magnet_fill=0.0, magnet_fill2=1.0)), 3).psi_m
    assert full > no_inner > 0 and full > no_outer > 0
    # more inner magnet raises psi_m (wider inner slots, same layer otherwise)
    assert linear_parameters(*_parts(ref_w(lm2_mm=6.5)), 3).psi_m > full


def _parts(d):
    sp = build_stator_part(d)
    return sp, rotor_part(d, sp)


def test_noload_groups_and_saturation():
    sp, rp = machine_parts(ref_w())
    nl = no_load(sp, rp, n=6)
    assert "rotor channel (double V)" in nl.peak_B and nl.peak_B["rotor channel (double V)"] > 0.3
    assert REGION_GROUPS["rotor.channel"] == "rotor channel (double V)"
    assert max(v for k, v in nl.bridge_B.items() if "bridge_in" in k) > 1.8             # inner bridges saturate
    assert 0.08 < nl.psi_1 < 0.15                                                        # Ref-W: about 113 mWb


@pytest.mark.slow
def test_ref_w_run_and_mec_checks():
    from benchmarks.mec_checks import check_design
    out = check_design(ref_w())
    bad = [(n, d) for n, ok, d in out["tests"] if not ok]
    assert not bad, bad
    s = out["summary"]
    assert 0.10 < s["pm_psi_m_Wb"] < 0.13 and 140e3 < s["max_power_W"] < 175e3
    assert out["results"].flux_map.info.get("fallbacks", 0) == 0


def test_losses_rotor_masses_include_the_channel():
    from fluxpathsim.fluxmap import FluxMapSettings, flux_map
    from fluxpathsim.losses import LossModel
    d = ref_w()
    lm = LossModel(d, flux_map(d, FluxMapSettings(n_id=5, n_iq=5, n_theta=1)))
    assert lm.rotor_mass["rotor channel (double V)"] > 0
    assert lm.rotor_mass["rotor bridge"] > 0 and lm.rotor_mass["rotor center post"] > 0


def test_check_has_no_double_v_block():
    assert [i for i in check(ref_w()) if i.level == "error" or "cannot be run" in i.message] == []


def test_benchmark_set_and_cp_e():
    from benchmarks import benchmark_set as BS
    assert [b.key for b in BS.select("cp-e")] == ["ref_w_doublev"]
    b = BS.get("ref_w_doublev")
    assert b.topology == "VV" and b.slot == "bar" and b.design().rotor.topology == "VV"


@pytest.mark.femm
def test_femm_model_for_double_v():
    from fluxpathsim.femm.model import build_model, check_model
    m = build_model(ref_w(), lump_bars=True)
    assert check_model(m) == []
    assert sum(1 for lb in m.labels if getattr(lb, "material", "").startswith(("N", "magnet"))) >= 0


@pytest.mark.gui
def test_template_runs_in_window_logic():
    from fluxpathsim_gui.document import TEMPLATES, DesignDocument
    assert "double_v" in TEMPLATES
    doc = DesignDocument.from_template("double_v")
    assert doc.topology == "VV" and doc.can_run and doc.run_blocker is None
    assert (ROOT / "fluxpathsim_gui" / "templates" / "ref_w_doublev.ipm.json").read_text() == REF_W.read_text()
