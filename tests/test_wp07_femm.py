"""WP07: FEMM model generator (geometry, materials, winding, rotation conventions) and the comparison harness,
tested without FEMM through the stand-in ``benchmarks.femm.fake`` (which answers with the MEC's own values)."""

import math

import numpy as np
import pytest

from benchmarks.femm import driver as D
from benchmarks.femm import points as P
from benchmarks.femm import reader as R
from benchmarks.femm.fake import FakeFemm
from benchmarks.femm.model import (GROUP_ROTOR, build_model, check_model, femm_rotor_angle, point_in_polygon,
                                   region_points)
from fluxpathsim import api
from fluxpathsim.model import derived

pytestmark = pytest.mark.femm

REF_I = "benchmarks/ref_i_oilpump.ipm.json"
REF_V = "benchmarks/ref_v_prius2004.ipm.json"


def _double_layer_prius():
    d = api.load(REF_V)
    d.winding.layers, d.winding.coil_pitch_slots, d.winding.Nph = 2, 5, 64   # 16 coils of 4 turns
    d.name = "Prius, double layer 5/6"
    return d


@pytest.fixture(scope="module")
def ref_i():
    return api.load(REF_I)


@pytest.fixture(scope="module", params=["ref_i", "ref_v", "ref_v_dl", "bar_fill"])
def design(request):
    if request.param == "ref_i":
        return api.load(REF_I)
    if request.param == "ref_v":
        return api.load(REF_V)
    if request.param == "ref_v_dl":
        return _double_layer_prius()
    d = api.load(REF_I)                                   # bar rotor with a partly filled magnet slot (D30)
    d.rotor.magnet_fill = 0.8
    return d


def test_model_is_sound(design):
    m = build_model(design)
    assert check_model(m) == []
    der = derived(design)
    st, ro, w = der.stator, der.rotor, der.winding
    Q, poles, pos = st.inputs.Q, ro.inputs.poles, w.layout.positions
    regions = [lb.region for lb in m.labels]
    assert sum(r.startswith("winding[") for r in regions) == Q * pos
    assert sum(r.startswith("magnet[") for r in regions) == poles * len(ro.magnet_polygons(0))
    for r in ("stator_iron", "rotor_iron", "air_gap_rotor", "air_gap_stator", "shaft"):
        assert regions.count(r) == 1
    # conductors: every phase carries 2 Nph a conductors, balanced
    for c, turns in m.phase_turns().items():
        assert sum(abs(t) for t in turns) == 2 * design.winding.Nph * design.winding.a and sum(turns) == 0
    # labels lie in the regions they name
    for lb in m.labels:
        if lb.region.startswith("winding["):
            k = int(lb.region[8:].split("]")[0])
            assert point_in_polygon(lb.x, lb.y, st.winding_polygon(k))
        if lb.region.startswith("magnet["):
            k, i = (int(s) for s in lb.region[7:-1].split("]["))
            assert point_in_polygon(lb.x, lb.y, ro.magnet_polygons(k)[i])
        if lb.region.startswith("pocket["):
            assert not any(point_in_polygon(lb.x, lb.y, mg) for k in range(poles) for mg in ro.magnet_polygons(k))
            assert any(point_in_polygon(lb.x, lb.y, pk) for k in range(poles) for pk in ro.pocket_polygons(k))
    gap = {lb.region: math.hypot(lb.x, lb.y) for lb in m.labels if lb.region.startswith("air_gap")}
    assert ro.inputs.Rr < gap["air_gap_rotor"] < m.r_age_in < m.r_age_out < gap["air_gap_stator"] < st.inputs.Ri
    # AGE arcs make two full circles; the outer circle carries A = 0
    age = [a for a in m.arcs if a.boundary == "AGE"]
    assert sum(a.angle_deg for a in age) == pytest.approx(720.0)
    assert sum(a.angle_deg for a in m.arcs if a.boundary == "A0") == pytest.approx(360.0)
    assert all(lb.group == GROUP_ROTOR for lb in m.labels if lb.region.startswith(("magnet", "pocket")))


