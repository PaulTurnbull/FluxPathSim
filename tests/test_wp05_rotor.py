"""WP05: rotor geometry — Bar and V topologies, pockets, bridges, MEC regions, validation."""

import json
import math
import random
from pathlib import Path

import numpy as np
import pytest
from scipy.integrate import quad

from fluxpathsim.geometry.rotor import (MIN_IRON_MM, TOPOLOGIES, BarTopology, RotorTopology, build_rotor,
                                    check_rotor, register_topology, rotor_inputs)
from fluxpathsim.geometry.stator import polygon_area
from fluxpathsim.model import MotorDesign, check, derived, summary

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
# topology Dr Dsh L poles lm wm dm tb (alpha tc)
REF_I = ("I", 43.2, 12.0, 40.0, 6, 2.5, 14.0, 2.0, 0.7)
REF_V = ("V", 160.43, 110.64, 83.56, 8, 6.5, 18.9, 3.0, 1.5, 145.0, 2.0)


@pytest.fixture(params=[REF_I, REF_V], ids=["Ref-I", "Ref-V"])
def rot(request):
    return build_rotor(rotor_inputs(*request.param))


# ---- bar rotor vs hand calculation ---------------------------------------------------------

def test_bar_corners_hand_calc():
    g = build_rotor(rotor_inputs(*REF_I))
    Rr, wm, lm, dm, tb = 21.6, 14.0, 2.5, 2.0, 0.7
    y_top = math.sqrt((Rr - dm) ** 2 - (wm / 2) ** 2)
    c = g.corners
    assert c.OT == pytest.approx((wm / 2, y_top)) and c.OB == pytest.approx((wm / 2, y_top - lm))
    assert y_top == pytest.approx(18.3074, abs=1e-4)
    assert math.hypot(*c.D) == pytest.approx(Rr - tb) and math.hypot(*c.C) == pytest.approx(Rr - tb)
    assert g.phi_OT == pytest.approx(math.atan2(wm / 2, y_top))
    assert g.phi_OB == pytest.approx(math.atan2(wm / 2, y_top - lm))
    assert g.yoke_min_mm == pytest.approx(y_top - lm - 6.0)
    assert len(g.magnets) == 1 and g.magnets[0].direction == (0.0, 1.0)
    assert abs(polygon_area(g.magnets[0].polygon)) == pytest.approx(wm * lm)


def test_bar_region_hand_calc():
    g = build_rotor(rotor_inputs(*REF_I))
    Rr, Rsh, wm, lm, tb, psi = 21.6, 6.0, 14.0, 2.5, 0.7, math.pi / 6
    c, a, b = g.corners, g.phi_OT, g.phi_OB
    y_top, y_bot = c.OT[1], c.OB[1]
    R = g.regions
    a_cap = Rr ** 2 * a - wm * y_top / 2                       # sector minus triangle
    assert R["pole_cap"].area_mm2 == pytest.approx(a_cap, rel=1e-5)          # arc as a polyline
    assert R["pole_cap"].width_mm == pytest.approx(2 * a * Rr)
    assert R["bridge"].length_mm == pytest.approx((b - a) * (Rr - tb / 2))
    assert R["bridge"].width_mm == tb
    assert R["bridge"].area_mm2 == pytest.approx((b - a) / 2 * (Rr ** 2 - (Rr - tb) ** 2), rel=1e-5)
    tri = abs(c.OB[0] * c.OT[1] - c.OB[1] * c.OT[0]) / 2
    assert R["barrier"].area_mm2 == pytest.approx((Rr - tb) ** 2 * (b - a) / 2 - tri, rel=1e-5)
    r_ob = math.hypot(*c.OB)
    assert g.rib_min_mm == pytest.approx(2 * r_ob * math.sin(psi - b))
    w1, w2 = 2 * r_ob * math.sin(psi - b), 2 * Rr * math.sin(psi - b)
    assert R["q_rib"].width_mm == pytest.approx((w2 - w1) / math.log(w2 / w1))   # log-mean width
    inv = quad(lambda p: 1 / (y_bot / math.cos(p) - Rsh), 0, b)[0] + (psi - b) / (r_ob - Rsh)
    assert R["rotor_yoke"].width_mm == pytest.approx(psi / inv, rel=1e-5)
    assert R["rotor_yoke"].length_mm == pytest.approx(2 * psi * (Rsh + y_bot) / 2)
    assert "center_post" not in R and g.counts["bridge"] == 2


