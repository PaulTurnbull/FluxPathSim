"""WP04: stator geometry — slot profile, MEC regions, Carter coefficient, validation."""

import math
import random
from pathlib import Path

import numpy as np
import pytest

from fluxpathsim.geometry.stator import (FlatBottomSlot, SlotShape, build_stator, carter_exact,
                                     check_stator, polygon_area, stator_inputs)
from fluxpathsim.model import MotorDesign, carter_coefficient, check, derived

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
REF_I = (80.0, 44.0, 40.0, 9, 9.0, 6.0, 2.0, 1.0)               # Dso Dsi L Q wt hy bso hto
REF_V = (269.24, 161.93, 83.56, 48, 7.62, 20.1, 1.93, 1.02)


@pytest.fixture(params=[REF_I, REF_V], ids=["Ref-I", "Ref-V"])
def geo(request):
    return build_stator(stator_inputs(*request.param))


def hand(Dso, Dsi, L, Q, wt, hy, bso, hto):
    """Closed-form slot levels and areas for the D5 profile."""
    Ri, Ro, a = Dsi / 2, Dso / 2, math.pi / Q
    x = lambda y: y * math.tan(a) - wt / (2 * math.cos(a))
    k = math.tan(math.radians(30))
    yt = Ri + hto
    yw = (bso / 2 - yt / k + wt / (2 * math.cos(a))) / (math.tan(a) - 1 / k)
    yb = Ro - hy
    yo = math.sqrt(Ri ** 2 - (bso / 2) ** 2)
    th = 2 * math.asin(bso / 2 / Ri)
    return dict(yt=yt, yw=yw, xw=x(yw), yb=yb, xb=x(yb),
                wind=(x(yw) + x(yb)) * (yb - yw),
                wedge=(bso / 2 + x(yw)) * (yw - yt),
                opening=bso * (yt - yo) - Ri ** 2 * (th - math.sin(th)) / 2)   # bore arc bulges into it


# ---- slot profile vs hand calculation ------------------------------------------

@pytest.mark.parametrize("args", [REF_I, REF_V], ids=["Ref-I", "Ref-V"])
def test_slot_levels_and_areas_hand_calc(args):
    h, sp = hand(*args), build_stator(stator_inputs(*args)).slot
    assert sp.y_tip == pytest.approx(h["yt"])
    assert sp.wedge_corner == pytest.approx((h["xw"], h["yw"]), rel=1e-12)
    assert sp.bottom_corner == pytest.approx((h["xb"], h["yb"]), rel=1e-12)
    assert sp.area_winding == pytest.approx(h["wind"], rel=1e-12)
    assert sp.area_wedge == pytest.approx(h["wedge"], rel=1e-12)
    assert sp.area_opening == pytest.approx(h["opening"], rel=1e-3)     # bore arc as a polyline


def test_ref_i_numbers():
    sp = build_stator(stator_inputs(*REF_I)).slot
    assert sp.h_wedge == pytest.approx(1.888, abs=1e-3)
    assert sp.area_winding == pytest.approx(108.03, abs=0.01)


def test_wedge_face_is_30_degrees(geo):
    p0 = np.array([geo.inputs.bso / 2, geo.slot.y_tip])
    p1 = np.array(geo.slot.wedge_corner)
    assert math.degrees(math.atan2(*(p1 - p0)[::-1])) == pytest.approx(30.0)


def test_wedge_corner_lies_on_parallel_tooth_side(geo):
    # Tooth side: distance wt/2 from the centreline of the tooth at angle tau/2 from the slot centreline.
    a = geo.inputs.tau / 2
    for p in (geo.slot.wedge_corner, geo.slot.bottom_corner):
        dist = abs(p[0] * math.cos(a) - p[1] * math.sin(a))
        assert dist == pytest.approx(geo.inputs.wt / 2, rel=1e-12)


def test_outline_area_equals_zone_areas(geo):
    assert polygon_area(geo.slot.outline) == pytest.approx(geo.slot.area_total, rel=1e-12)
    assert polygon_area(geo.slot_polygon(3)) == pytest.approx(geo.slot.area_total, rel=1e-12)