def test_winding_matches_the_mec_tooth_turns(design):
    """The FEMM conductors reproduce the MEC's tooth turns (same slot numbering, signs and parallel paths)."""
    m = build_model(design)
    w = derived(design).winding
    Q = design.stator.Q
    n = np.zeros((3, Q))
    for lb in m.labels:
        if lb.circuit:
            k = int(lb.region[8:].split("]")[0])
            n["ABC".index(lb.circuit), k] += lb.turns
    W = np.concatenate([np.zeros((3, 1)), np.cumsum(n, axis=1)[:, :-1]], axis=1)
    W -= W.mean(axis=1, keepdims=True)
    assert np.allclose(W / design.winding.a, w.tooth_turns)


@pytest.mark.slow
def test_pocket_pieces_and_materials():
    d = api.load(REF_V)                                   # V with no centre post: end barriers + vertex triangle
    m = build_model(d)
    assert sum(lb.region.startswith("pocket[0][") for lb in m.labels) == 3
    steel = m.materials[d.materials.steel]
    B, H = np.array(steel.bh).T
    assert np.all(np.diff(B) > 0) and np.all(np.diff(H) > 0) and B.max() >= 2.9 and steel.lam_fill == d.materials.kst
    mag = [v for k, v in m.materials.items() if k.startswith(d.materials.magnet)][0]
    assert mag.Hc == pytest.approx(mag.mu_x and 1.05417 / (4e-7 * math.pi * mag.mu_x), rel=1e-4)
    lin = build_model(d, linear=True)
    assert all(not v.bh for v in lin.materials.values()) and any("linear" in k for k in lin.materials)
    # magnets of pole 0 point outward (north pole on +y), pole 1 inward
    dirs = {lb.region: lb.magdir for lb in m.labels if lb.region.startswith("magnet[")}
    assert all(0 < dirs[f"magnet[0][{i}]"] < 180 for i in range(2))
    assert femm_rotor_angle(math.radians(10)) == pytest.approx(-10.0)


def test_region_points_finds_every_piece():
    sq = np.array([[0, 0], [10, 0], [10, 4], [0, 4]], float)
    wall = np.array([[4, -1], [6, -1], [6, 5], [4, 5]], float)        # cuts the square in two
    pts = region_points(sq, [wall])
    assert len(pts) == 2 and sorted(round(a) for *_, a in pts) == [16, 16]
    assert len(region_points(sq)) == 1


def test_draw_with_the_fake(ref_i, tmp_path):
    m = build_model(ref_i)
    f = FakeFemm(ref_i)
    path = D.draw(f, m, tmp_path / "m.fem")
    assert f.saved == str(path) and len(f.nodes) == len(m.nodes) and len(f.segments) == len(m.segments)
    assert len(f.arcs) == len(m.arcs) and len(f.block_props) == len(m.labels)
    assert f.bounds["AGE"][8] == D.BDRY_PERIODIC_AIR_GAP and set(f.circuits) == {"A", "B", "C"}
    assert len(f.bh[ref_i.materials.steel]) > 20
    # winding labels carry their circuit and signed turns
    props = [p for _, p in f.block_props if p[3]]
    assert all(p[0] == "Copper" and p[6] != 0 for p in props)


