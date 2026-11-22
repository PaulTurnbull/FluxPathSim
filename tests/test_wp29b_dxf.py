"""WP29b: DXF export of the lamination outlines (writer, small reader, arc fitting, outlines, export)."""
import math

import numpy as np
import pytest
from matplotlib.path import Path as MplPath

from fluxpathsim import api
from fluxpathsim.geometry import dxf as D
from fluxpathsim.geometry.stator import rotate
from fluxpathsim.model import derived

PRIUS = "benchmarks/ref_v_prius2004.ipm.json"
REF_I = "benchmarks/ref_i_oilpump.ipm.json"
I4 = "benchmarks/set/bench_i4_industrial.ipm.json"
V10 = "benchmarks/set/bench_v10_fscw.ipm.json"
MOTORS = [PRIUS, REF_I, I4]


@pytest.fixture(scope="module")
def designs():
    return {f: api.load(f) for f in MOTORS + [V10]}


# ---- arc fitting ------------------------------------------------------------------------------------------------

def _circle_pts(c, r, a0, a1, n):
    t = np.linspace(a0, a1, n)
    return np.column_stack([c[0] + r * np.cos(t), c[1] + r * np.sin(t)])


@pytest.mark.parametrize("c,r,a0,a1,n", [((0.0, 0.0), 80.0, 0.3, 1.1, 24), ((3.5, -2.25), 1.7, -2.0, 2.5, 80),
                                         ((-40.0, 12.0), 250.0, 1.0, 1.02, 5), ((1.0, 1.0), 0.3, 3.0, 0.5, 30)])
def test_fit_known_arcs(c, r, a0, a1, n):
    ents = D.fit_chain(_circle_pts(c, r, a0, a1, n))
    assert len(ents) == 1 and isinstance(ents[0], D.Arc)
    e = ents[0]
    assert e.center[0] == pytest.approx(c[0], abs=1e-9) and e.center[1] == pytest.approx(c[1], abs=1e-9)
    assert e.r == pytest.approx(r, abs=1e-9)
    assert e.sweep_deg == pytest.approx(abs(math.degrees(a1 - a0)), abs=1e-7)
    p0, p1 = e.endpoints()                                   # ends exactly on the input end points
    ends = {tuple(np.round(p, 9)) for p in (p0, p1)}
    pts = _circle_pts(c, r, a0, a1, n)
    assert ends == {tuple(np.round(pts[0], 9)), tuple(np.round(pts[-1], 9))}


def test_fit_full_circle_lines_and_corners():
    circ = _circle_pts((0, 0), 50.0, 0, 2 * math.pi, 361)[:-1]
    (e,) = D.fit_loop(circ)
    assert isinstance(e, D.Circle) and e.center == (0.0, 0.0) and e.r == pytest.approx(50.0, abs=1e-12)
    line = np.column_stack([np.linspace(0, 10, 11), np.linspace(2, 7, 11)])         # straight run: not an arc
    (e,) = D.fit_chain(line)
    assert isinstance(e, D.Line) and e.p0 == (0.0, 2.0) and e.p1 == (10.0, 7.0)
    rect = np.array([(0, 0), (4, 0), (4, 1), (0, 1)], float)                         # concyclic corners: lines
    assert [type(x) for x in D.fit_loop(rect)] == [D.Line] * 4
    trap = np.array([(-2, 0), (2, 0), (1, 3), (-1, 3)], float)                       # isosceles trapezoid: lines
    assert [type(x) for x in D.fit_loop(trap)] == [D.Line] * 4
    # a line then a tangent-free arc then a line: three entities, joined end to end
    arc = _circle_pts((0, 0), 10.0, math.pi / 2, 0.0, 40)
    chain = np.vstack([[(0.0, 20.0)], arc, [(20.0, 0.0)]])
    ents = D.fit_chain(chain)
    assert [type(x) for x in ents] == [D.Line, D.Arc, D.Line]
    assert ents[1].center == (0.0, 0.0) and ents[1].r == pytest.approx(10.0)


def test_short_concentric_arc_three_points():
    """Rotor bridge arcs can be three points over a fraction of a degree: kept as an arc (concentric)."""
    pts = _circle_pts((0, 0), 28.8, 1.5, 1.505, 3)
    (e,) = D.fit_chain(pts)
    assert isinstance(e, D.Arc) and e.center == (0.0, 0.0)


# ---- writer and reader ------------------------------------------------------------------------------------------