def test_ref_i_numbers():
    g = build_rotor(rotor_inputs(*REF_I))
    assert math.degrees(g.phi_OB - g.phi_OT) == pytest.approx(2.96, abs=0.01)
    assert g.rib_min_mm == pytest.approx(3.68, abs=0.01)
    assert g.yoke_min_mm == pytest.approx(9.81, abs=0.01)


# ---- V rotor vs hand calculation --------------------------------------------------------------

def test_v_corners_hand_calc():
    g = build_rotor(rotor_inputs(*REF_V))
    Rr, lm, wm, dm, tc = 80.215, 6.5, 18.9, 3.0, 2.0
    th = math.radians(17.5)
    u, n = np.array([math.cos(th), math.sin(th)]), np.array([-math.sin(th), math.cos(th)])
    c = g.corners
    IT, OT, IB, OB = map(np.array, (c.IT, c.OT, c.IB, c.OB))
    assert IT[0] == pytest.approx(tc / 2)
    assert np.linalg.norm(OT) == pytest.approx(Rr - dm)                     # dm to the outer top corner
    assert OT - IT == pytest.approx(wm * u) and IT - IB == pytest.approx(lm * n)
    assert OB - IB == pytest.approx(wm * u)
    x_ot = tc / 2 + wm * math.cos(th)
    assert OT[1] == pytest.approx(math.sqrt((Rr - dm) ** 2 - x_ot ** 2))
    assert c.P0 == pytest.approx((tc / 2, IB[1]))
    m0, m1 = g.magnets
    assert m0.direction == pytest.approx(tuple(n)) and m1.direction == pytest.approx((-n[0], n[1]))
    for m in g.magnets:                                         # magnetization normal to the long axis
        e = m.polygon[1] - m.polygon[0]
        assert abs(np.dot(e, m.direction)) < 1e-9 or abs(np.dot(m.polygon[2] - m.polygon[1], m.direction)) < 1e-9
        assert abs(polygon_area(m.polygon)) == pytest.approx(lm * wm)


def test_v_center_post_and_inner_air():
    g = build_rotor(rotor_inputs(*REF_V))
    th, lm, tc = math.radians(17.5), 6.5, 2.0
    post = g.regions["center_post"]
    assert post.width_mm == pytest.approx(tc) and post.length_mm == pytest.approx(lm * math.cos(th))
    assert post.area_mm2 == pytest.approx(tc * lm * math.cos(th))
    tri = lm ** 2 * math.sin(th) * math.cos(th) / 2               # inner air triangle per side
    barrier = g.regions["barrier"].area_mm2
    assert g.air_area_mm2 == pytest.approx(2 * (tri + barrier), rel=1e-9)
    assert len(g.pockets) == 2


def test_v_tilt_and_noload_span_consistent():
    """S3 estimate uses span = 2 wm sin(alpha/2) + tc: the outer corners' x extent."""
    g = build_rotor(rotor_inputs(*REF_V))
    assert 2 * g.corners.OT[0] == pytest.approx(2 * 18.9 * math.sin(math.radians(72.5)) + 2.0)


