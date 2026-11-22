"""WP23: results plots, report export, and the window's run through the worker thread."""

import importlib
import json
import math
import sys
import time

import matplotlib
import numpy as np
import pytest
from matplotlib.figure import Figure

from fluxpathsim_gui import result_plots as RP
from fluxpathsim_gui.run import RunState
from fluxpathsim_gui.viewmodel import MainViewModel

pytestmark = pytest.mark.gui

try:
    import PySide6  # noqa: F401
    HAVE_QT = True
except ImportError:
    HAVE_QT = False


@pytest.fixture(scope="module")
def ref_i_vm():
    vm = MainViewModel()
    vm.new_from_template("industrial")
    vm.set_run_setting("grid_points", 11)
    vm.set_run_setting("n_theta", 3)
    vm.set_run_setting("efficiency_map", True)
    out = vm.run_blocking()
    assert out.status == "done", out.error
    return vm


def _fig():
    return Figure(figsize=(7, 6), layout="constrained")


@pytest.mark.slow
def test_plots_draw_on_real_results(ref_i_vm):
    res = ref_i_vm.results
    ax = RP.plot_torque_speed(_fig(), res)
    assert len(ax) == 2 and ax[0].get_ylabel() == "Torque (N m)" and ax[1].get_ylabel() == "Shaft power (kW)"
    assert "MTPA" in [t.get_text() for t in ax[0].texts]
    ax = RP.plot_flux_maps(_fig(), res)
    assert len(ax) == 4
    ax = RP.plot_losses(_fig(), res)
    assert len(ax) == 2                                       # loss map + efficiency map
    for fn in (RP.plot_torque_speed, RP.plot_flux_maps, RP.plot_losses):
        f = _fig()
        fn(f, res, stale=True)
        f.canvas.draw()                                       # renders without error
        fn(f, None)                                           # no results: a message, no axes with data
        assert f.axes and not f.axes[0].lines


@pytest.mark.slow
def test_mtpa_trajectory_is_monotonic(ref_i_vm):
    tr = RP.mtpa_trajectory(ref_i_vm.results.flux_map)
    assert np.all(np.diff(tr[:, 3]) > 0) and np.all(tr[:, 1] <= 1e-9) and np.all(tr[:, 2] > 0)
    rated = ref_i_vm.results.rated
    T_at_imax = np.interp(rated.I, tr[:, 0], tr[:, 3])
    assert T_at_imax == pytest.approx(rated.T_em, rel=0.02)


@pytest.mark.slow
def test_loss_map(ref_i_vm):
    """Paul, CP9: lines of constant loss inside the torque-speed envelope, per component."""
    res = ref_i_vm.results
    for comp in RP.LOSS_COMPONENTS:
        f = _fig()
        ax = RP.plot_losses(f, res, component=comp)
        f.canvas.draw()
        assert ax[0].get_title(loc="left").startswith(RP.LOSS_COMPONENTS[comp][0])
    with pytest.raises(ValueError):
        RP.plot_losses(_fig(), res, component="windage")
    Z = RP._loss_grid(res.efficiency_map, "iron")
    em = res.efficiency_map
    expect = em.losses["stator_teeth"] + em.losses["stator_yoke"] + em.losses["rotor_iron"]
    ok = np.isfinite(em.efficiency)
    assert np.allclose(Z[ok], expect[ok]) and np.all(np.isnan(Z[~ok]))


def test_loss_map_needs_efficiency_map():
    vm = MainViewModel()
    vm.new_from_template("industrial")
    vm.set_run_setting("grid_points", 11)
    vm.set_run_setting("n_theta", 3)
    vm.set_run_setting("efficiency_map", False)
    assert vm.run_blocking().status == "done"
    f = _fig()
    assert RP.plot_losses(f, vm.results) == []
    assert "Compute efficiency map" in f.axes[0].texts[0].get_text()


