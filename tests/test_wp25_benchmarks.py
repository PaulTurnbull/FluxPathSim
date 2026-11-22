"""WP25: benchmark set, FEMM batch tooling (mesh settings, resume, magnet shift, batch) and the accuracy harness,
all through the FEMM stand-in (``benchmarks/femm/fake.py``)."""

import json
import math
from pathlib import Path

import numpy as np
import pytest

from benchmarks import accuracy_report as AR
from benchmarks import benchmark_set as BS
from benchmarks.femm import batch as B
from benchmarks.femm import mesh as M
from benchmarks.femm import reader as R
from benchmarks.femm import run_femm
from benchmarks.femm.fake import FakeFemm
from benchmarks.femm.model import build_model, check_model, shift_magnet
from fluxpathsim.model import MotorDesign, check, derived

pytestmark = pytest.mark.femm

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
REF_I = str(BENCH / "ref_i_oilpump.ipm.json")


# ---- the set ------------------------------------------------------------------------------------------------

def test_set_loads_checks_and_covers_the_spec():
    cov = BS.coverage()
    assert cov["ok"] and cov["n"] >= 6
    assert set(cov["combos"]) == {("V", "ISDW"), ("V", "FSCW"), ("I", "ISDW"), ("I", "FSCW"), ("VV", "ISDW"), ("SPM", "FSCW")}   # WP35, WP36
    keys = [b.key for b in BS.BENCHMARKS]
    assert len(set(keys)) == len(keys)
    names = set()
    for b in BS.BENCHMARKS:
        d = b.design()
        assert not [i for i in check(d) if i.level == "error"], b.key
        assert BS.winding_kind(d) == b.winding, b.key
        assert d.rotor.topology == b.topology and (float(getattr(d.rotor, "tc_mm", 0) or 0) > 0) == b.post
        assert d.name not in names and "Prius" not in d.description or b.key == "ref_v_prius2004"
        names.add(d.name)
    assert {b.half for b in BS.BENCHMARKS} == {0, 1}


def test_made_up_designs_match_their_script():
    import importlib.util
    spec = importlib.util.spec_from_file_location("mk", BENCH / "make_benchmark_set.py")
    mk = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mk)
    for stem, make in mk.DESIGNS.items():
        assert MotorDesign.load(BENCH / "set" / f"{stem}.ipm.json") == make()


def test_input_hash_ignores_names_only():
    d = BS.load("ref_i_oilpump")
    h = BS.input_hash(d)
    d2 = d.model_copy(deep=True)
    d2.name, d2.description = "other", "other"
    assert BS.input_hash(d2) == h
    d2.rotor.lm_mm += 0.1
    assert BS.input_hash(d2) != h


def test_select_and_run_dirs(tmp_path):
    assert [b.key for b in BS.select("ref_i_oilpump,bench_v10_fscw")] == ["ref_i_oilpump", "bench_v10_fscw"]
    with pytest.raises(KeyError):
        BS.select("nope")
    old = BS.Benchmark("renamed", "set/bench_v10_fscw.ipm.json", "V", "FSCW", True, "made-up",
                       run_dirs=("Old Folder Name",))
    assert old.run_dir(tmp_path) == tmp_path / "renamed"
    (tmp_path / "Old Folder Name").mkdir()
    assert old.run_dir(tmp_path) == tmp_path / "Old Folder Name"


@pytest.mark.parametrize("key", [b.key for b in BS.BENCHMARKS])
def test_every_benchmark_makes_a_sound_femm_model(key):
    m = build_model(BS.load(key))
    assert check_model(m) == []


# ---- mesh settings and magnet shift ---------------------------------------------------------------------------

@pytest.mark.slow
def test_mesh_settings_change_mesh_sizes_only():
    d = BS.load("ref_i_oilpump")
    base = build_model(d, **M.get("baseline").build_kwargs(d))
    for name in M.MESH_SETTINGS:
        m = build_model(d, **M.get(name).build_kwargs(d))
        assert m.nodes == base.nodes and len(m.labels) == len(base.labels)
    m = build_model(d, **M.get("gap-half-iron-smart-off").build_kwargs(d))
    iron = {lb.region: lb.meshsize for lb in m.labels if lb.region in ("stator_iron", "rotor_iron")}
    assert iron == {"stator_iron": pytest.approx(d.stator.wt_mm / 3), "rotor_iron": pytest.approx(d.stator.wt_mm / 3)}
    gap = [lb.meshsize for lb in m.labels if lb.region.startswith("air_gap")]
    assert gap == [pytest.approx(0.5 * d.stator.g_mm)] * 2 and m.smartmesh == 0
    fake = FakeFemm(d)
    from benchmarks.femm.driver import draw
    draw(fake, m, "/tmp/x.fem")
    assert ("mi_smartmesh", (0,)) in fake.calls
    with pytest.raises(KeyError):
        M.get("nope")