def test_v_at_180_without_post_is_a_bar():
    bar = build_rotor(rotor_inputs("I", 80, 20, 50, 8, 4, 20, 2.5, 1.0))
    v = build_rotor(rotor_inputs("V", 80, 20, 50, 8, 4, 10, 2.5, 1.0, 180.0, 0.0))
    for k in ("OT", "OB", "C", "D"):
        assert getattr(v.corners, k) == pytest.approx(getattr(bar.corners, k), abs=1e-12)
    for k, reg in bar.regions.items():
        if k != "magnet":
            got = v.regions[k]
            assert (got.length_mm, got.width_mm, got.area_mm2) == pytest.approx(
                (reg.length_mm, reg.width_mm, reg.area_mm2), rel=1e-9)
    assert v.magnet_area_mm2 == pytest.approx(bar.magnet_area_mm2)
    assert v.pocket_area_mm2 == pytest.approx(bar.pocket_area_mm2, rel=1e-9)
    assert len(v.pockets) == 1 and "center_post" not in v.regions


def test_ref_v_numbers():
    g = build_rotor(rotor_inputs(*REF_V))
    assert g.yoke_min_mm == pytest.approx(7.63, abs=0.01)
    assert g.rib_min_mm == pytest.approx(13.77, abs=0.01)
    assert g.magnet_mass_kg(7500) == pytest.approx(16 * 18.9 * 6.5 * 83.56 * 7.5e-6, rel=1e-12)   # 16 x 77 g


# ---- common properties --------------------------------------------------------------------

def test_partition_of_pole_sector(rot):
    total = sum(rot.iron_areas.values()) + rot.pocket_area_mm2
    assert total == pytest.approx(rot.sector_area_mm2, rel=1e-5)


def test_pocket_is_magnets_plus_barriers_and_bridge_is_uniform(rot):
    r = rot.inputs
    for p in rot.pockets:
        rad = np.hypot(p[:, 0], p[:, 1])
        assert rad.max() == pytest.approx(r.Rr - r.tb)               # bridge thickness exactly tb
        assert rad.min() > r.Rsh
    assert rot.air_area_mm2 > 0


def test_regions_positive(rot):
    for reg in rot.regions.values():
        assert reg.length_mm > 0 and reg.width_mm > 0 and reg.area_mm2 > 0


def test_poles_rotate_and_alternate(rot):
    r = rot.inputs
    m0, m1 = rot.magnetization(0), rot.magnetization(1)
    step = 2 * math.pi / r.poles
    v = np.array(m0[0])
    rot_v = np.array([v[0] * math.cos(step) + v[1] * math.sin(step), -v[0] * math.sin(step) + v[1] * math.cos(step)])
    assert np.array(m1[0]) == pytest.approx(-rot_v)
    p1 = rot.pocket_polygons(1)[0]
    assert abs(polygon_area(p1)) == pytest.approx(abs(polygon_area(rot.pockets[0])))
    assert set(rot.region_polygons(2)) == set(rot.iron_polygons)


def test_iron_mass(rot):
    r = rot.inputs
    area = math.pi * (r.Rr ** 2 - r.Rsh ** 2) - r.poles * rot.pocket_area_mm2
    assert rot.iron_mass_kg(7650, 0.95) == pytest.approx(area * r.L * 0.95 * 7650e-9, rel=1e-5)


# ---- validation -------------------------------------------------------------------------------

def _issues(base, **kw):
    names = ["topology", "Dr", "Dsh", "L", "poles", "lm", "wm", "dm", "tb", "alpha_deg", "tc"]
    args = dict(zip(names, base))
    args.update(kw)
    return {(i.level, i.field) for i in check_rotor(rotor_inputs(**args))}


