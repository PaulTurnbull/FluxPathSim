"""WP34 (D120): double-V rotor geometry, inputs, checks, drawing, exports and window wiring (no MEC network yet)."""

import math
import random
from pathlib import Path

import numpy as np
import pytest

from fluxpathsim import api
from fluxpathsim.geometry.rotor import (MIN_IRON_MM, DoubleVTopology, VTopology, build_rotor, check_rotor,
                                   double_v_inputs, polygon_area, polygon_gap, rotor_inputs)
from fluxpathsim.model import DoubleVRotor, MotorDesign, check, derived, summary

ROOT = Path(__file__).resolve().parents[1]
REF_W = ROOT / "benchmarks" / "ref_w_doublev.ipm.json"

# Ref-W rotor (Dr = 150 - 2 x 0.7 = 148.6 mm, 8 poles)
OUT = dict(lm=4.5, wm=13.0, alpha_deg=110.0, dm=2.0, tc=1.2)
INN = dict(lm=5.5, wm=24.0, alpha_deg=115.0, dm=4.0, tc=1.5)


def vv(outer=None, inner=None, tb=1.1, fill=1.0, tb2=None, fill2=None, Dr=148.6, Dsh=50.0, poles=8):
    return double_v_inputs(Dr, Dsh, 120.0, poles, {**OUT, **(outer or {})}, {**INN, **(inner or {})}, tb, fill,
                           tb2, fill2)


def v_of(layer: dict, tb=1.1, fill=1.0, Dr=148.6, Dsh=50.0, poles=8):
    return rotor_inputs("V", Dr, Dsh, 120.0, poles, layer["lm"], layer["wm"], layer["dm"], tb, layer["alpha_deg"],
                        layer["tc"], fill)


def fields(issues, level="error"):
    return {i.field for i in issues if i.level == level}


# ---- geometry --------------------------------------------------------------------------------------------

def test_ref_w_builds_and_tiles_the_pole_exactly():
    g = build_rotor(vv())
    assert check_rotor(vv()) == []
    assert sum(g.iron_areas.values()) + g.pocket_area_mm2 == pytest.approx(g.sector_area_mm2, rel=1e-6)
    assert len(g.magnets) == 4 and len(g.pockets) == 4                  # two posts: two pockets per layer
    assert all(v.length_mm > 0 and v.width_mm > 0 and v.area_mm2 > 0 for v in g.regions.values())
    assert set(g.iron_polygons) == {"pole_cap", "bridge", "center_post", "channel", "bridge_inner",
                                    "center_post_inner", "q_rib", "rotor_yoke"}
    assert g.counts["channel"] == 1 and g.counts["channel_q"] == 2 and g.counts["magnet_inner"] == 2
    assert g.channel_min_mm == pytest.approx(3.82, abs=0.01) and g.channel_min_mm >= MIN_IRON_MM
    assert g.phi_OB < g.phi_OT2 < g.phi_OB2 < g.inputs.psi


def test_areas_hand_calculation():
    """Magnets 2 lm wm per layer; bridges are annular sectors tb thick over each layer's span."""
    r = vv()
    g = build_rotor(r)
    assert g.magnet_area_mm2 == pytest.approx(2 * 4.5 * 13 + 2 * 5.5 * 24, rel=1e-12)
    assert g.slot_width_mm == pytest.approx(2 * 13 + 2 * 24)
    Rr, tb = r.Rr, r.tb
    ring = lambda span: span / 2 * (Rr ** 2 - (Rr - tb) ** 2)
    assert g.iron_areas["bridge"] == pytest.approx(2 * ring(g.phi_OB - g.phi_OT), rel=1e-5)
    assert g.iron_areas["bridge_inner"] == pytest.approx(2 * ring(g.phi_OB2 - g.phi_OT2), rel=1e-5)
    assert g.iron_areas["center_post"] == pytest.approx(1.2 * (g.corners.IT[1] - g.corners.IB[1]), rel=1e-12)
    assert g.iron_areas["center_post_inner"] == pytest.approx(
        1.5 * (g.inner_corners.IT[1] - g.inner_corners.IB[1]), rel=1e-12)
    # channel: the inner layer's single-V pole cap minus the outer layer (cap, bridges, post, pockets)
    g2 = build_rotor(v_of(INN))
    g1 = build_rotor(v_of(OUT))
    rest = (g1.iron_areas["pole_cap"] + g1.iron_areas["bridge"] + g1.iron_areas["center_post"]
            + g1.pocket_area_mm2)
    assert g.iron_areas["channel"] == pytest.approx(g2.iron_areas["pole_cap"] - rest, rel=1e-5)
    ch, chq = g.regions["channel"], g.regions["channel_q"]
    assert ch.length_mm == pytest.approx(chq.width_mm) and ch.width_mm == pytest.approx(2 * chq.length_mm)
    assert ch.length_mm * ch.width_mm == pytest.approx(g.iron_areas["channel"], rel=1e-9)