def test_nice_levels():
    assert RP.nice_levels(330, 16500) == [200.0, 500.0, 1000.0, 2000.0, 5000.0, 10000.0] or \
        RP.nice_levels(330, 16500)[0] >= 165
    lv = RP.nice_levels(0.5, 280)
    assert lv[0] >= 2.8 and lv[-1] < 280 and len(lv) >= 6
    assert all(b > a for a, b in zip(lv, lv[1:]))
    assert RP.nice_levels(float("nan"), 10) == [] and RP.nice_levels(0, 0) == []


def test_fixed_mode_plots():
    vm = MainViewModel()
    vm.new_from_template("industrial")
    vm.set_run_setting("grid_points", 11)
    vm.set_run_setting("n_theta", 3)
    vm.set_value("operating.control", "fixed")
    vm.set_text("operating.fixed_I_A", "20")                  # A rms
    vm.set_text("operating.fixed_gamma_deg", "30")
    vm.set_text("operating.speeds_rpm", "500, 1000, 2000")
    assert vm.run_blocking().status == "done"
    ax = RP.plot_torque_speed(_fig(), vm.results)
    assert "20 A rms" in ax[0].get_title(loc="left")
    RP.plot_losses(_fig(), vm.results)


@pytest.mark.slow
def test_export_report(ref_i_vm, tmp_path):
    msgs = []
    ref_i_vm.on("message", lambda **kw: msgs.append(kw))
    pdf = ref_i_vm.export_report(tmp_path / "r.pdf")
    assert pdf[0].exists() and pdf[0].stat().st_size > 10000
    js = ref_i_vm.export_report(tmp_path / "r.json")
    assert json.loads(js[0].read_text())["summary"]["design"].startswith("Ref-I")
    csvs = ref_i_vm.export_report(tmp_path / "r.csv")
    assert len(csvs) >= 2 and all(p.exists() for p in csvs)
    other = ref_i_vm.export_report(tmp_path / "noext")
    assert other[0].name == "noext.pdf"
    assert msgs[-1]["level"] == "info" and "Exported" in msgs[-1]["text"]
    vm = MainViewModel()
    log = []
    vm.on("message", lambda **kw: log.append(kw))
    assert vm.export_report(tmp_path / "x.pdf") == [] and log[-1]["level"] == "warning"


@pytest.mark.slow
def test_summary_rows_show_rms(ref_i_vm):
    rows = {}
    for r in ref_i_vm.summary_rows():                         # first occurrence: the rated point section
        rows.setdefault(r[0], r)
    rms, pk = (float(x) for x in rows["Current rms / peak"][1].split(" / "))
    assert pk == pytest.approx(45.0) and rms == pytest.approx(31.82, rel=1e-3)
    assert "Peak efficiency" in rows


# ---------------------------------------------------------------------------
# The window runs a job through the worker
# ---------------------------------------------------------------------------

GUI_MODULES = ("fluxpathsim_gui.app", "fluxpathsim_gui.qt_inputs", "fluxpathsim_gui.qt_geometry", "fluxpathsim_gui.qt_results")


@pytest.fixture
def app_module(monkeypatch, tmp_path):
    monkeypatch.setenv("FLUXPATHSIM_CONFIG_DIR", str(tmp_path / "cfg"))
    for m in GUI_MODULES:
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
    for m in GUI_MODULES:
        sys.modules.pop(m, None)


def _finish_run(w, app, timeout=120):
    """Wait for the worker (real Qt) or execute its job in place (fake Qt)."""
    if app is not None:
        t0 = time.time()
        while w.vm.run.busy and time.time() - t0 < timeout:
            app.processEvents()
            time.sleep(0.02)
        for _ in range(20):
            app.processEvents()
    else:
        worker = w._workers[-1]
        out = worker.job.execute(lambda d, t: w._on_worker_progress(worker.job.job_id, d, t))
        w._on_worker_done(worker.job.job_id, out)


