"""WP24: MEC network view, B colouring of branches, Compare designs, 1-D sweep, plot export (spec §6.1-6.2)."""

import importlib
import math
import sys
import time

import matplotlib
import numpy as np
import pytest
from matplotlib.figure import Figure

from fluxpathsim import api
from fluxpathsim.fluxmap import averaging_positions
from fluxpathsim.mec import builder, machine
from fluxpathsim.mec.plot import default_draw_angle, draw_window, network_nodes, network_segments
from fluxpathsim_gui import compare as C
from fluxpathsim_gui import plot_export as X
from fluxpathsim_gui import prefs as P
from fluxpathsim_gui import sweep as S
from fluxpathsim_gui.document import DesignDocument
from fluxpathsim_gui.network_view import NetworkView, solve_snapshot
from fluxpathsim_gui.quantities import QUANTITIES
from fluxpathsim_gui.run import RunSettings

pytestmark = pytest.mark.gui

try:
    import PySide6  # noqa: F401
    HAVE_QT = True
except ImportError:
    HAVE_QT = False

FAST = RunSettings(grid_points=11, n_theta=3, efficiency_map=False)     # the map is on by default (D135); off here
REF_I = "benchmarks/ref_i_oilpump.ipm.json"
REF_V = "benchmarks/ref_v_prius2004.ipm.json"


@pytest.fixture(scope="module")
def ref_i():
    return api.load(REF_I)


@pytest.fixture(scope="module")
def ref_i_res(ref_i):
    return api.run(ref_i, FAST.options())


def _fig():
    return Figure(figsize=(7, 6), layout="constrained")


# ---------------------------------------------------------------------------
# Network geometry and view
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("path", [REF_I, REF_V])
def test_network_segments_stay_in_the_window(path):
    d = api.load(path)
    sp, rp = machine.machine_parts(d)
    for th in (default_draw_angle(sp), sp.phi_A, sp.phi_A + 0.37 * sp.tau):
        net = builder.assemble(sp, rp, th, np.zeros(3))
        segs = network_segments(sp, rp, th, net)
        assert {k for k, *_ in segs} == set(range(len(net.branches)))   # every branch is drawn (some in two
        assert len(segs) <= 2 * len(net.branches)                         # pieces at the sector edge, WP41)
        lo, hi = draw_window(sp, th)
        ang = [math.atan2(x, y) for x, y in network_nodes(sp, rp, th)]
        assert all((a - lo + 1e-9) % (2 * math.pi) <= hi - lo + 2e-9 for a in ang)
        # far ends are drawn at the nearest periodic image: no line longer than the sector chord at the bore
        R = sp.r_gap_m * 1e3
        chord = 2 * R * math.sin(sp.sector_angle / 2) + 1e-6
        Ro = max(math.hypot(*p) for p in network_nodes(sp, rp, th))
        assert max(math.dist(a, b) for _, a, b, _ in segs) <= max(chord, Ro)
    assert draw_window(sp, default_draw_angle(sp))[0] == pytest.approx(-sp.tau / 2)


def test_snapshot_matches_the_run_network(ref_i, ref_i_res):
    s = solve_snapshot(ref_i, "no_load")
    sp, rp = machine.machine_parts(ref_i)
    th = float(averaging_positions(sp, 5)[2])
    fl = builder.flux_linkage(sp, rp, th, 0.0, 0.0)
    assert s.theta_r == pytest.approx(th) and s.position_index == 2 and s.n_positions == 5
    assert s.lambda_d == pytest.approx(fl.lambda_d, rel=1e-9)
    assert len(s.branches) == len(fl.solution.network.branches)
    assert s.kcl_residual < 1e-9 and s.kvl_residual < 1e-6 and s.n_saturable > 0
    bridges = [b for b in s.branches if b.key.startswith("rotor.bridge")]
    assert bridges and all(abs(b.B_T) > 1.8 for b in bridges)       # saturated at no load (D51)
    # with results: their flux-map positions and the rated point
    r = solve_snapshot(ref_i, "rated", 0, ref_i_res)
    assert r.n_positions == len(ref_i_res.flux_map.positions) and r.theta_r == ref_i_res.flux_map.positions[0]
    assert (r.i_d, r.i_q) == (ref_i_res.rated.i_d, ref_i_res.rated.i_q)
    dm = solve_snapshot(ref_i, "demag")
    assert dm.i_d == -ref_i.operating.Imax_A and dm.i_q == 0
    with pytest.raises(ValueError, match="Run"):
        solve_snapshot(ref_i, "rated")
    with pytest.raises(ValueError):
        solve_snapshot(ref_i, "no_load", position=9)
    csv = s.csv_text().splitlines()
    assert csv[1].startswith("branch,key,type") and len(csv) == 2 + len(s.branches)
    assert "nodes" in s.info_text() and "rotor position 3 of 5" in s.title()