@pytest.mark.slow
@pytest.mark.parametrize("key", ["ref_v_prius2004", "ref_i_oilpump"])
def test_magnet_shift_moves_magnets_along_their_slots(key):
    d = BS.load(key).model_copy(deep=True)
    d.rotor.magnet_fill = 0.9                               # the magnet shorter than its slot, so it can move
    ro = derived(d).rotor
    travel = 0.5 * (1 - d.rotor.magnet_fill) * d.rotor.wm_mm
    for s in (-1.0, 1.0):
        m = build_model(d, magnet_shift=s)
        assert check_model(m) == []
    for k in range(2):
        for P in ro.magnet_polygons(k):
            c0 = np.asarray(P).mean(axis=0)
            c1 = shift_magnet(P, travel, ro.pole_angle(k)).mean(axis=0)
            assert np.hypot(*(c1 - c0)) == pytest.approx(travel)
            if d.rotor.topology == "V":
                assert np.hypot(*c1) > np.hypot(*c0)          # towards the bridge end: outwards
    with pytest.raises(ValueError):
        build_model(d, magnet_shift=1.5)


@pytest.mark.slow
def test_mesh_stage_dry_run(tmp_path, capsys):
    assert run_femm.main(["mesh", REF_I, "--dry-run", "--settings", "gap-half,smart-off", "--out", str(tmp_path)]) == 0
    rows = M.mesh_rows(tmp_path / "mesh.csv")
    assert [r["setting"] for r in rows] == ["baseline", "gap-half", "smart-off"]
    assert all(abs(r["d_torque_pct"]) < 1e-9 and r["nodes"] > 0 for r in rows)
    assert "Suggested for the batch runs" in (tmp_path / "mesh_compare.md").read_text()


# ---- resume ---------------------------------------------------------------------------------------------------

@pytest.mark.slow
def test_resume_solves_only_missing_points(tmp_path):
    out = str(tmp_path)
    assert run_femm.main(["noload", REF_I, "--dry-run", "--positions", "6", "--out", out]) == 0
    p = tmp_path / "noload.csv"
    lines = p.read_text().splitlines()
    assert any(ln.startswith("# input hash:") for ln in lines) and any(ln == "# mesh: baseline" for ln in lines)
    p.write_text("\n".join(lines[:-2]) + "\n")                # an interrupted run: last two points missing
    r = run_femm.run_stage(FakeFemm(BS.load("ref_i_oilpump")), REF_I, "noload", out=out, positions=6, resume=True,
                           dry_run=True, log=lambda *_: None)
    assert (r["solved"], r["skipped"]) == (2, 4)
    _, rows = R.read_csv(p)
    assert sorted(int(x["position"]) for x in rows) == list(range(6))
    # a complete file is accepted whatever its mesh; adding points with another mesh is refused
    r = run_femm.run_stage(FakeFemm(), REF_I, "noload", out=out, positions=6, resume=True, mesh="gap-half",
                           dry_run=True, log=lambda *_: None)
    assert (r["solved"], r["skipped"]) == (0, 6)
    p.write_text("\n".join(p.read_text().splitlines()[:-1]) + "\n")
    with pytest.raises(RuntimeError, match="mesh"):
        run_femm.run_stage(FakeFemm(), REF_I, "noload", out=out, positions=6, resume=True, mesh="gap-half",
                           dry_run=True, log=lambda *_: None)


# ---- batch and accuracy harness -------------------------------------------------------------------------------

class ScaledFemm(FakeFemm):
    """The stand-in with FEMM's 2-D flux linkages scaled: a known model 'error'."""
    factor = 1.05

    def mi_analyze(self, *a):
        super().mi_analyze(*a)
        lam, cur, T = self._last
        self._last = (lam * self.factor, cur, T * self.factor)