def test_symmetric_about_the_d_axis():
    g = build_rotor(vv())
    for polys in g.iron_polygons.values():
        pts = np.vstack(polys)
        assert pts[:, 0].min() == pytest.approx(-pts[:, 0].max(), abs=1e-9)
    assert sum(polygon_area(m.polygon) for m in g.magnets) == pytest.approx(g.magnet_area_mm2)


def test_outer_layer_is_the_single_v_region_for_region():
    """Reduction (plan WP34): the outer layer of a double V equals the single V of the same inputs - with the inner
    layer empty (fill 0) and moved deep into the yoke."""
    r = vv(inner=dict(dm=12.0, wm=22.0, alpha_deg=110.0), fill2=0.0)
    assert check_rotor(r) == []
    g, g1 = build_rotor(r), build_rotor(v_of(OUT))
    for k in ("magnet", "pole_cap", "pole_cap_q", "bridge", "barrier", "center_post"):
        assert g.regions[k] == g1.regions[k] and g.counts[k] == g1.counts[k], k
    for k in ("pole_cap", "bridge", "center_post"):
        for a, b in zip(g.iron_polygons[k], g1.iron_polygons[k]):
            assert np.array_equal(a, b), k
    assert all(np.array_equal(a.polygon, b.polygon) for a, b in zip(g.magnets, g1.magnets))
    assert len(g.magnets) == 2 and "magnet_inner" not in g.regions and "slot_air_inner" in g.regions
    assert (g.phi_OT, g.phi_OB, g.corners) == (g1.phi_OT, g1.phi_OB, g1.corners)


def test_inner_layer_is_the_single_v_below():
    """The inner layer's bridges, post, q-rib and rotor yoke are those of the single V of the inner inputs."""
    g, g2 = build_rotor(vv()), build_rotor(v_of(INN))
    assert g.regions["q_rib"] == g2.regions["q_rib"] and g.regions["rotor_yoke"] == g2.regions["rotor_yoke"]
    for k, k2 in (("bridge_inner", "bridge"), ("center_post_inner", "center_post"), ("q_rib", "q_rib"),
                  ("rotor_yoke", "rotor_yoke")):
        assert all(np.array_equal(a, b) for a, b in zip(g.iron_polygons[k], g2.iron_polygons[k2])), k
    assert g.regions["bridge_inner"].area_mm2 == g2.regions["bridge"].area_mm2
    assert (g.rib_min_mm, g.yoke_min_mm, g.inner_corners) == (g2.rib_min_mm, g2.yoke_min_mm, g2.corners)


def test_separate_inner_bridge_and_fill():
    r = vv(tb2=1.6, fill2=0.7, outer=dict(tc=0.0))
    assert r.inner.tb == 1.6 and r.inner.fill == 0.7 and r.tb == 1.1
    g = build_rotor(r)
    assert len(g.pockets) == 3                         # outer magnets touch: one outer pocket
    assert g.regions["magnet_inner"].width_mm == pytest.approx(0.7 * 24)
    assert g.regions["bridge_inner"].width_mm == pytest.approx(1.6)
    assert sum(g.iron_areas.values()) + g.pocket_area_mm2 == pytest.approx(g.sector_area_mm2, rel=1e-6)


def test_polygon_gap():
    sq = lambda x, y, s=1.0: np.array([(x, y), (x + s, y), (x + s, y + s), (x, y + s)])
    assert polygon_gap(sq(0, 0), sq(3, 0)) == pytest.approx(2.0)
    assert polygon_gap(sq(0, 0), sq(2, 2)) == pytest.approx(math.sqrt(2))
    assert polygon_gap(sq(0, 0), sq(0.5, 0.5)) == 0.0              # crossing
    assert polygon_gap(sq(0, 0, 5), sq(1, 1)) == 0.0                # nested


# ---- checks ------------------------------------------------------------------------------------------------

