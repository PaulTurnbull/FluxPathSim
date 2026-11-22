"""WP36 (D125): surface-magnet inner rotor ("SPM") - geometry, closed-form psi_m, Ld ~ Lq, torque at id = 0,
network conservation and symmetry, the flux-map id > 0 extension, flags, exports, benchmark and window."""

import math
from pathlib import Path

import numpy as np
import pytest

from fluxpathsim.geometry.rotor import (MIN_IRON_MM, SurfaceTopology, build_rotor, check_rotor, spm_inputs,
                                    stamping_issues, thin_sections)
from fluxpathsim.mec.builder import build_stator_part, flux_linkage, linear_parameters
from fluxpathsim.mec.machine import machine_parts, no_load
from fluxpathsim.mec.rotor_networks import rotor_part, spm_cells, surface_rotor_part
from fluxpathsim.model import MotorDesign, SurfaceRotor, _magnet_state, check, derived, spm_gap_mm

ROOT = Path(__file__).resolve().parents[1]
REF_S = ROOT / "benchmarks" / "ref_s_servo.ipm.json"


def ref_s(**rotor):
    d = MotorDesign.load(REF_S)
    if rotor:
        d = d.model_copy(update={"rotor": d.rotor.model_copy(update=rotor)})
    return d


def fixed_stator(d):
    """Ref-S's tooth width and yoke height pinned (the S3 defaults change with the magnet arc)."""
    der = derived(ref_s())
    return d.model_copy(update={"stator": d.stator.model_copy(update={"wt_mm": der.wt_mm, "hy_mm": der.hy_mm})})


def with_overrides(d, **kw):
    return d.model_copy(update={"overrides": d.overrides.model_copy(update=kw)})


# ---- inputs and geometry --------------------------------------------------------------------------------------

def test_schema_and_magnet_fill_property():
    r = SurfaceRotor(lm_mm=3.0)
    assert r.topology == "SPM" and r.pole_arc == 0.8 and r.magnetization == "radial" and r.sleeve_mm == 0.0
    assert r.magnet_fill == 1.0 and "magnet_fill" not in r.model_dump()
    for bad in (dict(pole_arc=0.0), dict(pole_arc=1.01), dict(sleeve_mm=-0.1), dict(magnetization="axial")):
        with pytest.raises(Exception):
            SurfaceRotor(lm_mm=3.0, **bad)
    d = ref_s()
    assert MotorDesign.from_json(d.to_json()) == d


def test_geometry_hand_areas_and_radii():
    r = spm_inputs(60.0, 20.0, 50.0, 8, 4.0, 0.75, sleeve=0.5)
    g = build_rotor(r)
    sm = g.spm
    assert sm.Rm == pytest.approx(29.5) and sm.Rbi == pytest.approx(25.5) and g.R_iron_mm == pytest.approx(25.5)
    th = 0.75 * math.pi / 8
    assert sm.theta_m == pytest.approx(th)
    assert g.magnet_area_mm2 == pytest.approx(th * (29.5 ** 2 - 25.5 ** 2), rel=1e-12)
    # iron + magnet + air between magnets = the annulus Rsh .. Rm, per pole (polygon areas, 0.1 deg arcs)
    from fluxpathsim.geometry.stator import polygon_area
    air = sum(abs(polygon_area(p)) for p in g.pockets)
    total = math.pi * (29.5 ** 2 - 10.0 ** 2) / 8
    assert g.iron_areas["rotor_yoke"] + g.magnet_area_mm2 + air == pytest.approx(total, rel=1e-5)
    assert g.regions["interpole"].area_mm2 == pytest.approx(air, rel=1e-5)
    assert g.regions["sleeve"].length_mm == 0.5 and len(g.sleeve_polygons(3)) == 1
    assert sm.interpole_mm == pytest.approx(2 * 29.5 * math.sin(math.pi / 8 - th))
    assert thin_sections(g) == [] and stamping_issues(g, 0.5) == []
    # a closed ring: no pockets, no inter-pole region
    g1 = build_rotor(spm_inputs(60.0, 20.0, 50.0, 8, 4.0, 1.0))
    assert g1.pockets == () and "interpole" not in g1.regions and g1.spm.interpole_mm == pytest.approx(0, abs=1e-9)