@pytest.mark.slow
def test_points_and_dry_run_comparison(ref_i, tmp_path):
    sp, rp = P.parts(ref_i)
    nl = P.noload_points(ref_i, 12, sp)
    assert len(nl) == 12 and nl[0]["theta_r"] == pytest.approx(sp.phi_A)
    from fluxpathsim import performance
    from fluxpathsim.fluxmap import FluxMapSettings
    mach = performance.machine_model(ref_i, map_settings=FluxMapSettings(n_id=11, n_iq=11, n_theta=3))
    mt = P.mtpa_points(ref_i, 3, machine=mach, sp=sp)
    assert len(mt) == 3 * 9 and {p["point"] for p in mt} >= {"zero", "mtpa_1", "q_0.5"}
    mp = P.map_points(ref_i, 3, 1, sp=sp)
    assert len(mp) == 9 and min(p["id"] for p in mp) == pytest.approx(-1.2 * ref_i.operating.Imax_A)

    m = build_model(ref_i)
    f = FakeFemm(ref_i)
    D.draw(f, m, tmp_path / "m.fem")
    csv_path = D.run_points(f, m, sp, nl, tmp_path / "noload.csv", "noload", ["design: test"])
    D.run_points(f, m, sp, mt, tmp_path / "mtpa.csv", "mtpa", ["design: test", "linear steel: False"])
    header, rows = R.read_csv(csv_path)
    assert header == ["design: test"] and len(rows) == 12 and set(rows[0]) == set(D.CSV_FIELDS)
    c = R.compare_noload(ref_i, rows)
    assert c["conventions_ok"] and not c["mirror_suspected"] and abs(c["psi1_err_pct"]) < 1e-6
    _, rows = R.read_csv(tmp_path / "mtpa.csv")
    cp = R.compare_points(ref_i, rows)
    for k, (fv, mv) in cp["metrics"].items():
        assert mv == pytest.approx(fv, rel=1e-6, abs=1e-12)
    md = R.write_report(ref_i, tmp_path / "mtpa.csv")
    text = md.read_text()
    assert "Torque on MTPA at 100 % Imax" in text and "MISS" not in text and (tmp_path / "mtpa_mtpa.png").exists()


def test_rotation_sign_error_is_detected(ref_i, tmp_path, monkeypatch):
    """If FEMM turned the rotor the other way, the no-load check says so."""
    sp, _ = P.parts(ref_i)
    m = build_model(ref_i)
    f = FakeFemm(ref_i)
    D.draw(f, m, tmp_path / "m.fem")
    monkeypatch.setattr(D, "femm_rotor_angle", lambda th: math.degrees(th) - 2 * math.degrees(sp.phi_A))
    D.run_points(f, m, sp, P.noload_points(ref_i, 12, sp), tmp_path / "nl.csv", "noload")
    c = R.compare_noload(ref_i, R.read_csv(tmp_path / "nl.csv")[1])
    assert not c["conventions_ok"] and c["mirror_suspected"]
    assert "wrong way" in R.write_report(ref_i, tmp_path / "nl.csv").read_text()


def test_setup_check_with_the_fake(tmp_path):
    f = FakeFemm()
    r = D.check_setup(f, tmp_path)
    # every edge joins nodes that exist when it is drawn (the fake refuses otherwise): 12 core outline + gap
    # closure + 3 rectangles of 4
    assert len(f.segments) == 12 + 1 + 3 * 4 and len(f.nodes) == 12 + 3 * 4
    assert r["L_ideal_H"] == pytest.approx(4e-7 * math.pi * 100 ** 2 * 200e-6 / 1e-3) and "ratio" in r


def test_fake_refuses_edges_without_nodes():
    f = FakeFemm()
    f.mi_addnode(0, 0)
    with pytest.raises(ValueError, match="nearest node"):
        f.mi_addsegment(0, 0, 1, 0)


@pytest.mark.slow
def test_command_line_dry_run(tmp_path, capsys):
    from benchmarks.femm import run_femm
    assert run_femm.main(["build", REF_I, "--dry-run", "--out", str(tmp_path)]) == 0
    assert (tmp_path / "model.png").exists() and (tmp_path / "model.fem").name == "model.fem"
    assert run_femm.main(["noload", REF_I, "--dry-run", "--positions", "6", "--out", str(tmp_path)]) == 0
    out = capsys.readouterr().out
    assert "Conventions OK" in out and (tmp_path / "noload.csv").exists()
    assert run_femm.main(["map", REF_I, "--dry-run", "--grid", "3", "--positions", "1", "--out", str(tmp_path)]) == 0
    assert run_femm.main(["compare", REF_I, str(tmp_path / "noload.csv"), "--out", str(tmp_path)]) == 0


def test_age_strip_is_unmeshed_and_every_region_has_one_label(design):
    """FEMM stops with "Material properties have not been defined for all regions" if any region (including the
    strip between the two air-gap element arcs) has no label: the strip carries "<No Mesh>"; every other region
    exactly one label (found from the exact planar graph, not a raster)."""
    from benchmarks.femm.model import NO_MESH, faces, label_regions, unlabelled_regions
    m = build_model(design)
    assert unlabelled_regions(m) == []
    age = [lb for lb in m.labels if lb.material == NO_MESH]
    assert len(age) == 1 and m.r_age_in < math.hypot(age[0].x, age[0].y) < m.r_age_out
    reg = label_regions(m)
    assert (reg >= 0).all() and len(set(reg.tolist())) == len(m.labels) == len(faces(m))