@pytest.mark.parametrize("kw, field, text", [
    (dict(inner=dict(wm=12.0)), "rotor.wm2_mm", "outside the outer layer's bridges"),
    (dict(inner=dict(dm=2.0, wm=22.0, alpha_deg=125.0)), "rotor.dm2_mm", "overlap"),
    (dict(inner=dict(tc=0.1)), "rotor.tc2_mm", "Center post"),
    (dict(inner=dict(dm=0.5)), "rotor.dm2_mm", "bridge thickness"),
    (dict(inner=dict(wm=40.0)), "rotor.wm2_mm", "q-axis"),
    (dict(outer=dict(tc=0.1)), "rotor.tc_mm", "Center post"),
    (dict(tb2=0.1), "rotor.tb2_mm", "Bridge"),
    (dict(fill2=1.5), "rotor.magnet_fill2", "fill"),
    (dict(Dsh=120.0), "rotor.dm2_mm", "shaft"),
])
def test_messages_name_the_layer_field(kw, field, text):
    issues = check_rotor(vv(**kw))
    errs = [i for i in issues if i.level == "error"]
    assert field in fields(issues), errs
    assert any(text.lower() in i.message.lower() for i in errs if i.field == field), errs
    with pytest.raises(ValueError):
        build_rotor(vv(**kw))


def test_thin_channel_message():
    """A thicker outer magnet narrows the channel: find lm1 giving a 0.2 mm channel."""
    ch = lambda lm: DoubleVTopology().channel_min(vv(outer=dict(lm=lm)).outer(), vv().inner)
    lo, hi = 4.5, 12.0                       # ch(lo) ~ 3.9 mm, ch(hi) <= 0
    assert ch(lo) > 3 and ch(hi) <= 0
    for _ in range(50):
        mid = (lo + hi) / 2
        lo, hi = (mid, hi) if ch(mid) > 0.2 else (lo, mid)
    assert 0.15 < ch(lo) < 0.3
    errs = check_rotor(vv(outer=dict(lm=lo)))
    assert [i.field for i in errs] == ["rotor.dm2_mm"] and "thinner than 0.3 mm" in errs[0].message
    errs = check_rotor(vv(outer=dict(lm=hi + 0.5)))
    assert [i.field for i in errs] == ["rotor.dm2_mm"] and "overlap" in errs[0].message


def test_shared_bridge_error_reported_once():
    errs = check_rotor(vv(tb=0.1))
    assert [i.field for i in errs].count("rotor.tb_mm") == 1 and "rotor.tb2_mm" not in fields(errs)


def test_fuzz_valid_or_rejected_with_message():
    rng = random.Random(34)
    built = 0
    for _ in range(500):
        poles = rng.choice([4, 6, 8, 10, 12])
        Dr = rng.uniform(60, 250)
        Rr = Dr / 2
        Dsh = Dr * rng.uniform(0.15, 0.5)
        o = dict(lm=Rr * rng.uniform(0.02, 0.1), wm=Rr * rng.uniform(0.05, 0.35), alpha_deg=rng.uniform(80, 180),
                 dm=rng.uniform(0.5, 0.08 * Rr), tc=rng.choice([0.0, rng.uniform(0.3, 3.0)]))
        i = dict(lm=Rr * rng.uniform(0.02, 0.12), wm=Rr * rng.uniform(0.1, 0.6), alpha_deg=rng.uniform(80, 180),
                 dm=rng.uniform(0.5, 0.15 * Rr), tc=rng.choice([0.0, rng.uniform(0.3, 3.0)]))
        tb = rng.uniform(0.3, 1.5)
        r = double_v_inputs(Dr, Dsh, 50, poles, o, i, tb, rng.choice([1.0, rng.uniform(0, 1)]),
                            rng.choice([None, rng.uniform(0.3, 1.5)]), rng.choice([None, 0.0, rng.uniform(0, 1)]))
        errors = [x for x in check_rotor(r) if x.level == "error"]
        if errors:
            assert all(x.message and x.field.startswith("rotor.") for x in errors)
            with pytest.raises(ValueError):
                build_rotor(r)
            continue
        g = build_rotor(r)
        built += 1
        assert all(v.length_mm > 0 and v.width_mm > 0 and v.area_mm2 > 0 for v in g.regions.values()), r
        assert all(a > 0 for a in g.iron_areas.values())
        assert sum(g.iron_areas.values()) + g.pocket_area_mm2 == pytest.approx(g.sector_area_mm2, rel=1e-5)
        assert g.channel_min_mm >= MIN_IRON_MM and g.rib_min_mm >= MIN_IRON_MM and g.yoke_min_mm >= MIN_IRON_MM
        n1 = 1 if r.tc == 0 else 2
        for a in g.pockets[:n1]:
            for b in g.pockets[n1:]:
                assert polygon_gap(a, b) >= MIN_IRON_MM - 1e-9
    assert built >= 40