def test_writer_reader_round_trip(tmp_path):
    ents = [D.Line((0.0, 0.0), (1.25, -3.5), "MAGNETS"), D.Arc((1.0, 2.0), 3.0, 350.0, 20.0, "ROTOR_LAMINATION"),
            D.Circle((0.0, 0.0), 12.345678901, "STATOR_LAMINATION")]
    txt = D.dxf_text(ents, comment="test")
    assert txt.splitlines()[-1] == "EOF"
    doc = D.read_dxf(txt)
    assert doc["header"]["$ACADVER"][1] == "AC1009"
    assert doc["header"]["$INSUNITS"][70] == "4" and doc["header"]["$MEASUREMENT"][70] == "1"
    assert {"0", "MAGNETS", "ROTOR_LAMINATION", "STATOR_LAMINATION", "AXES"} <= set(doc["layers"])
    back = doc["entities"]
    assert [type(e) for e in back] == [D.Line, D.Arc, D.Circle]
    assert back[0].p1 == pytest.approx((1.25, -3.5)) and back[0].layer == "MAGNETS"
    assert (back[1].start_deg, back[1].end_deg) == (350.0, 20.0) and back[1].sweep_deg == pytest.approx(30.0)
    assert back[2].r == pytest.approx(12.345678901, abs=1e-10)


# ---- outlines of real designs -------------------------------------------------------------------------------------

def _dist_to_entities(P, ents):
    """Distance of each point to the nearest entity (exact for lines, arcs and circles)."""
    P = np.asarray(P, float)
    best = np.full(len(P), np.inf)
    for e in ents:
        if isinstance(e, D.Line):
            a, b = np.array(e.p0), np.array(e.p1)
            d = b - a
            t = np.clip(((P - a) @ d) / (d @ d), 0, 1)
            dist = np.hypot(*(P - (a + t[:, None] * d)).T)
        else:
            c = np.array(e.center)
            rel = P - c
            dist = np.abs(np.hypot(*rel.T) - e.r)
            if isinstance(e, D.Arc):
                ang = np.degrees(np.arctan2(rel[:, 1], rel[:, 0]))
                inside = (ang - e.start_deg) % 360.0 <= e.sweep_deg + 1e-9
                p0, p1 = e.endpoints()
                dend = np.minimum(np.hypot(*(P - p0).T), np.hypot(*(P - p1).T))
                dist = np.where(inside, dist, dend)
        best = np.minimum(best, dist)
    return best