def test_slot_depth_matches_spec_definition(geo):
    s = geo.inputs
    assert geo.slot.y_bottom - s.Ri == pytest.approx((s.Dso - s.Dsi) / 2 - s.hy)


# ---- MEC regions -------------------------------------------------------------------

def test_annulus_partition(geo):
    s = geo.inputs
    total = math.pi * (s.Ro ** 2 - s.Ri ** 2)
    assert geo.area_teeth_mm2 + geo.area_yoke_mm2 + geo.area_slots_mm2 == pytest.approx(total, rel=1e-12)
    assert min(geo.area_teeth_mm2, geo.area_yoke_mm2, geo.area_slots_mm2) > 0


def test_tooth_polygon_matches_regions(geo):
    tp = geo.tooth_polygon(0)
    assert polygon_area(tp) == pytest.approx(geo.tooth_tip.area_mm2 + geo.tooth_body.area_mm2, rel=1e-9)
    assert polygon_area(geo.tooth_polygon(5)) == pytest.approx(polygon_area(tp), rel=1e-12)


def test_tooth_body(geo):
    b, s = geo.tooth_body, geo.inputs
    assert b.width_mm == s.wt
    assert b.area_mm2 == pytest.approx(s.wt * b.length_mm)
    assert geo.tooth_tip.length_mm + b.length_mm == pytest.approx(geo.r_tooth_root_mm - s.Ri)


def _tooth_width_at(poly, y):
    """Independent route: width of a polygon cut by the horizontal line at y."""
    xs = []
    for (x0, y0), (x1, y1) in zip(poly, np.roll(poly, -1, axis=0)):
        if (y0 - y) * (y1 - y) < 0:
            xs.append(x0 + (y - y0) * (x1 - x0) / (y1 - y0))
    return max(xs) - min(xs)


def test_tooth_tip_equivalent_width_independent(geo):
    tp, tip, s = geo._tooth_local(), geo.tooth_tip, geo.inputs
    ys = np.linspace(s.Ri + 1e-6, s.Ri + tip.length_mm - 1e-6, 2001)
    inv = np.trapezoid([1 / _tooth_width_at(tp, y) for y in ys], ys)
    assert tip.width_mm == pytest.approx(tip.length_mm / inv, rel=2e-3)
    assert s.wt < tip.width_mm < geo.tip_width_bore_mm


def test_yoke_segment(geo):
    s, y = geo.inputs, geo.yoke
    assert y.length_mm == pytest.approx(s.tau * (s.Ro - s.hy / 2))
    assert geo.yoke_min_mm == pytest.approx(s.Ro - math.hypot(*geo.slot.bottom_corner))
    assert geo.yoke_min_mm < y.width_mm                # thinnest at the slot corners
    assert y.section_mm2(s.L, 0.95) == pytest.approx(y.width_mm * s.L * 0.95)


def test_yoke_equivalent_width_independent():
    # Independent route: series sum of thin radial strips cut from the lamination polygon.
    g = build_stator(stator_inputs(*REF_I))
    s, a = g.inputs, g.inputs.tau / 2
    slot, tooth = g.slot_polygon(0), g.tooth_polygon(1)       # slot 0 at +a, tooth 1 at 2a

    def inner_radius(phi):        # radius where iron starts below the outer circle on the ray phi
        d = np.array([math.sin(phi), math.cos(phi)])
        best = 0.0
        for poly in (slot, tooth):
            for p0, p1 in zip(poly, np.roll(poly, -1, axis=0)):
                m = np.array([[d[0], -(p1 - p0)[0]], [d[1], -(p1 - p0)[1]]])
                if abs(np.linalg.det(m)) < 1e-12:
                    continue
                r, u = np.linalg.solve(m, p0)
                if 0 <= u <= 1 and r > best:
                    best = r
        return best

    phis = np.linspace(a + 1e-4, 2 * a - 1e-4, 801)          # slot centre -> next tooth centre
    t = np.array([s.Ro - inner_radius(p) for p in phis])
    w_ref = (phis[-1] - phis[0]) / np.trapezoid(1 / t, phis)
    assert g.yoke.width_mm == pytest.approx(w_ref, rel=2e-3)