@pytest.mark.parametrize("base, kw, expected", [
    (REF_I, dict(Dsh=44.0), ("error", "rotor.Dsh_mm")),
    (REF_I, dict(tb=0.2), ("error", "rotor.tb_mm")),
    (REF_I, dict(dm=0.6), ("error", "rotor.dm_mm")),            # dm <= tb
    (REF_I, dict(wm=40.0), ("error", "rotor.wm_mm")),           # does not fit at depth dm
    (REF_I, dict(wm=20.0), ("error", "rotor.wm_mm")),           # pockets of adjacent poles overlap
    (REF_I, dict(wm=17.6), ("error", "rotor.wm_mm")),           # q-rib < 0.3 mm
    (REF_I, dict(dm=12.0), ("error", "rotor.dm_mm")),           # pocket overlaps the shaft
    (REF_I, dict(lm=12.1), ("error", "rotor.dm_mm")),          # yoke under 0.3 mm
    (REF_V, dict(tc=0.2), ("error", "rotor.tc_mm")),
    (("V", 100, 20, 50, 2, 15, 40, 2.0, 1.0, 62.0, 2.0), {}, ("error", "rotor.alpha_deg")),  # OB above bridge
    (REF_V, dict(dm=20.0), ("error", "rotor.dm_mm")),
    (REF_V, dict(wm=30.0), ("error", "rotor.wm_mm")),
])
def test_validation_messages(base, kw, expected):
    assert expected in _issues(base, **kw)


def test_reference_rotors_clean():
    assert check_rotor(rotor_inputs(*REF_I)) == [] and check_rotor(rotor_inputs(*REF_V)) == []


def test_build_raises_with_message():
    with pytest.raises(ValueError, match="rotor.dm_mm: Magnet pocket overlaps the shaft"):
        build_rotor(rotor_inputs("I", 43.2, 12.0, 40, 6, 2.5, 14.0, 12.0, 0.7))


# ---- model integration ---------------------------------------------------------------------------

def test_derived_and_summary_expose_rotor():
    for f in ("ref_i_oilpump", "ref_v_prius2004"):
        d = MotorDesign.load(BENCH / f"{f}.ipm.json")
        der = derived(d)
        assert der.rotor is not None and der.rotor.inputs.Dr == pytest.approx(der.Dr_mm)
        assert "Rotor MEC regions" in summary(d) and [i for i in check(d) if "stamping" not in i.message] == []


def test_model_check_reports_rotor_issue_and_derived_tolerates_it():
    d = MotorDesign.load(BENCH / "ref_i_oilpump.ipm.json")
    data = json.loads(d.to_json())
    data["rotor"]["wm_mm"] = 20.0
    bad = MotorDesign.model_validate(data)
    assert ("error", "rotor.wm_mm") in {(i.level, i.field) for i in check(bad)}
    assert derived(bad).rotor is None


def test_topology_is_pluggable():
    class Wide(BarTopology):
        code, name = "Iw", "test bar"

    register_topology(Wide())
    try:
        g = build_rotor(rotor_inputs("Iw", *REF_I[1:]))
        assert isinstance(TOPOLOGIES["Iw"], RotorTopology) and g.topology == "test bar"
    finally:
        TOPOLOGIES.pop("Iw")


# ---- random fuzz ------------------------------------------------------------------------------------

def _segments_cross(P):
    """True if any two non-adjacent edges of closed polygon P intersect (vectorized)."""
    A, B = P, np.roll(P, -1, axis=0)
    n = len(P)
    i, j = np.triu_indices(n, 2)
    keep = ~((i == 0) & (j == n - 1))
    i, j = i[keep], j[keep]
    cr = lambda o, a, b: (a[:, 0] - o[:, 0]) * (b[:, 1] - o[:, 1]) - (a[:, 1] - o[:, 1]) * (b[:, 0] - o[:, 0])
    d1, d2 = cr(A[i], B[i], A[j]), cr(A[i], B[i], B[j])
    d3, d4 = cr(A[j], B[j], A[i]), cr(A[j], B[j], B[i])
    tol = 1e-9 * float(np.abs(P).max()) ** 2
    return bool(np.any((d1 * d2 < -tol) & (d3 * d4 < -tol)))