@pytest.mark.parametrize("f", MOTORS)
def test_full_machine_round_trip_and_areas(f, designs, tmp_path):
    d = designs[f]
    der = derived(d)
    res = D.export_dxf(d, tmp_path / "m", parts=D.PARTS)
    assert res.dxf_path.name == "m.dxf" and res.note_path.name == "m.dxf.txt"
    doc = D.read_dxf(res.dxf_path)
    by = {}
    for e in doc["entities"]:
        by.setdefault(e.layer, []).append(e)
    assert set(by) == {"STATOR_LAMINATION", "ROTOR_LAMINATION", "MAGNETS", "WINDING", "AXES"}

    # every outline point of the program's geometry lies on the DXF entities within 1 um
    st, ro = der.stator, der.rotor
    stator_pts = np.vstack([st.slot_polygon(k) for k in range(st.inputs.Q)])
    stator_pts = stator_pts[np.abs(np.hypot(*stator_pts.T) - st.inputs.Ri) > 1e-6]     # mouth arcs are open
    assert _dist_to_entities(stator_pts, by["STATOR_LAMINATION"]).max() < 1e-3
    rotor_pts = np.vstack([p for k in range(ro.inputs.poles) for p in ro.pocket_polygons(k)])
    assert _dist_to_entities(rotor_pts, by["ROTOR_LAMINATION"]).max() < 1e-3
    mag_pts = np.vstack([p for k in range(ro.inputs.poles) for p in ro.magnet_polygons(k)])
    assert _dist_to_entities(mag_pts, by["MAGNETS"]).max() < 1e-9
    win_pts = np.vstack([st.winding_polygon(k) for k in range(st.inputs.Q)])
    assert _dist_to_entities(win_pts, by["WINDING"]).max() < 1e-9

    # closed outlines; counts as expected; lamination areas = the geometry modules' iron areas
    for layer in ("STATOR_LAMINATION", "ROTOR_LAMINATION", "MAGNETS", "WINDING"):
        loops, open_ = D.chain_loops(by[layer])
        assert open_ == [], layer
        assert len(loops) == res.counts[layer]["outlines"]
    sl, _ = D.chain_loops(by["STATOR_LAMINATION"])
    assert len(sl) == 2                                          # outer circle + bore-with-slots
    A = sorted((abs(D.loop_area(L)) for L in sl), reverse=True)
    # the geometry module samples the tooth-tip bore at 24 points, so its area is short by the chord segments
    # (up to 4e-5 on the small motors); the DXF arcs are exact
    assert A[0] - A[1] == pytest.approx(st.area_teeth_mm2 + st.area_yoke_mm2, rel=5e-5)
    rl, _ = D.chain_loops(by["ROTOR_LAMINATION"])
    n_pockets = ro.inputs.poles * len(ro.pockets)
    assert len(rl) == 2 + n_pockets
    A = sorted((abs(D.loop_area(L)) for L in rl), reverse=True)
    assert A[0] - sum(A[1:]) == pytest.approx(ro.iron_area_mm2, rel=2e-6)
    # rotor outlines do not overlap: pockets inside the rotor circle, outside the shaft, apart from each other
    outer, shaft, pockets = rl[0] if A else None, None, []
    loops = sorted(rl, key=lambda L: -abs(D.loop_area(L)))
    outer, rest = loops[0], loops[1:]
    shaft = min(rest, key=lambda L: np.hypot(*L.mean(axis=0)))
    pockets = [L for L in rest if L is not shaft]
    for i, P in enumerate(pockets):
        assert MplPath(outer).contains_points(P).all()
        assert not MplPath(shaft).contains_points(P).any()
        for Q2 in pockets[i + 1:]:
            assert not MplPath(Q2).contains_points(P).any()
    # magnets sit inside the pockets
    mloops, _ = D.chain_loops(by["MAGNETS"])
    for M in mloops:
        c = M.mean(axis=0)
        assert any(MplPath(P).contains_point(c) for P in pockets)
    # true arcs: the stator outline is lines + arcs only, the bore arcs concentric with the shaft
    arcs = [e for e in by["STATOR_LAMINATION"] if isinstance(e, D.Arc)]
    assert len(arcs) == st.inputs.Q and all(a.center == (0.0, 0.0) for a in arcs)
    assert all(a.r == pytest.approx(st.inputs.Ri, abs=1e-9) for a in arcs)
    circles = sorted(e.r for e in doc["entities"] if isinstance(e, D.Circle))
    assert circles == pytest.approx(sorted([st.inputs.Ro, ro.inputs.Rr, ro.inputs.Rsh]), abs=1e-9)


def test_rotor_angle_turns_rotor_only(designs, tmp_path):
    d = designs[PRIUS]
    a = D.lamination_outlines(d, D.PARTS, rotor_angle_deg=0.0)
    b = D.lamination_outlines(d, D.PARTS, rotor_angle_deg=11.0)
    for P, Q2 in zip(a.loops["STATOR_LAMINATION"], b.loops["STATOR_LAMINATION"]):
        assert np.array_equal(P, Q2)
    for P, Q2 in zip(a.loops["MAGNETS"], b.loops["MAGNETS"]):
        np.testing.assert_allclose(rotate(P, math.radians(11.0)), Q2, atol=1e-12)
    assert b.info["d_axis_deg"] == pytest.approx(11.0)


@pytest.mark.parametrize("f", MOTORS + [V10])
def test_segment_view(f, designs, tmp_path):
    d = designs[f]
    der = derived(d)
    st, ro = der.stator, der.rotor
    res = D.export_dxf(d, tmp_path / "s.dxf", parts=D.PARTS, view="segment", rotor_angle_deg=5.0)
    doc = D.read_dxf(res.dxf_path)
    by = {}
    for e in doc["entities"]:
        by.setdefault(e.layer, []).append(e)
    sl, op = D.chain_loops(by["STATOR_LAMINATION"])
    assert op == [] and len(sl) == 1
    assert abs(D.loop_area(sl[0])) * st.inputs.Q == pytest.approx(st.area_teeth_mm2 + st.area_yoke_mm2, rel=5e-5)
    rl, op = D.chain_loops(by["ROTOR_LAMINATION"])
    assert op == [] and len(rl) == 1 + len(ro.pockets)
    A = sorted((abs(D.loop_area(L)) for L in rl), reverse=True)
    assert (A[0] - sum(A[1:])) * ro.inputs.poles == pytest.approx(ro.iron_area_mm2, rel=2e-6)
    assert res.counts["MAGNETS"]["outlines"] == len(ro.magnets)
    assert res.counts["WINDING"]["outlines"] == 1
    lo, hi = res.info["rotor_window_deg"]
    assert hi - lo == pytest.approx(360.0 / ro.inputs.poles) and (lo + hi) / 2 == pytest.approx(5.0)