def test_network_view_draw_hover_and_fallbacks(ref_i, ref_i_res):
    v = NetworkView()
    assert v.update(None) is None and "valid design" in v.error
    v.point = "rated"
    s = v.update(ref_i, ref_i_res, stale=True)                      # out-of-date results are not used
    assert v.point == "no_load" and s.point == "no_load"
    assert v.points_available(None) == ["no_load", "demag"]
    v.point = "rated"
    s2 = v.update(ref_i, ref_i_res)
    assert s2.point == "rated" and v.update(ref_i, ref_i_res) is s2          # unchanged choices: no re-solve
    for colour in ("kind", "B"):
        v.colour = colour
        f = _fig()
        ax = v.draw(f)
        f.canvas.draw()
        assert ax.collections and "Rated point" in ax.get_title()
    assert len(f.axes) == 2                                           # B colouring adds the colour bar
    b = max(s2.branches, key=lambda b: abs(b.flux_Wb))
    mid = ((b.a[0] + b.b[0]) / 2, (b.a[1] + b.b[1]) / 2)
    assert "MMF drop" in v.hover(*mid, tol_mm=0.5) and v.hover(1e4, 1e4) == "" and v.hover(None, None) == ""
    assert v.positions_text()[(s2.n_positions - 1) // 2].endswith("(d-axis aligned)")
    bad = NetworkView()
    bad.snapshot, bad.error = None, "nope"
    f = _fig()
    bad.draw(f)
    assert not f.axes[0].lines


def test_network_view_speed(ref_i):
    v = NetworkView()
    t0 = time.perf_counter()
    v.update(ref_i)
    v.draw(_fig())
    assert time.perf_counter() - t0 < 2.0


# ---------------------------------------------------------------------------
# Quantities, compare, sweep, export
# ---------------------------------------------------------------------------

def test_quantities(ref_i_res):
    vals = {k: q.value(ref_i_res) for k, q in QUANTITIES.items()}
    assert math.isnan(vals["peak_eff"])                              # no efficiency map in this run
    assert all(math.isfinite(v) for k, v in vals.items() if k != "peak_eff")
    assert vals["rated_I"] == pytest.approx(ref_i_res.rated.I / math.sqrt(2))
    assert vals["rated_T"] == pytest.approx(ref_i_res.rated.T_shaft)
    assert vals["B_tooth"] > 1.0 and vals["B_magnet_min"] < 1.5
    assert math.isnan(QUANTITIES["rated_T"].value(None))


@pytest.mark.slow
def test_compare_set(ref_i, ref_i_res, tmp_path):
    cs = C.CompareSet()
    cs.add_design(ref_i, results=ref_i_res)
    longer = ref_i.model_copy(deep=True)
    longer.stator.L_mm = 48.0
    f = tmp_path / "longer.ipm.json"
    api.save(longer, f)
    cs.add_file(f)
    bad = ref_i.model_copy(deep=True)
    bad.rotor.lm_mm = 40.0
    cs.add_design(bad, "x", label="broken")
    assert [e.label for e in cs.entries][1].endswith("(2)")         # same name: made unique
    with pytest.raises(C.CompareError):
        cs.add_file(tmp_path / "missing.ipm.json")
    cs.add_design(ref_i)
    assert cs.full
    with pytest.raises(C.CompareError, match="At most 4"):
        cs.add_design(ref_i)
    cs.remove(3)
    assert cs.needs_run() == [1, 2]                                  # the first came with its results
    job = cs.job(RunSettings(grid_points=11, n_theta=3, efficiency_map=True))
    assert job.settings.efficiency_map is False and set(job.designs) == {1, 2}
    cs.apply(job.execute())
    assert cs.entries[1].results is not None and "input errors" in cs.entries[2].error
    rows = {r[0]: r for r in cs.table_rows()}
    t0, t1, t2 = (float(x) if x != "-" else None for x in rows["Rated shaft torque"][2])
    assert t1 > t0 and t2 is None and "Peak efficiency" not in rows
    diff = {r[0]: r for r in cs.difference_rows()}
    assert diff["Stack length"][2] == ["40", "48", "40"] and diff["Magnet thickness"][2][2] == "40"
    assert "Air-gap length" not in diff
    inch = {r[0]: r for r in cs.difference_rows("in")}
    assert inch["Stack length"][1] == "in" and inch["Stack length"][2][1] == "1.8898"
    text = cs.csv_text()
    assert "input that differs" in text and "speed_rpm" in text
    f = _fig()
    axs = C.plot_compare(f, cs)
    f.canvas.draw()
    assert len(axs) == 2 and len(axs[0].lines) >= 2
    assert "Not run: broken" in [t.get_text() for t in axs[1].texts]
    cs.clear()
    assert C.plot_compare(_fig(), cs) == [] and cs.job(FAST) is None


def test_compare_job_cancel_and_failure_isolation(ref_i):
    calls = []

    def fake_run(design, options, progress=None):
        calls.append(design.name)
        if design.name == "boom":
            raise RuntimeError("solver exploded")
        return "R"

    cs = C.CompareSet()
    cs.add_design(ref_i, label="a")
    b = ref_i.model_copy(deep=True)
    b.name = "boom"
    cs.add_design(b)
    cs.add_design(ref_i, label="c")
    out = cs.job(FAST, fake_run).execute()
    assert out.results == {0: "R", 2: "R"} and "solver exploded" in out.errors[1] and not out.cancelled
    job = cs.job(FAST, fake_run)
    job.cancel()
    assert job.execute().cancelled


def test_sweep_parameters_and_values():
    doc = DesignDocument.from_template("industrial")
    ps = {p.path: p for p in S.sweep_parameters(doc, "in")}
    assert "stator.L_mm" in ps and "winding.Nph" in ps and "operating.Imax_A" in ps
    assert "rotor.topology" not in ps and "winding.layers" not in ps and "operating.speeds_rpm" not in ps
    L = ps["stator.L_mm"]
    assert L.unit == "in" and L.current == pytest.approx(40 / 25.4)
    assert S.sweep_values(L, 1.0, 2.0, 3, "in") == pytest.approx([25.4, 38.1, 50.8])
    I = ps["operating.Imax_A"]
    assert I.unit == "A rms" and S.sweep_values(I, 10, 20, 2) == pytest.approx([10 * 2 ** 0.5, 20 * 2 ** 0.5])
    assert ps["stator.wt_mm"].current is not None                    # derived value of an auto field
    N = ps["winding.Nph"]
    assert S.sweep_values(N, 40, 41, 5) == [40, 41]
    for bad in ((1, 1, 3), (1, 2, 1), (1, 2, S.MAX_STEPS + 1), (float("nan"), 2, 3)):
        with pytest.raises(ValueError):
            S.sweep_values(L, *bad)
    with pytest.raises(ValueError, match="whole numbers"):
        S.sweep_values(N, 40.1, 40.3, 3)


@pytest.mark.slow
def test_sweep_job_plot_and_csv(ref_i, ref_i_res):
    doc = DesignDocument.from_template("industrial")
    p = {x.path: x for x in S.sweep_parameters(doc)}["operating.Vdc_V"]
    vals = S.sweep_values(p, 36, 60, 3) + [-5.0]                     # the last value is invalid
    seen = []
    out = S.SweepJob(ref_i, p, vals, FAST).execute(lambda d, t: seen.append((d, t)))
    assert out.status == "done" and seen[-1] == (4, 4)
    r = out.result
    assert r.results[3] is None and r.errors[3] and not any(r.errors[:3])
    P_max = [QUANTITIES["max_P"].value(x) for x in r.results[:3]]
    assert P_max[0] < P_max[1] < P_max[2]                             # more bus voltage, more power
    f = _fig()
    axs = S.plot_sweep(f, r, p, ["rated_T", "max_P"], design_name="Ref-I")
    f.canvas.draw()
    assert len(axs) == 2 and "Not run (1)" in axs[-1].texts[-1].get_text()
    assert S.plot_sweep(_fig(), None, p, ["rated_T"]) == [] and S.plot_sweep(_fig(), r, p, []) == []
    lines = S.csv_text(r, p, ["max_P"]).splitlines()
    assert lines[0] == "DC-bus voltage (V),Maximum power (kW),error" and len(lines) == 5
    job = S.SweepJob(ref_i, p, vals, FAST)
    job.cancel()
    o = job.execute()
    assert o.status == "cancelled" and o.result.values == []


def test_plot_export(ref_i_res, tmp_path):
    from fluxpathsim_gui import result_plots as RP
    f = _fig()
    RP.plot_torque_speed(f, ref_i_res)
    for suffix in (".png", ".svg", ".pdf"):
        p = X.save_figure(f, tmp_path / f"ts{suffix}")
        assert p.exists() and p.stat().st_size > 1000
    assert X.save_figure(f, tmp_path / "plain").suffix == ".png"
    with pytest.raises(ValueError, match="png"):
        X.save_figure(f, tmp_path / "x.jpg")
    ts = X.data_torque_speed(ref_i_res).splitlines()
    assert ts[1].startswith("speed_rpm,shaft_torque_Nm") and len(ts) == 2 + len(ref_i_res.points)
    fm = X.data_flux_maps(ref_i_res).splitlines()
    assert fm[1] == "id_A_peak,iq_A_peak,lambda_d_mWb,lambda_q_mWb,torque_Nm" and len(fm) == 2 + 11 * 11
    assert X.data_losses(ref_i_res) == ""                             # no efficiency map in this run
    assert all(fn(None) == "" for fn in X.DATA_FUNCTIONS.values())


def test_envelope_points_in_the_network_view(ref_i, ref_i_res):
    """Paul, after WP24: flux bottlenecks under chosen conditions, e.g. flux weakening at speed."""
    from fluxpathsim_gui.network_view import default_envelope_index, envelope_points
    pts = envelope_points(ref_i_res)
    assert pts and all("rpm" in t for _, t in pts) and envelope_points(None) == []
    k_max = default_envelope_index(ref_i_res)
    assert ref_i_res.points[k_max].P_shaft == max(p.P_shaft for p in ref_i_res.points if p is not None)
    s = solve_snapshot(ref_i, "envelope", results=ref_i_res)              # default: the maximum-power point
    p = ref_i_res.points[k_max]
    assert (s.i_d, s.i_q) == (p.i_d, p.i_q) and "Envelope point" in s.title()
    k_last = pts[-1][0]
    s2 = solve_snapshot(ref_i, "envelope", results=ref_i_res, envelope_index=k_last)
    assert s2.i_d == ref_i_res.points[k_last].i_d and ref_i_res.points[k_last].region in s2.title()
    with pytest.raises(ValueError, match="Run"):
        solve_snapshot(ref_i, "envelope")
    v = NetworkView()
    assert v.colour == "B"                                                # bottlenecks first
    v.point, v.envelope_index = "envelope", k_last
    assert v.update(ref_i, ref_i_res).i_q == ref_i_res.points[k_last].i_q
    assert v.update(ref_i, ref_i_res, stale=True).point == "no_load"      # out of date: falls back
    assert "envelope" in v.points_available(ref_i_res) and "envelope" not in v.points_available(None)


def test_sweep_groups_put_rotor_inputs_in_reach():
    """Paul, after WP24: the rotor inputs were lost in one long list; magnet placement is what gets tuned."""
    doc = DesignDocument.from_template("traction")
    ps = S.sweep_parameters(doc)
    groups = S.sweep_groups(ps)
    assert list(groups) == ["Rotor", "Stator", "Winding", "Materials", "Operating"]      # tab order (D92)
    rotor = [p.path for p in groups["Rotor"]]
    for k in ("rotor.alpha_deg", "rotor.dm_mm", "rotor.magnet_fill", "rotor.lm_mm", "rotor.wm_mm", "rotor.tb_mm"):
        assert k in rotor
    assert S.DEFAULT_PARAMETERS[0] in rotor and all(p.group for p in ps)


# ---------------------------------------------------------------------------
# Window (fake Qt here; real offscreen Qt where PySide6 is installed)
# ---------------------------------------------------------------------------

QT_ONLY = ["fluxpathsim_gui.app", "fluxpathsim_gui.qt_inputs", "fluxpathsim_gui.qt_geometry", "fluxpathsim_gui.qt_results",
           "fluxpathsim_gui.qt_tools"]


@pytest.fixture
def app_module(monkeypatch, tmp_path):
    monkeypatch.setenv("FLUXPATHSIM_CONFIG_DIR", str(tmp_path / "cfg"))
    for m in QT_ONLY:
        monkeypatch.delitem(sys.modules, m, raising=False)
    if HAVE_QT:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
        matplotlib.use("QtAgg", force=True)
        from PySide6 import QtWidgets
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        mod = importlib.import_module("fluxpathsim_gui.app")
        B = QtWidgets.QMessageBox.StandardButton
        monkeypatch.setattr(QtWidgets.QMessageBox, "question", staticmethod(lambda *a, **k: B.Discard))
        monkeypatch.setattr(QtWidgets.QMessageBox, "warning", staticmethod(lambda *a, **k: B.Ok))
        yield mod, app
        app.processEvents()
        matplotlib.use("Agg", force=True)
    else:
        from tests import _fake_qt
        _fake_qt.install(monkeypatch)
        yield importlib.import_module("fluxpathsim_gui.app"), None
    for m in QT_ONLY:
        sys.modules.pop(m, None)


def _finish(dlg, app, timeout=120):
    """Wait for a dialog's worker (real Qt) or execute its job in place (fake Qt)."""
    if app is not None:
        t0 = time.time()
        while dlg.worker is not None and time.time() - t0 < timeout:
            app.processEvents()
            time.sleep(0.02)
    else:
        job = dlg.worker.job
        dlg._on_done(job.execute(lambda d, t: dlg._on_progress(d, t)))


@pytest.mark.slow
def test_window_tools(app_module, tmp_path):
    mod, app = app_module
    w = mod.MainWindow(prefs=P.Preferences(), prefs_path=tmp_path / "prefs.json")
    vm = w.vm
    vm.new_from_template("industrial")
    vm.set_run_setting("grid_points", 11)
    vm.set_run_setting("n_theta", 3)

    # MEC network view: a permanent Results tab (Paul), works before any run (no load); View > MEC network (Ctrl+3)
    net = w.results.network
    assert w.results.pages["MEC network"] is net
    w.show_network()
    assert net.view.snapshot is not None and net.view.snapshot.point == "no_load"
    assert net.buttons.copy_data().startswith("# ")
    vm.set_text("stator.L_mm", "45")
    assert net.needs_draw

    # a run, then the envelope points in the network view and plot export buttons on the results tabs
    vm.run_blocking()
    w.results.results_changed()
    net.view.point = "envelope"
    net.draw()
    assert net.view.snapshot.point == "envelope" and "Envelope point" in net.view.snapshot.title()
    ts = w.results.pages["Torque-speed"]
    ts.draw()
    assert ts.buttons.copy_data().splitlines()[1].startswith("speed_rpm")
    assert ts.buttons.save_plot(tmp_path / "ts.svg").exists()

    # compare: the current design (with its results) plus a saved file
    other = vm.doc.design.model_copy(deep=True)
    other.operating.Vdc_V = 60.0
    api.save(other, tmp_path / "other.ipm.json")
    w.open_compare()
    cd = w.compare_dialog
    assert len(cd.cset.entries) == 1 and cd.cset.entries[0].results is vm.results
    cd.add_files([str(tmp_path / "other.ipm.json")])
    cd.run()
    _finish(cd, app)
    assert all(e.results is not None for e in cd.cset.entries)
    assert cd.buttons.copy_data().startswith("quantity,unit")

    # sweep: run a job built the way the dialog builds it
    w.open_sweep()
    sd = w.sweep_dialog
    assert "operating.Vdc_V" in sd.params and "Rotor" in sd.groups and "rotor.dm_mm" in sd.params
    p = sd.params["operating.Vdc_V"]
    sd.param = p
    sd.job = S.SweepJob(vm.doc.design, p, S.sweep_values(p, 40, 56, 2), vm.run_settings)
    sd.worker = importlib.import_module("fluxpathsim_gui.qt_tools").TaskWorker(sd.job, sd)
    if app is not None:
        sd.worker.progressed.connect(sd._on_progress)
        sd.worker.done.connect(sd._on_done)
        sd.worker.start()
    _finish(sd, app)
    assert sd.result is not None and len(sd.result.values) == 2
    assert sd.csv().startswith("DC-bus voltage (V),")
    w.close()


def test_typical_operating_point(ref_i, ref_i_res, tmp_path):
    """Paul, after WP24 (D78): the most common traction operating point, about 1/3 Imax and 1/3 maximum speed."""
    from fluxpathsim import performance, report
    from fluxpathsim.results import TYPICAL_FRACTIONS, typical_point
    t = ref_i_res.typical
    assert t is not None and ref_i_res.info["typical_fractions"] == TYPICAL_FRACTIONS
    assert t.rpm == pytest.approx(ref_i.operating.speed_max_rpm / 3)
    m = performance.machine_model(ref_i, map_settings=FAST.map_settings())
    T13 = m.mtpa(m.Imax / 3)[3]
    assert t.T_em == pytest.approx(T13, rel=1e-6)                         # MTPA torque at Imax / 3 ...
    assert t.I >= m.Imax / 3 * (1 - 1e-6) and t.voltage_ok and t.current_ok   # ... at minimum current
    if t.region == "MTPA":
        assert t.I == pytest.approx(m.Imax / 3, rel=1e-4)
    assert typical_point(m, 0.0) is None
    s = ref_i_res.summary()
    assert s["typical_rpm"] == t.rpm and s["typical_efficiency"] == t.efficiency and "typical_loss_total_W" in s
    for k in ("typ_T", "typ_eff", "typ_loss", "typ_I", "typ_pf"):
        assert math.isfinite(QUANTITIES[k].value(ref_i_res))
    assert "typ_eff" in C.TABLE_KEYS and QUANTITIES["typ_eff"].value(ref_i_res) == pytest.approx(100 * t.efficiency)
    s2 = solve_snapshot(ref_i, "typical", results=ref_i_res)
    assert (s2.i_d, s2.i_q) == (t.i_d, t.i_q) and "Typical point" in s2.title()
    assert report.to_pdf(ref_i_res, tmp_path / "r.pdf").exists()
    # GUI summary has its own section
    from fluxpathsim_gui.viewmodel import MainViewModel
    vm = MainViewModel()
    vm.run.results = ref_i_res
    labels = [r[0] for r in vm.summary_rows()]
    assert any(lbl.startswith("Typical point") for lbl in labels)
    # fixed mode: no typical point
    fixed = ref_i.model_copy(deep=True)
    fixed.operating.control, fixed.operating.fixed_I_A, fixed.operating.fixed_gamma_deg = "fixed", 20.0, 30.0
    rf = api.run(fixed, FAST.options())
    assert rf.typical is None and "typical_rpm" not in rf.summary()
    assert "typical" not in NetworkView().points_available(rf)