@pytest.fixture(scope="module")
def dry_set(tmp_path_factory):
    """Ref-I through every batch stage with the stand-in (map 5 x 5 x 1)."""
    runs = tmp_path_factory.mktemp("runs")
    b = BS.get("ref_i_oilpump")
    js = B.jobs([b], B.STAGE_ORDER, grid=5, positions=1, runs=runs)
    assert [j[1] for j in js] == ["noload", "mtpa", "envelope", "map"]    # fill 1: no shift job
    res = B.run(js, mesh="baseline", grid=5, positions=1, femm=FakeFemm(b.design()), dry_run=True,
                log=lambda *_: None)
    assert [r[3] for r in res] == ["ok"] * 4
    return runs


@pytest.mark.slow
def test_plan_counts_and_resume(dry_set):
    js = B.jobs([BS.get("ref_i_oilpump")], ["noload", "mtpa", "map"], grid=5, positions=1, runs=dry_set)
    txt = B.plan_text(js, "baseline", dry_set)
    assert "ref_i_oilpump" in txt and "Known time" in txt
    assert all(B.done_points(f, st) == n for _, st, _, f, n in js)


@pytest.mark.slow
def test_harness_on_the_stand_in_is_exact(dry_set, tmp_path):
    md = AR.write([BS.get("ref_i_oilpump")], runs=dry_set, out=tmp_path, log=lambda *_: None)
    text = md.read_text()
    assert "MISS" not in text and "coverage" in text
    r = AR.analyse(BS.get("ref_i_oilpump"), dry_set, log=lambda *_: None)
    assert r["stages"] == ["noload", "mtpa", "envelope", "map"]
    kinds = {c.kind for c in r["checks"]}
    assert kinds == {"psi_m", "Ld", "Lq", "T", "envelope", "base_speed", "max_power", "efficiency"}
    for c in r["checks"]:
        assert abs(c.err) < 1e-4, (c.quantity, c.at, c.err)
    mp = r["map"]
    assert np.nanmax(np.abs(mp["err_d"])) < 1e-6 and mp["map_vs_direct"] < 1e-6
    assert (tmp_path / "accuracy_checks.csv").exists() and (tmp_path / "accuracy_map_ref_i_oilpump.png").exists()


@pytest.mark.slow
def test_femm_flux_map_rebuilds_the_mec_map(dry_set):
    from fluxpathsim.fluxmap import FluxMapSettings, flux_map
    from fluxpathsim.mec import machine
    d = BS.load("ref_i_oilpump")
    sp, _ = machine.machine_parts(d, saturable=True)
    _, rows = R.read_csv(dry_set / "ref_i_oilpump" / "map.csv")
    fm = AR.femm_flux_map(d, rows, sp)
    ref = flux_map(d, FluxMapSettings(n_id=5, n_iq=5, n_theta=1))
    assert fm.shape == ref.shape
    assert np.allclose(fm.lambda_d, ref.lambda_d, atol=1e-7) and np.allclose(fm.lambda_q, ref.lambda_q, atol=1e-7)
    with pytest.raises(ValueError, match="incomplete"):
        AR.femm_flux_map(d, rows[:-1], sp)


def test_known_error_is_measured_and_budget_adds_up(tmp_path, monkeypatch):
    runs = tmp_path
    b = BS.get("ref_i_oilpump")
    js = B.jobs([b], ["mtpa"], runs=runs)
    B.run(js, mesh="baseline", grid=5, positions=1, femm=ScaledFemm(b.design()), dry_run=True, log=lambda *_: None)
    r = AR.analyse(b, runs, log=lambda *_: None)
    psi = next(c for c in r["checks"] if c.kind == "psi_m")
    d = b.design()
    from fluxpathsim.model import derived as der
    # FEMM 2-D flux linkage is 5 % larger; at id = iq = 0 the end-winding term is zero
    assert psi.err == pytest.approx(100 * (1 / 1.05 - 1), abs=1e-6)
    for bud in r["budget"]:
        assert sum(bud["terms"].values()) == pytest.approx(bud["dT"], rel=1e-9, abs=1e-12)
    assert r["budget"] and der(d).winding is not None