@pytest.mark.slow
def test_window_run_cancel_and_results(app_module, tmp_path):
    mod, app = app_module
    from fluxpathsim_gui import prefs as P
    w = mod.MainWindow(prefs=P.Preferences(), prefs_path=tmp_path / "prefs.json")
    vm = w.vm
    vm.new_from_template("industrial")
    vm.set_run_setting("grid_points", 11)
    vm.set_run_setting("n_theta", 3)

    # cancel a run
    from fluxpathsim.fluxmap import default_cache
    default_cache().clear()
    w.run()
    assert vm.run.busy and w._workers
    w.cancel_run()
    _finish_run(w, app)
    assert vm.run.state is RunState.CANCELLED and vm.results is None

    # a full run
    w.run()
    _finish_run(w, app)
    assert vm.run.state is RunState.DONE and vm.results is not None
    w.on_results()
    if app is not None:                                       # Paul, CP9: a finished run opens the Results page
        assert w.pages.currentIndex() == 1 and w.pages.tabText(1) == "Results"
    for page in w.results.pages.values():
        page.draw()
    assert not w.results.pages["Torque-speed"].needs_draw
    assert w.results.pages["Torque-speed"].figure.axes
    # an edit marks the results out of date; a re-run uses the cached maps
    vm.set_text("operating.Vdc_V", "60")
    assert vm.stale
    w.results.refresh_banner()
    w.run()
    _finish_run(w, app)
    assert not vm.stale
    assert vm.export_report(tmp_path / "w.pdf")[0].exists()
    w.close()


def test_worker_reports_progress_and_outcome():
    """RunWorker.run() on the calling thread with plain callables standing in for the signals."""
    if HAVE_QT:
        pytest.skip("covered by the real-thread window test")
    pytest.importorskip("tests._fake_qt")
    from fluxpathsim_gui.run import JobOutcome, RunController, RunSettings
    from fluxpathsim_gui.document import DesignDocument

    class Engine:
        def __call__(self, design, options, progress=None):
            for k in range(1, 4):
                progress(k, 3)
            return "R"

    rc = RunController(Engine())
    job = rc.start(DesignDocument.from_template("industrial"), RunSettings())
    seen = []
    out = job.execute(lambda d, t: seen.append((d, t)))
    assert isinstance(out, JobOutcome) and out.results == "R" and seen == [(1, 3), (2, 3), (3, 3)]
    assert math.isfinite(out.elapsed_s)


@pytest.mark.slow
def test_texts_give_currents_as_rms(ref_i_vm, tmp_path):
    """Paul, CP9: currents shown as rms in the summary, design checks and PDF (dq plots stay peak)."""
    res = ref_i_vm.results
    f = [x for x in res.flags if x.code == "characteristic_current"][0]
    assert "A rms" in f.message and f.limit == pytest.approx(45.0)        # stored values stay peak
    rows = {}
    for r in ref_i_vm.summary_rows():                         # first occurrence: the rated point section
        rows.setdefault(r[0], r)
    assert rows["Characteristic current psi_m / Ld"][2] == "A rms"
    assert rows["id / iq"][2] == "A peak"
    from fluxpathsim import report
    report.to_pdf(res, tmp_path / "x.pdf")


@pytest.mark.slow
def test_summary_powers_labelled(ref_i_vm):
    """D113 (Paul): the rated point's power is labelled as at base speed, and the envelope maximum carries its speed,
    so the two are not mistaken for one another (bar 200 mm motor: 90.85 kW at base vs 98.0 kW at 5565 rpm)."""
    rows = {r[0]: r[1] for r in ref_i_vm.summary_rows() if r[0] in ("Shaft power at base speed", "Maximum power")}
    res = ref_i_vm.run.results
    assert set(rows) == {"Shaft power at base speed", "Maximum power"}
    assert rows["Maximum power"].endswith(" rpm") and " at " in rows["Maximum power"]
    assert res.envelope.max_power_W >= res.rated.P_shaft * (1 - 1e-9)