def test_ref_i_yoke_numbers():
    g = build_stator(stator_inputs(*REF_I))
    assert g.yoke_min_mm == pytest.approx(40 - math.hypot(7.586, 34.0), abs=2e-3)   # 5.16 mm vs hy 6.0


def test_iron_mass_hand_calc(geo):
    s = geo.inputs
    m = geo.iron_mass_kg(7650, 0.95)
    assert m["teeth"] == pytest.approx(geo.area_teeth_mm2 * s.L * 0.95 * 7650e-9)
    assert m["teeth"] + m["yoke"] == pytest.approx(
        (math.pi * (s.Ro ** 2 - s.Ri ** 2) - geo.area_slots_mm2) * s.L * 0.95 * 7650e-9)


# ---- Carter coefficient -------------------------------------------------------------

@pytest.mark.parametrize("ratio", [0.5, 1, 2, 4, 8, 15])
def test_carter_exact_matches_published_kappa_form(ratio):
    # Pyrhonen et al., Design of Rotating Electrical Machines, eq. (3.8):
    # kc = tau / (tau - kappa * b),  kappa = (2/pi) [atan(b/2g) - (2g/b) ln sqrt(1 + (b/2g)^2)]
    g, tau = 1.0, 20.0
    b = ratio * g
    kappa = 2 / math.pi * (math.atan(b / (2 * g)) - 2 * g / b * math.log(math.sqrt(1 + (b / (2 * g)) ** 2)))
    assert carter_exact(tau, b, g) == pytest.approx(tau / (tau - kappa * b), rel=1e-12)


@pytest.mark.parametrize("ratio", [2, 4, 8, 15])     # typical bso/g; at bso/g = 1 it is 9 % off
def test_carter_classical_approximation_within_3_percent_of_exact_gamma(ratio):
    tau, g = 20.0, 1.0
    kc_e, kc_a = carter_exact(tau, ratio * g, g), carter_coefficient(tau, ratio * g, g)
    gam = lambda kc: tau * (1 - 1 / kc) / g
    assert gam(kc_a) == pytest.approx(gam(kc_e), rel=0.03)


def test_carter_limits():
    assert carter_exact(10.0, 1e-9, 0.5) == pytest.approx(1.0)
    assert carter_exact(10.0, 4.0, 0.5) > carter_exact(10.0, 2.0, 0.5) > 1.0


def test_derived_uses_exact_carter_and_override():
    d = MotorDesign.load(BENCH / "ref_i_oilpump.ipm.json")
    assert derived(d).carter == pytest.approx(carter_exact(math.pi * 44 / 9, 2.0, 0.4))
    d2 = d.model_copy(update={"overrides": d.overrides.model_copy(update={"carter": 1.2})})
    assert derived(d2).carter == 1.2


def test_derived_exposes_stator_geometry():
    d = derived(MotorDesign.load(BENCH / "ref_v_prius2004.ipm.json"))
    assert d.stator is not None and d.stator.slot.area_winding == d.slot_area_mm2


# ---- validation ----------------------------------------------------------------------

def _issues(**kw):
    base = dict(zip(["Dso", "Dsi", "L", "Q", "wt", "hy", "bso", "hto"], REF_I))
    base.update(kw)
    return {(i.level, i.field) for i in check_stator(stator_inputs(**base))}


@pytest.mark.parametrize("kw, expected", [
    (dict(wt=16.0), ("error", "stator.wt_mm")),        # wider than the slot pitch at the bore
    (dict(bso=15.3), ("error", "stator.bso_mm")),      # no tooth tip left at the bore
    (dict(hy=18.5), ("error", "stator.hy_mm")),        # negative slot depth
    (dict(hy=17.5), ("error", "stator.hy_mm")),        # hy + hto leave no slot
    (dict(hy=15.0, hto=1.0), ("error", "stator.hto_mm")),  # wedge fills the slot
    (dict(bso=8.0), ("warning", "stator.bso_mm")),     # open slot
    (dict(hto=0.2), ("warning", "stator.hto_mm")),     # tip too thin to punch
    (dict(Dsi=90.0), ("error", "stator.Dsi_mm")),
    (dict(Dso=60.0, hy=0.5), ("error", "stator.hy_mm")),  # flat bottom pierces the outer surface
])
def test_validation_messages(kw, expected):
    assert expected in _issues(**kw)