@pytest.mark.slow
def test_stale_results_are_left_out(dry_set, tmp_path):
    import shutil
    runs = tmp_path / "runs"
    shutil.copytree(dry_set, runs)
    p = runs / "ref_i_oilpump" / "mtpa.csv"
    p.write_text(p.read_text().replace("# input hash: ", "# input hash: 000"))
    r = AR.analyse(BS.get("ref_i_oilpump"), runs, log=lambda *_: None)
    assert "mtpa" not in r["stages"] and any("different design inputs" in n for n in r["notes"])


def test_calibration_check_math():
    def res(key, femm, mec):
        return {"benchmark": BS.get(key), "checks": [AR.Check("psi_m", "id = iq = 0", femm, mec, "mWb",
                                                               AR._pct(mec, femm), 10, "psi_m")]}
    # every motor 10 % low: one factor fixes both halves
    results = [res(b.key, 1.0, 0.9) for b in BS.BENCHMARKS]
    c = AR.calibration_check(results)
    assert c["helps"] and all(f["factor"] == pytest.approx(1 / 0.9) and f["rms_after"] < 1e-9 for f in c["folds"])
    bias = AR.bias_table(results)
    assert bias[0]["mean"] == pytest.approx(-10.0) and bias[0]["std"] == pytest.approx(0.0, abs=1e-9)


@pytest.mark.slow
def test_shift_analysis_reads_shift_runs(tmp_path):
    d = BS.load("ref_i_oilpump").model_copy(deep=True)
    d.rotor.magnet_fill = 0.9                               # the magnet shorter than its slot, so it can move
    (tmp_path / "shift.ipm.json").write_text(d.to_json())
    b = BS.Benchmark("ref_i_shift", str(tmp_path / "shift.ipm.json"), "I", "FSCW", False, "made-up")
    from benchmarks.femm.reader import compare_points
    from fluxpathsim.mec import machine
    parts = machine.machine_parts(d, saturable=True)
    pts = [{"point": n, "position": 0, "theta_r": float(parts[0].phi_A), "id": i_d, "iq": i_q}
           for n, i_d, i_q in (("zero", 0.0, 0.0), ("mtpa_1", -20.0, 50.0))]
    centre = run_femm.run_stage(FakeFemm(d), b.path, "mtpa", out=tmp_path / b.key, points=pts, only="zero,mtpa_1",
                                dry_run=True, log=lambda *_: None)
    for s in (-1.0, 1.0):
        run_femm.run_stage(FakeFemm(d), b.path, "mtpa", out=tmp_path / f"{b.key}_shift{s:+g}", points=pts,
                           only="zero,mtpa_1", magnet_shift=s, dry_run=True, log=lambda *_: None)
    _, rows = R.read_csv(centre["csv"])
    cmp = compare_points(d, rows, parts)
    out = AR.shift_analysis(b, tmp_path, d, cmp, parts)
    assert [o["shift"] for o in out] == [-1.0, 1.0]
    assert all(abs(o["psi_m_change_pct"]) < 1e-9 and abs(o["torque_change_pct"]) < 1e-9 for o in out)


@pytest.mark.slow
def test_branch_groups_from_kept_solutions(dry_set, tmp_path, monkeypatch):
    """With a kept .ans present, groups sum the per-branch comparison (fields stubbed: the stand-in writes none)."""
    from benchmarks.femm import fields as FF
    b = BS.get("ref_i_oilpump")
    d = b.design()
    ans = dry_set / "ref_i_oilpump" / "ans"
    ans.mkdir(exist_ok=True)
    (ans / "mtpa_q_1_pos2.ans").write_text("stub")
    monkeypatch.setattr(FF, "read_ans", lambda p: None)
    monkeypatch.setattr(FF, "Field", lambda sol, th, r: None)

    def fake_compare(snap, field, kst, L):
        return [{"key": br.key, "phi_mec_mWb": br.flux_Wb * 1e3, "phi_femm_mWb": br.flux_Wb * 1e3 / 1.1,
                 "B_mec_T": 1.0, "B_femm_T": 0.9} for br in snap.branches if br.key.startswith(("stator", "rotor"))]
    monkeypatch.setattr(FF, "compare_branches", fake_compare)
    from fluxpathsim.mec import machine
    parts = machine.machine_parts(d, saturable=True)
    _, rows = R.read_csv(dry_set / "ref_i_oilpump" / "mtpa.csv")
    out = AR.branch_analysis(b, dry_set, d, rows, parts)
    assert [o["point"] for o in out] == ["q_1"] and out[0]["position"] == 2
    g = out[0]["groups"]
    assert "stator teeth (body)" in g and "bridges" in g
    assert all(v["excess_pct"] == pytest.approx(10.0) for v in g.values() if v["femm_mWb"] > 0)
    (ans / "mtpa_q_1_pos2.ans").unlink()


