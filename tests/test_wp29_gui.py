"""WP29: File > Export FEMM model... — the Qt-free form and the dialog (fake Qt here, real Qt with PySide6)."""
import importlib
import math
import sys
from types import SimpleNamespace

import matplotlib
import pytest

from fluxpathsim import api
from fluxpathsim.femm import fem_writer as W
from fluxpathsim_gui import femm_export as FX
from fluxpathsim_gui import prefs as P
from fluxpathsim_gui.run import RunSettings

pytestmark = pytest.mark.gui

try:
    import PySide6  # noqa: F401
    HAVE_QT = True
except ImportError:
    HAVE_QT = False

REF_I = "benchmarks/ref_i_oilpump.ipm.json"
QT_ONLY = ["fluxpathsim_gui.app", "fluxpathsim_gui.qt_inputs", "fluxpathsim_gui.qt_geometry", "fluxpathsim_gui.qt_results",
           "fluxpathsim_gui.qt_tools"]


def test_form_checks_and_kwargs(tmp_path):
    d = api.load(REF_I)
    f = FX.FemmExportForm(point="current", current_mode="dq", id_text="-10", iq_text="x", angle_text="400",
                          path=str(tmp_path / "nofolder" / "m.fem"))
    e = f.validate(d)
    assert set(e) == {"iq", "angle", "path"}
    f.iq_text, f.angle_text, f.path = "20", "", str(tmp_path / "m")
    assert f.validate(d) == {}
    job = f.job(d, RunSettings(grid_points=11, n_theta=1))
    assert job.path.name == "m.fem"
    assert job.kwargs == {"point": "current", "mesh": "normal", "rotor_angle_deg": None, "id_A_rms": -10.0,
                          "iq_A_rms": 20.0}
    f.current_mode, f.I_text, f.gamma_text = "polar", str(d.operating.Imax_A), "30"     # 1.41 x Imax rms
    assert "I" in f.validate(d)
    f.point = "rated"
    kw = f.export_kwargs(RunSettings(grid_points=11, n_theta=1))
    assert kw["map_settings"].n_id == 11 and "results" not in kw
    res = object()
    assert f.export_kwargs(RunSettings(), res)["results"] is res
    assert FX.FemmExportForm.point_note("rated", False, False).startswith("Needs the flux map")
    assert FX.FemmExportForm.point_note("rated", True, False) == "From the current results."
    assert f.job(None) is None


def test_job_runs_and_reports(tmp_path):
    d = api.load(REF_I)
    f = FX.FemmExportForm(point="demag", mesh="coarse", angle_text="10", path=str(tmp_path / "x"))
    out = f.job(d).execute()
    assert out.error == "" and out.result.fem_path.exists() and out.result.note_path.exists()
    level, text = FX.outcome_message(out)
    assert level == "info" and "x.fem" in text and "mesh coarse" in text
    assert W.read_fem(out.result.fem_path).boundaries[1]["innerangle"] == pytest.approx(-10.0)
    bad = FX.FemmExportJob(d, tmp_path / "y.fem", {"point": "current"})
    level, text = FX.outcome_message(bad.execute())
    assert level == "error" and "currents" in text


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
    import time
    if app is not None:
        t0 = time.time()
        while dlg.worker is not None and time.time() - t0 < timeout:
            app.processEvents()
            time.sleep(0.02)
    else:
        dlg._on_done(dlg.worker.job.execute(lambda d, t: dlg._on_progress(d, t)))


def test_dialog_exports(app_module, tmp_path):
    mod, app = app_module
    from fluxpathsim_gui.qt_tools import FemmExportDialog
    w = mod.MainWindow(prefs=P.Preferences(), prefs_path=tmp_path / "prefs.json")
    w.vm.new_from_template("industrial")
    assert hasattr(w, "act_export_femm")
    dlg = FemmExportDialog(w, w)
    dlg.set_form(path=str(tmp_path / "Ref-I_noload.fem"))
    dlg.set_form(point="typical")
    assert dlg.form.path == str(tmp_path / "Ref-I_typical.fem")
    dlg.set_form(point="current", current_mode="polar", I_text="20", gamma_text="40", angle_text="12",
                 mesh="coarse", path=str(tmp_path / "ref_i_current"))
    dlg.export()
    _finish(dlg, app)
    r = dlg.outcome.result
    assert dlg.outcome.error == "" and r.fem_path == tmp_path / "ref_i_current.fem"
    assert r.point.I_A == pytest.approx(20 * math.sqrt(2)) and r.theta_r_deg == pytest.approx(12.0)
    dlg.set_form(point="current", current_mode="dq", id_text="abc")
    dlg.export()
    assert dlg.worker is None and "id" in dlg.form.errors


def test_file_name_follows_the_point():
    """Paul at CP-B: a typical-point export was saved as ..._noload.fem (the name was suggested once, at no load)."""
    p = FX.suggested_path("C:/work", "Ref-V", "noload")
    assert p.endswith("Ref-V_noload.fem")
    assert FX.retarget_path(p, "noload", "typical").endswith("Ref-V_typical.fem")
    assert FX.retarget_path("C:/work/Ref-V_noload", "noload", "rated").endswith("Ref-V_rated.fem")
    assert FX.retarget_path("C:/work/my_model.fem", "noload", "rated") == "C:/work/my_model.fem"   # typed by the user
    assert FX.retarget_path(p, "noload", "noload") == p