def test_check_finds_unlabelled_regions_and_slivers(ref_i):
    from benchmarks.femm.model import NO_MESH
    m = build_model(ref_i)
    m2 = build_model(ref_i)
    m2.labels = [lb for lb in m2.labels if lb.material != NO_MESH]          # the bug Paul's FEMM run found
    assert any("no block label" in p for p in check_model(m2))
    # a 1 um sliver along a slot side: a node pair offset from an existing segment, joined to it
    a, b, g = m.segments[0]
    (xa, ya), (xb, yb) = m.nodes[a], m.nodes[b]
    nx_, ny_ = -(yb - ya), xb - xa
    L = math.hypot(nx_, ny_)
    m.nodes = list(m.nodes) + [(xa + 0.3 * (xb - xa) + 1e-3 * nx_ / L, ya + 0.3 * (yb - ya) + 1e-3 * ny_ / L)]
    k = len(m.nodes) - 1
    m.segments = [s for s in m.segments if s[:2] != (a, b)] + [(a, k, g), (k, b, g)] + [(a, b, g)]
    assert any("no block label" in p for p in check_model(m))


@pytest.mark.slow
def test_model_is_robust_to_last_digit_rounding(monkeypatch):
    """Paul's Windows run drew the Prius with 589 nodes against 590 here: the polyline simplification keeps
    different collinear points when coordinates differ in the last bits. Perturbed inputs must still give a sound
    model (one label per region)."""
    import benchmarks.femm.model as M
    orig = M.simplify_polygon
    counts = set()
    for seed in range(4):
        rng = np.random.default_rng(seed)
        monkeypatch.setattr(M, "simplify_polygon", lambda poly, tol=M.DP_TOL: orig(
            np.asarray(poly, float) * (1 + rng.normal(0, 1e-13, np.shape(poly))), tol))
        m = M.build_model(api.load(REF_V))
        counts.add(len(m.nodes))
        assert M.check_model(m) == []
    assert len(counts) > 1                    # the perturbation does change the drawing, as on Paul's machine


@pytest.mark.slow
def test_only_and_keep_ans(tmp_path, monkeypatch, capsys):
    from benchmarks.femm import run_femm
    """--only solves a subset into its own CSV (the full run's files stay); --keep-ans copies each point's .ans."""
    out = str(tmp_path)
    assert run_femm.main(["mtpa", REF_I, "--dry-run", "--positions", "2", "--out", out]) == 0
    full = (tmp_path / "mtpa.csv").read_text()
    orig = D.solve_point

    def solve_and_write_ans(femm, m, th, i_abc, p):           # the stand-in writes no .ans: fake one
        r = orig(femm, m, th, i_abc, p)
        (tmp_path / "model.ans").write_text(f"theta {th}")
        return r
    monkeypatch.setattr(D, "solve_point", solve_and_write_ans)
    assert run_femm.main(["mtpa", REF_I, "--dry-run", "--positions", "2", "--only", "zero,q_1", "--keep-ans",
                          "--out", out]) == 0
    assert (tmp_path / "mtpa.csv").read_text() == full
    _, rows = R.read_csv(tmp_path / "mtpa_zero-q_1.csv")
    assert sorted({r["point"] for r in rows}) == ["q_1", "zero"] and len(rows) == 4
    kept = sorted(p.name for p in (tmp_path / "ans").iterdir())
    assert kept == ["mtpa_q_1_pos0.ans", "mtpa_q_1_pos1.ans", "mtpa_zero_pos0.ans", "mtpa_zero_pos1.ans"]
    # gap-integral torque is reported in the MEC's sense (equal to the flux-linkage torque with the stand-in)
    for r in rows:
        assert r["torque_gap_Nm"] == pytest.approx(r["torque_dq_Nm"], rel=1e-6, abs=1e-9)
    with pytest.raises(SystemExit):
        run_femm.main(["mtpa", REF_I, "--dry-run", "--only", "nope", "--out", out])