def test_reference_stators_clean():
    assert check_stator(stator_inputs(*REF_I)) == [] and check_stator(stator_inputs(*REF_V)) == []


def test_build_raises_with_message():
    with pytest.raises(ValueError, match="stator.hy_mm: .*negative slot depth"):
        build_stator(stator_inputs(80, 44, 40, 9, 9.0, 18.5, 2.0, 1.0))


def test_model_check_reports_geometry_issue():
    d = MotorDesign.load(BENCH / "ref_i_oilpump.ipm.json")
    d = d.model_copy(update={"stator": d.stator.model_copy(update={"hy_mm": 15.0})})
    assert any(i.field == "stator.hto_mm" and i.level == "error" for i in check(d))
    assert np.isnan(derived(d).slot_area_mm2) and derived(d).stator is None


def test_open_slot_has_no_wedge_and_full_width_opening():
    g = build_stator(stator_inputs(80, 44, 40, 9, 9.0, 4.5, 8.0, 1.0))
    assert g.slot.h_wedge == 0 and g.slot.area_wedge == 0
    x_bore, y_bore = g.slot.tooth_side[0]
    assert math.hypot(x_bore, y_bore) == pytest.approx(22.0)                   # on the bore
    assert g.slot.opening_width == pytest.approx(2 * x_bore) and g.slot.opening_width < 8.0
    assert g.tooth_tip.width_mm == pytest.approx(9.0, rel=1e-6)                # no overhang
    assert polygon_area(g.slot.outline) == pytest.approx(g.slot.area_total, rel=1e-12)


# ---- slot shape interface ---------------------------------------------------------------

def test_slot_shape_is_pluggable():
    class Steeper(FlatBottomSlot):
        name = "45 degree wedge"

        def __init__(self):
            super().__init__(wedge_angle_deg=45.0)

    s = stator_inputs(*REF_I)
    g30, g45 = build_stator(s), build_stator(s, Steeper())
    assert isinstance(Steeper(), SlotShape) and g45.slot.shape == "45 degree wedge"
    assert g45.slot.h_wedge > g30.slot.h_wedge and g45.slot.area_winding < g30.slot.area_winding


# ---- random fuzz ---------------------------------------------------------------------------

def test_fuzz_valid_or_rejected_with_message():
    rng = random.Random(4)
    built = 0
    for _ in range(500):
        Q = rng.choice([6, 9, 12, 18, 24, 36, 48, 72])
        Dso = rng.uniform(40, 400)
        Dsi = Dso * rng.uniform(0.4, 0.8)
        pitch = math.pi * Dsi / Q
        s = stator_inputs(Dso, Dsi, rng.uniform(10, 200), Q, pitch * rng.uniform(0.2, 0.9),
                          (Dso - Dsi) / 2 * rng.uniform(0.1, 0.9), pitch * rng.uniform(0.05, 0.6),
                          rng.uniform(0.2, 3.0))
        errors = [i for i in check_stator(s) if i.level == "error"]
        if errors:
            assert all(i.message and i.field.startswith("stator.") for i in errors)
            continue
        g = build_stator(s)
        built += 1
        regions = (g.tooth_tip, g.tooth_body, g.yoke)
        assert all(r.length_mm > 0 and r.width_mm > 0 and r.area_mm2 > 0 for r in regions)
        assert g.slot.area_winding > 0 and g.slot.area_wedge >= 0
        total = math.pi * (s.Ro ** 2 - s.Ri ** 2)
        assert g.area_teeth_mm2 + g.area_yoke_mm2 + g.area_slots_mm2 == pytest.approx(total, rel=1e-9)
    assert built > 150