# ---- model, run, exports ------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def ref_w():
    return MotorDesign.load(REF_W)


def test_ref_w_design_file(ref_w, tmp_path):
    assert isinstance(ref_w.rotor, DoubleVRotor) and ref_w.rotor.tb2_mm is None
    assert check(ref_w) == []                                     # WP35: runnable, and clear of the D121 warning
    der = derived(ref_w)
    assert der.rotor.topology == "double V" and der.noload is not None and der.wt_mm > 0
    text = summary(ref_w)
    assert "channel between layers" in text and "inner layer: bridge span" in text
    p = ref_w.save(tmp_path / "w")
    assert MotorDesign.load(p) == ref_w


def test_run_dispatches_to_the_double_v_network(ref_w):
    from fluxpathsim.mec.builder import build_stator_part
    from fluxpathsim.mec.rotor_networks import rotor_part
    assert rotor_part(ref_w, build_stator_part(ref_w)).name == "double V"          # WP35 (was refused in WP34)


def test_drawing_patches_and_regions(ref_w):
    from fluxpathsim.geometry.draw import REGION_COLORS, REGION_LABELS, motor_patches
    g = derived(ref_w).rotor
    ps = motor_patches(None, g)
    mags = [p for p in ps if p.region == "magnet"]
    assert len(mags) == 4 * 8 and {p.polarity for p in mags} == {1, -1}
    assert {"channel", "bridge_inner", "center_post_inner"} <= {p.region for p in ps}
    assert all(r in REGION_COLORS and r in REGION_LABELS for r in g.iron_polygons)


def test_dxf_export(ref_w, tmp_path):
    from fluxpathsim.geometry.dxf import export_dxf
    res = export_dxf(ref_w, tmp_path / "w.dxf")
    assert res.counts["ROTOR_LAMINATION"]["outlines"] == 8 * 4 + 2     # 4 pockets per pole + outer and shaft circles
    assert res.counts["MAGNETS"]["outlines"] == 8 * 4


@pytest.mark.femm
@pytest.mark.slow                      # about 30 s: the Ref-H bar stator has 576 bar blocks
def test_femm_export_noload_and_current(ref_w, tmp_path):
    from fluxpathsim.femm.export import ExportError, export_femm
    res = export_femm(ref_w, tmp_path / "w.fem", point="noload")
    assert res.fem_path.exists() and "lambda_d_Wb" in res.mec and res.counts["block_labels"] > 0   # WP35: MEC values
    res = export_femm(ref_w, tmp_path / "c.fem", point="current", I_A_rms=200, gamma_deg=30)
    assert res.fem_path.exists()
    res = export_femm(ref_w, tmp_path / "r.fem", point="rated")                     # WP35: from the flux map
    assert res.point.kind == "rated" and res.point.T_Nm > 0


# ---- window (Qt-free) -------------------------------------------------------------------------------------

@pytest.mark.gui
def test_topology_switch_to_double_v_and_back():
    from fluxpathsim_gui.document import DesignDocument
    doc = DesignDocument.from_template("hairpin")
    doc.set_topology("VV")
    assert doc.topology == "VV" and doc.value("rotor.lm_mm") == 6.0           # V becomes the outer layer
    assert doc.value("rotor.lm2_mm") == 6.0 and doc.value("rotor.wm2_mm") == pytest.approx(28.6)
    assert doc.value("rotor.alpha2_deg") == 120.0 and doc.value("rotor.tb2_mm") is None
    assert {"rotor.lm2_mm", "rotor.dm2_mm", "rotor.tb2_mm", "rotor.magnet_fill2"} <= set(doc.specs())
    assert doc.run_blocker is None
    for k, v in dict(lm_mm=4.5, wm_mm=13, alpha_deg=110, dm_mm=2, tc_mm=1.2, lm2_mm=5.5, wm2_mm=24, alpha2_deg=115,
                     dm2_mm=4, tc2_mm=1.5, tb_mm=1.1).items():
        doc.set_value(f"rotor.{k}", float(v))
    assert doc.preview is not None and doc.derived.rotor is not None
    assert doc.is_auto("rotor.tb2_mm") and doc.auto_value("rotor.tb2_mm") == 1.1
    assert doc.auto_value("rotor.magnet_fill2") == 1.0
    rows = {r.label: r for r in doc.derived_rows("rotor")}
    assert "Channel between layers (thinnest)" in rows and "Bridge span, inner layer" in rows
    doc.set_topology("V")
    assert doc.value("rotor.lm2_mm") is None and doc.value("rotor.alpha_deg") == 110.0 and doc.can_run
    doc.set_topology("VV")
    assert doc.value("rotor.wm2_mm") == 24.0                                   # remembered