def _inside(pt, P) -> bool:
    x, y = pt
    inside = False
    for (x1, y1), (x2, y2) in zip(P, np.roll(P, -1, axis=0)):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def test_fuzz_valid_or_rejected_with_message():
    rng = random.Random(5)
    built = 0
    for _ in range(500):
        topo = rng.choice(["I", "V"])
        poles = rng.choice([2, 4, 6, 8, 10, 12, 16])
        Dr = rng.uniform(20, 300)
        Dsh = Dr * rng.uniform(0.1, 0.7)
        Rr = Dr / 2
        lm = Rr * rng.uniform(0.02, 0.2)
        wm = Rr * rng.uniform(0.05, 1.0) * (0.6 if topo == "V" else 1.0)
        tb = rng.uniform(0.2, 2.0)
        dm = rng.uniform(0.1, 0.3 * Rr)
        alpha = rng.uniform(61, 180)
        tc = rng.choice([0.0, rng.uniform(0.1, 4.0)])
        fill = rng.choice([1.0, 0.0, rng.uniform(0.05, 1.0)])
        r = rotor_inputs(topo, Dr, Dsh, 50, poles, lm, wm, dm, tb, alpha, tc, fill)
        errors = [i for i in check_rotor(r) if i.level == "error"]
        if errors:
            assert all(i.message and i.field.startswith("rotor.") for i in errors)
            with pytest.raises(ValueError):
                build_rotor(r)
            continue
        g = build_rotor(r)
        built += 1
        assert all(v.length_mm > 0 and v.width_mm > 0 and v.area_mm2 > 0 for v in g.regions.values())
        assert all(a > 0 for a in g.iron_areas.values())
        assert sum(g.iron_areas.values()) + g.pocket_area_mm2 == pytest.approx(g.sector_area_mm2, rel=1e-5)
        assert g.rib_min_mm >= MIN_IRON_MM and g.yoke_min_mm >= MIN_IRON_MM
        for p in g.pockets:
            assert not _segments_cross(p)
            rad, phi = np.hypot(p[:, 0], p[:, 1]), np.arctan2(p[:, 0], p[:, 1])
            assert rad.min() > r.Rsh and rad.max() <= r.Rr - r.tb + 1e-9
            assert np.all(np.abs(phi) < r.psi)
        assert g.magnet_area_mm2 == pytest.approx(fill * g.slot_width_mm * lm, rel=1e-9)
        for m in g.magnets:                                          # magnet lies inside a pocket
            ctr = m.polygon.mean(axis=0)
            for v in m.polygon:
                q = v + 1e-6 * (ctr - v)
                assert any(_inside(q, p) for p in g.pockets)
    assert built > 150


# ---- magnet fill fraction (D30) -------------------------------------------------------------------

FILL_BASES = [REF_I, REF_V]


@pytest.mark.parametrize("base", FILL_BASES, ids=["Ref-I", "Ref-V"])
@pytest.mark.parametrize("fill", [0.0, 0.3, 0.75])
def test_fill_changes_magnet_only(base, fill):
    full = build_rotor(rotor_inputs(*base))
    part = build_rotor(_with_fill(base, fill))
    assert part.corners == full.corners and part.pocket_area_mm2 == pytest.approx(full.pocket_area_mm2)
    for k in ("pole_cap", "pole_cap_q", "bridge", "barrier", "q_rib", "rotor_yoke"):
        assert part.regions[k] == full.regions[k]                   # barrier geometry unchanged
    assert part.magnet_area_mm2 == pytest.approx(fill * full.magnet_area_mm2)
    assert part.air_area_mm2 == pytest.approx(full.air_area_mm2 + (1 - fill) * full.magnet_area_mm2)
    sa = part.regions["slot_air"]
    assert sa.length_mm == base[5] and sa.width_mm == pytest.approx((1 - fill) * full.slot_width_mm)
    assert ("magnet" in part.regions) == (fill > 0) and len(part.magnets) == (0 if fill == 0 else len(full.magnets))