def test_parts_layers_and_side_note(designs, tmp_path):
    d = designs[REF_I]
    res = D.export_dxf(d, tmp_path / "r.dxf")
    assert list(res.counts) == ["STATOR_LAMINATION", "ROTOR_LAMINATION", "MAGNETS"]
    doc = D.read_dxf(res.dxf_path)
    assert {e.layer for e in doc["entities"]} == set(res.counts)
    note = res.note_path.read_text(encoding="utf-8")
    for s in ("Ref-I", "r.dxf", "Key dimensions", "Stator outer diameter Dso", "Air gap g",
              "not a manufacturing drawing", "keyway", "kerf"):
        assert s in note
    res = D.export_dxf(d, tmp_path / "rotor_only.dxf", parts=("rotor", "axes"), note=False)
    assert list(res.counts) == ["ROTOR_LAMINATION", "AXES"] and res.note_path is None
    assert res.counts["AXES"]["LINE"] == 2
    with pytest.raises(D.DxfExportError, match="Unknown part"):
        D.export_dxf(d, tmp_path / "x.dxf", parts=("stator", "shaft"))
    with pytest.raises(D.DxfExportError, match="at least one"):
        D.export_dxf(d, tmp_path / "x.dxf", parts=())
    with pytest.raises(D.DxfExportError, match="Unknown view"):
        D.export_dxf(d, tmp_path / "x.dxf", view="pole")


def test_geometry_errors_refused(designs, tmp_path):
    d = designs[REF_I].model_copy(deep=True)
    d.rotor.Dsh_mm = d.stator.Dsi_mm             # shaft as large as the bore: invalid rotor
    with pytest.raises(D.DxfExportError, match="geometry errors"):
        D.export_dxf(d, tmp_path / "bad.dxf")


def test_shallow_kink_is_not_an_arc():
    """A V pocket at alpha 175 deg has a pocket bottom of two nearly straight lines meeting in a 5 deg kink, with a
    short flat between: five points within 1 um of one circle but unevenly spaced. They must stay lines (found by
    the fuzz below; the pocket area was 2 % wrong)."""
    P = np.array([(-9.12546, 31.8622), (-0.13451, 31.45868), (0.0, 31.45868), (0.13451, 31.45868),
                  (9.12546, 31.8622)])
    assert all(isinstance(e, D.Line) for e in D.fit_chain(P))


def test_fuzz_closed_outlines_and_areas():
    """40 random valid designs (open / semi-closed slots, posts, part-width magnets, V angles 110-175 deg)."""
    import random
    rnd = random.Random(7)
    bases = [api.load(f) for f in MOTORS + [V10]]
    done = 0
    while done < 40:
        d = rnd.choice(bases).model_copy(deep=True)
        s, r = d.stator, d.rotor
        s.bso_mm *= rnd.uniform(0.3, 4)
        s.wt_mm *= rnd.uniform(0.7, 1.3)
        r.magnet_fill = rnd.choice([1.0, rnd.uniform(0.3, 1)])
        r.tb_mm *= rnd.uniform(0.5, 2)
        if r.topology == "V":
            r.tc_mm = rnd.choice([0.0, rnd.uniform(0, 3)])
            r.alpha_deg = rnd.uniform(110, 175)
        der = derived(d)
        if der.stator is None or der.rotor is None:
            continue
        done += 1
        for view in D.VIEWS:
            o = D.lamination_outlines(d, D.PARTS, view, rnd.uniform(-30, 30))
            doc = D.read_dxf(D.dxf_text(D.outline_entities(o)))
            for layer in ("STATOR_LAMINATION", "ROTOR_LAMINATION", "MAGNETS", "WINDING"):
                loops, op = D.chain_loops([e for e in doc["entities"] if e.layer == layer])
                assert op == [] and len(loops) == len(o.loops[layer]), (d.name, view, layer)
            if view == "full":
                rl, _ = D.chain_loops([e for e in doc["entities"] if e.layer == "ROTOR_LAMINATION"])
                A = sorted((abs(D.loop_area(L)) for L in rl), reverse=True)
                assert A[0] - sum(A[1:]) == pytest.approx(der.rotor.iron_area_mm2, rel=1e-5), d.name
                sl, _ = D.chain_loops([e for e in doc["entities"] if e.layer == "STATOR_LAMINATION"])
                A = sorted((abs(D.loop_area(L)) for L in sl), reverse=True)
                assert A[0] - A[1] == pytest.approx(der.stator.area_teeth_mm2 + der.stator.area_yoke_mm2, rel=1e-4)