@pytest.mark.gui
def test_region_click_fields_for_double_v():
    from fluxpathsim_gui.forms import CHOICE_LABELS, region_field
    assert CHOICE_LABELS["rotor.topology"]["VV"] == "Double V"
    assert region_field("rotor.channel", topology="VV") == "rotor.dm2_mm"
    assert region_field("rotor.bridge_inner", topology="VV") == "rotor.tb2_mm"
    assert region_field("rotor.magnet", topology="VV", inner=True) == "rotor.lm2_mm"
    assert region_field("rotor.magnet", topology="VV") == "rotor.lm_mm"
    assert region_field("rotor.q_rib", topology="V") == "rotor.wm_mm"
    from fluxpathsim_gui.viewmodel import MainViewModel
    vm = MainViewModel()
    vm.doc.set_topology("VV")
    assert vm._region_path("rotor.magnet[0][3]") == "rotor.lm2_mm"
    assert vm._region_path("rotor.magnet[0][1]") == "rotor.lm_mm"


@pytest.mark.gui
def test_double_v_region_map_points_at_real_fields():
    from fluxpathsim_gui.forms import DOUBLE_V_REGION_FIELDS, REGION_FIELDS, all_specs
    s = all_specs("VV")
    for path in list(DOUBLE_V_REGION_FIELDS.values()) + list(REGION_FIELDS.values()):
        assert path in s


# ---- stamping limit (D121) --------------------------------------------------------------------------------

def test_stamping_warning_per_thin_section():
    from fluxpathsim.geometry.rotor import STAMPING_MIN_LAMINATIONS, stamping_issues
    g = build_rotor(vv())
    assert stamping_issues(g, 0.36) == []                                   # Ref-W: all webs >= 1.08 mm
    g = build_rotor(vv(tb=0.9, tb2=1.0, outer=dict(tc=0.8)))
    w = {i.field: i.message for i in stamping_issues(g, 0.35)}
    assert set(w) == {"rotor.tb_mm", "rotor.tb2_mm", "rotor.tc_mm"} and all(i for i in w.values())
    assert "outer-layer bridge is 0.90 mm" in w["rotor.tb_mm"] and "3 x 0.35 = 1.05 mm" in w["rotor.tb_mm"]
    assert "stamping a section this thin becomes unreliable" in w["rotor.tc_mm"]
    thin = vv(outer=dict(lm=7.5))                                            # channel about 0.82 mm
    ch = build_rotor(thin).channel_min_mm
    assert MIN_IRON_MM <= ch < 1.08
    w = {i.field: i.message for i in stamping_issues(build_rotor(thin), 0.36)}
    assert "rotor.dm2_mm" in w and "channel" in w["rotor.dm2_mm"]
    assert STAMPING_MIN_LAMINATIONS == 3.0


def test_stamping_warning_in_check_uses_the_steel(ref_w):
    from fluxpathsim.materials import library
    t = library().steel(ref_w.materials.steel).thickness_mm
    d = ref_w.model_copy(update={"rotor": ref_w.rotor.model_copy(update={"tb_mm": 3 * t - 0.05})})
    issues = [i for i in check(d) if "stamping" in i.message]
    assert [(i.level, i.field) for i in issues] == [("warning", "rotor.tb_mm")]
    thin = ref_w.model_copy(update={"materials": ref_w.materials.model_copy(update={"steel": "NO20-1200H"})})
    d2 = d.model_copy(update={"materials": thin.materials})
    assert not [i for i in check(d2) if "stamping" in i.message]            # 0.2 mm steel: limit 0.6 mm


def test_stamping_warning_on_single_v_and_bar():
    v = MotorDesign.load(ROOT / "benchmarks" / "ref_i_oilpump.ipm.json")    # bar rotor, tb 0.7 mm
    assert [i.field for i in check(v) if "stamping" in i.message] == ["rotor.tb_mm"]