def _with_fill(base, fill):
    args = list(base) + ([180.0, 0.0] if len(base) == 9 else [])
    return rotor_inputs(*args, fill)


@pytest.mark.parametrize("base", FILL_BASES, ids=["Ref-I", "Ref-V"])
def test_partial_magnet_is_centred_in_its_slot(base):
    full, part = build_rotor(rotor_inputs(*base)), build_rotor(_with_fill(base, 0.4))
    for mf, mp in zip(full.magnets, part.magnets):
        assert mp.polygon.mean(axis=0) == pytest.approx(mf.polygon.mean(axis=0))
        assert mp.wm == pytest.approx(0.4 * mf.wm) and mp.direction == mf.direction


def test_fill_out_of_range_rejected():
    assert any(i.field == "rotor.magnet_fill" and i.level == "error"
               for i in check_rotor(_with_fill(REF_I, 1.2)))


def _design(name, **rotor):
    d = MotorDesign.load(BENCH / name)
    data = json.loads(d.to_json())
    data["rotor"].update(rotor)
    return MotorDesign.model_validate(data)


def test_old_files_load_with_full_slots(tmp_path):
    data = json.loads((BENCH / "ref_v_prius2004.ipm.json").read_text())
    data["rotor"].pop("magnet_fill", None)                         # a file written before D30
    p = tmp_path / "old.ipm.json"
    p.write_text(json.dumps(data))
    assert MotorDesign.load(p).rotor.magnet_fill == 1.0


def test_noload_estimate_scales_with_fill():
    full = derived(_design("ref_i_oilpump.ipm.json")).noload
    half = derived(_design("ref_i_oilpump.ipm.json", magnet_fill=0.5)).noload
    assert half.phi_pole_Wb < full.phi_pole_Wb and half.alpha_i == pytest.approx(max(0.5, full.alpha_i / 2))


def test_synchronous_reluctance_design():
    d = _design("ref_i_oilpump.ipm.json", magnet_fill=0.0)          # wt, hy given: valid SynRM
    der = derived(d)
    assert [i for i in check(d) if "stamping" not in i.message] == [] and der.rotor.magnets == () and der.noload is None
    assert der.rotor.regions["slot_air"].width_mm == pytest.approx(14.0)
    data = json.loads(d.to_json())
    data["stator"]["wt_mm"] = None                                   # default rule needs magnet flux
    errs = {(i.level, i.field) for i in check(MotorDesign.model_validate(data))}
    assert ("error", "stator.wt_mm") in errs


@pytest.mark.parametrize("eps", [0.0, 1e-10, -1e-10])
def test_magnet_depth_equal_to_bridge_allowed(eps):
    """D102 (Paul): dm = tb is allowed (sweeps show it gives the best torque and efficiency); the outer top corner
    then sits on the bridge circle. Rounding either side of equality is accepted; anything clearly below is not."""
    from fluxpathsim import api
    from fluxpathsim.femm.model import build_model, check_model
    from fluxpathsim.geometry import dxf as D
    from fluxpathsim.model import check, derived
    for f in ("benchmarks/ref_v_prius2004.ipm.json", "benchmarks/ref_i_oilpump.ipm.json"):
        d = api.load(f)
        d.rotor.dm_mm = d.rotor.tb_mm + eps
        assert not [i for i in check(d) if i.level == "error"]
        ro = derived(d).rotor
        assert ro.iron_area_mm2 > 0 and all(r.length_mm >= 0 for r in ro.regions.values())
        assert check_model(build_model(d)) == []
        doc = D.read_dxf(D.dxf_text(D.outline_entities(D.lamination_outlines(d, D.PARTS))))
        assert D.chain_loops([e for e in doc["entities"] if e.layer == "ROTOR_LAMINATION"])[1] == []
        d.rotor.dm_mm = d.rotor.tb_mm - 0.01
        assert ("error", "rotor.dm_mm") in {(i.level, i.field) for i in check(d)}