def test_geometry_messages():
    msg = lambda r: {(i.level, i.field) for i in check_rotor(r)}
    assert ("error", "rotor.Dsh_mm") in msg(spm_inputs(40, 41, 50, 8, 3, 0.8))
    assert ("error", "rotor.lm_mm") in msg(spm_inputs(40, 30, 50, 8, 6, 0.8))               # no back iron
    assert ("error", "rotor.lm_mm") in msg(spm_inputs(40, 33.6, 50, 8, 3, 0.8))             # 0.2 mm back iron
    assert ("warning", "rotor.pole_arc") in msg(spm_inputs(40, 20, 50, 8, 3, 0.995))       # magnets nearly touch
    assert msg(spm_inputs(40, 20, 50, 8, 3, 1.0)) == set()
    with pytest.raises(ValueError):
        build_rotor(spm_inputs(40, 41, 50, 8, 3, 0.8))


def test_geometry_fuzz_500():
    rng = np.random.default_rng(36)
    built = 0
    for _ in range(500):
        poles = int(rng.choice([2, 4, 6, 8, 10, 12, 14, 16, 20, 28]))
        Dr = rng.uniform(15, 300)
        r = spm_inputs(Dr, rng.uniform(0.05, 0.9) * Dr, 50.0, poles, rng.uniform(0.5, 0.2 * Dr), rng.uniform(0.05, 1.0),
                       rng.choice([0.0, rng.uniform(0.05, 3)]), rng.choice(["radial", "parallel"]))
        errs = [i for i in check_rotor(r) if i.level == "error"]
        if errs:
            with pytest.raises(ValueError):
                build_rotor(r)
            continue
        g = build_rotor(r)
        built += 1
        sm = g.spm
        assert sm.back_iron_mm >= MIN_IRON_MM - 1e-9 and sm.Rm <= r.Rr + 1e-12 and sm.theta_m <= r.psi + 1e-12
        assert all(v > 0 for v in g.iron_areas.values()) and g.magnet_area_mm2 > 0
        blocks = g.magnet_blocks(1)
        if r.magnetization == "radial":
            assert len(blocks) >= 4
            for P, v in blocks:                                  # each slice points inwards (pole 1 is south)
                c = np.asarray(P).mean(axis=0)
                assert np.dot(c, v) < 0 and abs(math.hypot(*v) - 1) < 1e-12
        else:
            assert len(blocks) == 1
    assert built > 300


# ---- the network: analytic limits ----------------------------------------------------------------------------