def test_batch_command_line_plan(capsys):
    assert B.main(["plan", "--set", "ref_i_oilpump", "--stages", "noload,mtpa", "--runs", "/nonexistent"]) == 0
    out = capsys.readouterr().out
    assert "ref_i_oilpump" in out and "noload" in out
    with pytest.raises(SystemExit):
        B.main(["plan", "--stages", "bogus"])
    _ = json, math


def test_reluctance_torque_flag():
    """Paul (WP25): a small bar-magnet motor with a large shaft, q axis saturated, the MTPA line wandered near
    id = 0."""
    from types import SimpleNamespace as NS
    from fluxpathsim.results import design_checks
    d = BS.load("ref_i_oilpump")

    def checks(Lq_minus_Ld):
        psi, I = 0.01, 80.0
        m = NS(Imax=I, fm=NS(peak_B={}), loss_model=None,
               torque=lambda i_d, i_q: 1.5 * 8 * (psi * i_q + Lq_minus_Ld * (-i_d) * i_q))
        rated = NS(i_d=-I * math.sin(math.radians(5)), i_q=I * math.cos(math.radians(5)), notes=())
        return [f for f in design_checks(d, m, rated, NS(bridge_B={}), {}, NS(E_LL_peak_V=1.0, rpm=1000.0),
                                         NS(characteristic_current_A=1e3)) if f.code == "reluctance_torque"]
    assert len(checks(1e-6)) == 1 and checks(1e-6)[0].level == "warning"
    assert checks(2e-4) == []


@pytest.mark.slow
def test_envelope_stage_and_point_corrected_estimates(dry_set, tmp_path):
    """Envelope spot checks: 8 speeds above base, 3 positions; on the stand-in every estimate equals the MEC."""
    from fluxpathsim import performance
    d = BS.load("ref_i_oilpump")
    m = performance.machine_model(d)
    from benchmarks.femm import points as P
    speeds = P.envelope_speeds(m, d)
    assert len(speeds) == 8 and speeds[0] > m.base_speed() and speeds[-1] == pytest.approx(d.operating.speed_max_rpm)
    _, rows = R.read_csv(dry_set / "ref_i_oilpump" / "envelope.csv")
    assert len(rows) == 24 and {r["stage"] for r in rows} == {"envelope"}
    from fluxpathsim.mec import machine
    parts = machine.machine_parts(d, saturable=True)
    _, mrows = R.read_csv(dry_set / "ref_i_oilpump" / "mtpa.csv")
    pts = R.compare_points(d, mrows, parts)["points"]
    ev = AR.envelope_analysis(d, rows, parts, pts, machine=m)
    assert len(ev["table"]) == 8
    for t in ev["table"]:
        assert abs(t["torque_err"]) < 1e-6 and abs(t["V_err"]) < 1e-6 and abs(t["T_env_err"]) < 1e-6
    assert {c.kind for c in ev["checks"]} == {"envelope", "max_power", "base_speed", "efficiency"}
    assert all(c.ok for c in ev["checks"])
    # a 5 % stronger lambda_d in "FEMM" raises the corrected envelope torque
    mc = AR.corrected_machine(m, 0.05 * m.fm.psi_m, 1.0)
    rpm = float(speeds[3])
    assert mc.max_torque(rpm).T_em > m.max_torque(rpm).T_em


def test_validation_pair_is_the_batch_default():
    assert [b.key for b in BS.select("validation")] == ["ref_v_prius2004", "ref_i_oilpump"]
    assert "map" not in B.DEFAULT_STAGES and "envelope" in B.DEFAULT_STAGES


@pytest.mark.slow
def test_mec_checks_on_ref_i(tmp_path):
    from benchmarks import mec_checks
    r = mec_checks.check_design(BS.load("ref_i_oilpump"))
    assert all(ok for _, ok, _ in r["tests"]), r["tests"]
    md = mec_checks.write([BS.get("ref_i_oilpump")], tmp_path / "m.md", log=lambda *_: None)
    assert "7 / 7" in md.read_text()