def _closed_form_psi_m(d):
    """Slotless, no leakage: radial magnet in series with the gap, rectangular gap field of the pole arc, its
    fundamental linked by kw1 Nph (curvature kept in the magnet: ln(Rm / Rbi))."""
    der = derived(d)
    sm, mag, s = der.rotor.spm, _magnet_state(d), d.stator
    g_air = s.g_mm + d.rotor.sleeve_mm
    r_g = (s.Dsi_mm / 2 - g_air / 2) * 1e-3
    phi = mag.Br_T * sm.hm * 1e-3 / mag.mu_r / (math.log(sm.Rm / sm.Rbi) / mag.mu_r + g_air * 1e-3 / r_g)
    B1 = 4 / math.pi * phi / r_g * math.sin(d.rotor.pole_arc * math.pi / 2)
    return der.winding.kw1 * d.winding.Nph * 2 * B1 * r_g * s.L_mm * 1e-3 / (d.winding.poles // 2)


def _slotless(d, **kw):
    d = with_overrides(d, carter=1.0)
    sp = build_stator_part(d, mu_r_iron=1e7, slot_leakage=False)
    return sp, rotor_part(d, sp, mu_r_iron=1e7, **kw)


@pytest.mark.parametrize("arc", [1.0, 0.8, 0.6])
def test_linear_psi_m_vs_closed_form(arc):
    d = ref_s(pole_arc=arc, sleeve_mm=0.0)
    p = linear_parameters(*_slotless(d), n_theta=6)
    cf = _closed_form_psi_m(d)
    # the MEC is lower by the edge leakage between the poles, which the 1-D formula leaves out (about 1 %)
    assert -0.02 < p.psi_m / cf - 1 < 0.0


def test_psi_m_converged_in_cells():
    d = ref_s(pole_arc=0.8, sleeve_mm=0.0)
    a = linear_parameters(*_slotless(d), n_theta=6).psi_m
    b = linear_parameters(*_slotless(d, n_cap=27), n_theta=6).psi_m
    assert b == pytest.approx(a, rel=2e-3)


@pytest.mark.parametrize("arc,mag", [(1.0, "radial"), (0.8, "radial"), (0.6, "radial"), (0.8, "parallel")])
def test_saliency_near_one_at_small_current(arc, mag):
    d = ref_s(pole_arc=arc, magnetization=mag)
    sp = build_stator_part(d)
    p = linear_parameters(sp, rotor_part(d, sp), n_theta=6)
    assert 0.95 < p.saliency < 1.05
    assert p.psi_m > 0


def test_parallel_tends_to_radial_for_a_narrow_arc():
    for arc, tol in ((0.2, 0.01), (0.8, 0.12)):
        rad = linear_parameters(*_slotless(fixed_stator(ref_s(pole_arc=arc, magnetization="radial"))), 3).psi_m
        par = linear_parameters(*_slotless(fixed_stator(ref_s(pole_arc=arc, magnetization="parallel"))), 3).psi_m
        assert abs(par / rad - 1) < tol
    assert par != pytest.approx(rad, rel=1e-3)               # the tangential MMF and cos phi do act


def test_torque_at_id_zero_vs_analytic():
    from fluxpathsim.fluxmap import FluxMapSettings, flux_map
    d = ref_s()
    fm = flux_map(d, FluxMapSettings(n_id=7, n_iq=7, n_theta=3), cache=False)
    iq = 0.05 * d.operating.Imax_A
    T = float(fm.torque(0.0, iq))
    assert T == pytest.approx(1.5 * fm.p * fm.psi_m * iq, rel=0.01)


# ---- the network: structure, symmetry, conservation ------------------------------------------------------------

@pytest.fixture(scope="module", params=["linear", "saturable"])
def machine(request):
    d = ref_s()
    if request.param == "linear":
        sp = build_stator_part(d)
        return d, sp, rotor_part(d, sp)
    sp, rp = machine_parts(d)
    return d, sp, rp


def test_dispatch_cells_and_tiling(machine):
    d, sp, rp = machine
    assert rp.name == "SPM" and rp.info["n_cap"] == spm_cells(derived(d).rotor.spm.theta_m, sp.tau)
    assert rp.info["n_cap"] % 2 == 1 and rp.info["n_cap"] >= 5          # D127 (was >= 9, D125)
    covered = sum(b - a for _, a, b in rp.surface)           # every cell faces the gap (no bridges)
    assert covered == pytest.approx(rp.sector_angle, rel=1e-12)
    widths = [b - a for _, a, b in rp.surface]
    dphi = 2 * derived(d).rotor.spm.theta_m / rp.info["n_cap"]   # magnet cell width
    assert max(widths) < 1.6 * dphi                          # no wide surface node (D83)
    assert max(widths) < 0.4 * sp.tau                        # every cell well under a slot pitch (D127)
    keys = {b.key.split("[")[0] for b in rp.net.branches}
    assert {"rotor.magnet", "rotor.tangential_in_magnet", "rotor.interpole", "rotor.rotor_yoke"} <= keys
    assert not any(k.startswith("rotor.magnet") and k != "rotor.magnet" for k in keys)   # demag check reads radial only


def test_symmetry_and_sign(machine):
    d, sp, rp = machine
    f = flux_linkage(sp, rp, sp.phi_A, 0.0, 0.0)
    assert f.lambda_d > 0 and abs(f.lambda_q) < 1e-6 * f.lambda_d
    g = flux_linkage(sp, rp, sp.phi_A + math.pi / sp.p, 0.0, 0.0)
    assert np.allclose(g.lambda_abc, -f.lambda_abc, rtol=1e-6)


def test_flux_conservation_at_every_node(machine):
    d, sp, rp = machine
    s = flux_linkage(sp, rp, sp.phi_A + 0.3 * sp.tau, -5.0, 12.0).solution
    resid = s.network.topology().A @ np.asarray(s.phi)
    assert np.max(np.abs(resid)) < 1e-9 * np.max(np.abs(s.phi))


def test_reciprocity_sector_full_and_nodal():
    d = ref_s(magnetization="parallel")
    sp = build_stator_part(d)
    rp = rotor_part(d, sp)
    th = sp.phi_A + 0.37 * sp.tau
    f0, fd, fq = (flux_linkage(sp, rp, th, *i) for i in ((0, 0), (1.0, 0), (0, 1.0)))
    assert (fq.lambda_d - f0.lambda_d) == pytest.approx(fd.lambda_q - f0.lambda_q, rel=1e-6, abs=1e-12)
    full = build_stator_part(d, full_machine=True)
    a = flux_linkage(sp, rp, th, -6.0, 9.0)
    b = flux_linkage(full, rotor_part(d, full), th, -6.0, 9.0)
    assert a.lambda_d == pytest.approx(b.lambda_d, rel=1e-9) and a.lambda_q == pytest.approx(b.lambda_q, rel=1e-9)
    c = flux_linkage(sp, rp, th, -6.0, 9.0, "nodal")
    assert a.lambda_d == pytest.approx(c.lambda_d, rel=1e-9)


def test_gap_branch_carter_on_the_magnetic_gap():
    d = ref_s()
    der = derived(d)
    mag = _magnet_state(d)
    g_eff, g_branch = spm_gap_mm(d, mag.mu_r, der.carter)
    assert der.g_eff_mm == pytest.approx(d.stator.g_mm + d.rotor.sleeve_mm + d.rotor.lm_mm / mag.mu_r)
    assert g_eff == pytest.approx(der.g_eff_mm)
    assert der.carter == pytest.approx(der.stator.carter(g_eff))
    assert 1.0 < der.carter < derived(ref_s()).stator.carter(d.stator.g_mm)      # a larger gap: smaller kc
    sp = build_stator_part(d)
    assert sp.info["g_eff_m"] == pytest.approx(g_branch * 1e-3)
    assert g_branch == pytest.approx(der.carter * g_eff - d.rotor.lm_mm / mag.mu_r)


def test_trends():
    base = linear_parameters(*_parts(ref_s()), 3)
    assert linear_parameters(*_parts(ref_s(lm_mm=4.5)), 3).psi_m > base.psi_m
    assert linear_parameters(*_parts(ref_s(pole_arc=0.6)), 3).psi_m < base.psi_m
    assert linear_parameters(*_parts(ref_s(sleeve_mm=1.0)), 3).psi_m < base.psi_m


def _parts(d):
    sp = build_stator_part(d)
    return sp, rotor_part(d, sp)


def test_noload_no_false_demagnetization():
    sp, rp = machine_parts(ref_s())
    nl = no_load(sp, rp, n=6)
    assert nl.bridge_B == {} and "rotor yoke" in nl.peak_B
    assert min(nl.magnet_B.values()) > 0.5                   # every radial magnet half carries forward flux
    assert 0.06 < nl.psi_1 < 0.09


# ---- flux map, performance, flags -----------------------------------------------------------------------------

def test_flux_map_reaches_positive_id_and_keys():
    from fluxpathsim.fluxmap import SPM_ID_POSITIVE, FluxMapSettings, flux_map, id_positive_A, map_key
    d = ref_s()
    st = FluxMapSettings(n_id=6, n_iq=5, n_theta=1)
    fm = flux_map(d, st, cache=False)
    assert fm.id_A[-1] >= SPM_ID_POSITIVE * d.operating.Imax_A - 1e-9 and 0.0 in fm.id_A
    h = fm.id_A[1] - fm.id_A[0]
    assert np.allclose(np.diff(fm.id_A), h)                  # the same spacing past id = 0
    i0 = int(np.argmin(np.abs(fm.id_A)))
    assert fm.psi_m == fm.lambda_d[i0, int(np.argmin(np.abs(fm.iq_A)))]
    assert id_positive_A(d, st) > 0
    ipm = MotorDesign.load(ROOT / "benchmarks" / "ref_i_oilpump.ipm.json")
    assert id_positive_A(ipm, st) == 0.0 and '"id_positive_A"' not in str(map_key(ipm, st))


def test_mtpa_search_covers_positive_id():
    from fluxpathsim.fluxmap import FluxMap, FluxMapSettings, analytic_flux_map
    from fluxpathsim.performance import PMMachine
    # an analytic map with Ld > Lq (MTPA at id > 0), extended to id > 0 by hand
    fm = analytic_flux_map(0.05, 1.2e-3, 1.0e-3, 5, 12.0, n=13)
    I_d = np.concatenate([fm.id_A, [1.0, 2.0]])
    ID, IQ = np.meshgrid(I_d, fm.iq_A, indexing="ij")
    ld, lq = 0.05 + 1.2e-3 * ID, 1.0e-3 * IQ
    fm2 = FluxMap(I_d, fm.iq_A, ld, lq, ld[None], lq[None], fm.positions, {}, np.zeros((1,) + ld.shape, int),
                  np.zeros((1,) + ld.shape), 5, "x", fm.settings, {}, {}, {})
    m = PMMachine(fm2, 0.1, 200.0, 10.0)
    g, i_d, i_q, T = m.mtpa(10.0)
    assert g < 0 and i_d > 0
    ana = max(1.5 * 5 * (0.05 * 10 * math.cos(a) + 0.2e-3 * 100 * math.sin(a) * math.cos(a))
              for a in np.linspace(0, 0.5, 5001))
    assert T == pytest.approx(ana, rel=1e-6)


@pytest.mark.slow
def test_ref_s_run_flags_and_mec_checks():
    from benchmarks.mec_checks import check_design
    out = check_design(ref_s())
    bad = [(n, det) for n, ok, det in out["tests"] if not ok]
    assert not bad, bad
    s = out["summary"]
    assert 0.07 < s["pm_psi_m_Wb"] < 0.085 and 8.5 < s["rated_T_em_Nm"] < 11
    res = out["results"]
    codes = {f.code: f for f in res.flags}
    assert codes["reluctance_torque"].level == "info" and "Surface magnets" in codes["reluctance_torque"].message
    assert codes["magnet_eddy"].level == "info" and "demagnetization" not in codes
    assert res.flux_map.info.get("fallbacks", 0) == 0
    from fluxpathsim.losses import LossModel
    assert any("surface magnets" in x for x in LossModel(ref_s(), res.flux_map).excluded)


def test_losses_and_masses():
    from fluxpathsim.fluxmap import FluxMapSettings, flux_map
    from fluxpathsim.losses import SPM_EDDY, LossModel
    from fluxpathsim.mass import masses
    d = ref_s()
    lm = LossModel(d, flux_map(d, FluxMapSettings(n_id=5, n_iq=5, n_theta=1)))
    assert lm.rotor_mass["rotor yoke"] > 0 and lm.rotor_mass["rotor pole cap"] == 0
    assert SPM_EDDY in lm.excluded
    from fluxpathsim import materials
    der = derived(d)
    m = masses(d)
    lib = materials.library()
    rho_m = lib.magnet(d.materials.magnet).density_kg_m3
    rho_s = lib.steel(d.materials.steel).density_kg_m3
    assert m.magnets_kg == pytest.approx(der.rotor.magnet_area_mm2 * 10 * 60e-9 * rho_m, rel=1e-9)
    assert m.rotor_steel_kg == pytest.approx(der.rotor.iron_area_mm2 * 60e-9 * d.materials.kst * rho_s, rel=1e-9)


def test_check_and_summary():
    d = ref_s()
    assert [i for i in check(d) if i.level == "error"] == []
    from fluxpathsim.model import summary
    text = summary(d)
    assert "surface magnets" in text and "magnet arc" in text and "bridge span" not in text


# ---- exports, benchmark, window --------------------------------------------------------------------------------

def test_drawing_patches_include_magnets_sleeve_and_air():
    from fluxpathsim.geometry.draw import motor_patches
    der = derived(ref_s())
    P = motor_patches(der.stator, der.rotor)
    regions = {p.region for p in P if p.part == "rotor"}
    assert {"magnet", "pocket", "sleeve", "rotor_yoke"} <= regions
    assert sum(p.region == "magnet" for p in P) == 10


def test_dxf_lamination_is_the_back_iron(tmp_path):
    from fluxpathsim.geometry import dxf as D
    d = ref_s()
    der = derived(d)
    res = D.export_dxf(d, tmp_path / "s", parts=D.PARTS)
    doc = D.read_dxf(res.dxf_path)
    by = {}
    for e in doc["entities"]:
        by.setdefault(e.layer, []).append(e)
    rl, open_ = D.chain_loops(by["ROTOR_LAMINATION"])
    assert open_ == [] and len(rl) == 2
    A = sorted((abs(D.loop_area(L)) for L in rl), reverse=True)
    assert A[0] - A[1] == pytest.approx(der.rotor.iron_area_mm2, rel=2e-6)
    ml, _ = D.chain_loops(by["MAGNETS"])
    assert len(ml) == 10 and abs(D.loop_area(ml[0])) == pytest.approx(der.rotor.magnet_area_mm2, rel=1e-5)
    seg = D.export_dxf(d, tmp_path / "seg", parts=("rotor", "magnets"), view="segment")
    assert seg.counts["ROTOR_LAMINATION"]["outlines"] == 1
    rows = dict((a, b) for a, b, _ in D.key_dimensions(d))
    assert "Bridge thickness tb" not in rows and "Retaining sleeve" in rows


@pytest.mark.parametrize("kw", [dict(), dict(magnetization="parallel", sleeve_mm=0.0), dict(pole_arc=1.0)])
def test_femm_model_sound(kw):
    from fluxpathsim.femm.model import build_model, check_model
    d = ref_s(**kw)
    m = build_model(d)
    assert check_model(m) == []
    mags = [lb for lb in m.labels if lb.region.startswith("magnet")]
    g = derived(d).rotor
    n_blocks = len(g.magnet_blocks(0))
    assert len(mags) == 10 * n_blocks
    if d.rotor.magnetization == "radial":
        for lb in mags:                                       # radial: along the label's radius, sign by pole
            ang = math.degrees(math.atan2(lb.y, lb.x))
            k = int(lb.region.split("[")[1].rstrip("]"))
            assert abs(((lb.magdir - ang - (180 if k % 2 else 0)) + 180) % 360 - 180) < 1.5
    iron = [lb for lb in m.labels if lb.region == "rotor_iron"][0]
    assert math.hypot(iron.x, iron.y) < g.spm.Rbi


def test_femm_export_runs(tmp_path):
    from fluxpathsim.femm.export import export_femm
    res = export_femm(ref_s(), tmp_path / "s.fem")
    assert res.fem_path.exists() and res.mec and "error" not in res.mec


def test_benchmark_set_and_cp_f():
    from benchmarks import benchmark_set as BS
    assert [b.key for b in BS.select("cp-f")] == ["ref_s_servo"]
    b = BS.get("ref_s_servo")
    assert b.topology == "SPM" and b.winding == BS.winding_kind(b.design()) == "FSCW"
    from benchmarks.make_reference_designs import ref_s_servo
    assert ref_s_servo() == ref_s()
    assert (ROOT / "FEMM_CPF_SPM.bat").read_text().count("--set cp-f") == 1


@pytest.mark.gui
def test_template_and_window_logic():
    from fluxpathsim_gui.document import TEMPLATES, DesignDocument
    assert "spm_servo" in TEMPLATES
    assert (ROOT / "fluxpathsim_gui" / "templates" / "ref_s_servo.ipm.json").read_text() == REF_S.read_text()
    doc = DesignDocument.from_template("spm_servo")
    assert doc.topology == "SPM" and doc.can_run and doc.run_blocker is None
    specs = doc.specs()
    assert {"rotor.lm_mm", "rotor.pole_arc", "rotor.magnetization", "rotor.sleeve_mm"} <= set(specs)
    assert "rotor.tb_mm" not in specs and "rotor.magnet_fill" not in specs
    assert dict(specs["rotor.magnetization"].choices)["parallel"].startswith("Parallel")
    rows = {r.label for r in doc.derived_rows("rotor")}
    assert {"Magnet arc", "Gap between magnets", "Rotor back iron"} <= rows


@pytest.mark.gui
def test_topology_switch_to_spm_and_back():
    from fluxpathsim_gui.document import DesignDocument
    doc = DesignDocument.from_template("traction")
    doc.set_topology("SPM")
    assert doc.topology == "SPM" and doc.value("rotor.lm_mm") == 6.5 and doc.value("rotor.pole_arc") == 0.8
    assert doc.value("rotor.wm_mm") is None and doc.value("rotor.magnetization") == "radial"
    assert doc.preview is not None and doc.derived.rotor.spm is not None
    doc.set_value("rotor.pole_arc", 0.7)
    doc.set_topology("V")
    assert doc.value("rotor.wm_mm") == 18.9 and doc.value("rotor.alpha_deg") == 148.5 and doc.can_run
    assert doc.value("rotor.pole_arc") is None
    doc.set_topology("SPM")
    assert doc.value("rotor.pole_arc") == 0.7                                   # remembered
    doc.set_topology("VV")
    assert doc.value("rotor.wm_mm") == 18.9                                     # the V's values come back


@pytest.mark.gui
def test_region_click_fields_for_spm():
    from fluxpathsim_gui.forms import CHOICE_LABELS, region_field
    assert CHOICE_LABELS["rotor.topology"]["SPM"].startswith("Surface")
    assert region_field("rotor.magnet", topology="SPM") == "rotor.lm_mm"
    assert region_field("rotor.pocket", topology="SPM") == "rotor.pole_arc"
    assert region_field("rotor.sleeve", topology="SPM") == "rotor.sleeve_mm"
    assert region_field("rotor.bridge", topology="SPM") is None
    assert region_field("stator.tooth_tip", topology="SPM") == "stator.hto_mm"
