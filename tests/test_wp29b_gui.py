"""WP29b: File > Export DXF... — the Qt-free form and the dialog (fake Qt here, real Qt with PySide6)."""
import importlib
import sys

import matplotlib
import pytest

from fluxpathsim import api
from fluxpathsim.geometry import dxf as D
from fluxpathsim_gui import dxf_export as DX
from fluxpathsim_gui import prefs as P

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
    f = DX.DxfExportForm(parts=set(), view="pole", angle_text="abc", path=str(tmp_path / "nofolder" / "m.dxf"))
    assert set(f.validate()) == {"parts", "view", "angle", "path"}
    f = DX.DxfExportForm(parts={"magnets", "stator", "axes"}, view="segment", angle_text=" 7.5 ",
                         path=str(tmp_path / "m"))
    assert f.validate() == {}
    job = f.job(api.load(REF_I))
    assert job.path.name == "m.dxf"
    assert job.kwargs == {"parts": ("stator", "magnets", "axes"), "view": "segment", "rotor_angle_deg": 7.5}
    f.angle_text = ""
    assert f.export_kwargs()["rotor_angle_deg"] == 0.0
    f.angle_text = "400"
    assert "angle" in f.validate()
    assert f.job(None) is None and "parts" in f.errors


def test_job_runs_and_reports(tmp_path):
    d = api.load(REF_I)
    out = DX.DxfExportForm(path=str(tmp_path / "x")).job(d).execute()
    assert out.error == "" and out.result.dxf_path.exists() and out.result.note_path.exists()
    level, text = DX.outcome_message(out)
    assert level == "info" and "x.dxf" in text and "STATOR_LAMINATION" in text and "x.dxf.txt" in text
    bad = DX.DxfExportJob(d, tmp_path / "y.dxf", {"parts": ("shaft",)})
    level, text = DX.outcome_message(bad.execute())
    assert level == "error" and "Unknown part" in text


def test_file_name_follows_the_view():
    p = DX.suggested_path("C:/work", "Ref-V")
    assert p.endswith("Ref-V.dxf") and DX.suggested_path("C:/work", "Ref-V", "segment").endswith("Ref-V_segment.dxf")
    s = DX.retarget_path(p, "full", "segment")
    assert s.endswith("Ref-V_segment.dxf")
    assert DX.retarget_path(s, "segment", "full").endswith("Ref-V.dxf")
    assert DX.retarget_path(p, "full", "full") == p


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
        yield importlib.import_module("fluxpathsim_gui.app"), app
        app.processEvents()
        matplotlib.use("Agg", force=True)
    else:
        from tests import _fake_qt
        _fake_qt.install(monkeypatch)
        yield importlib.import_module("fluxpathsim_gui.app"), None
    for m in QT_ONLY:
        sys.modules.pop(m, None)


def test_dialog_exports(app_module, tmp_path):
    mod, app = app_module
    from fluxpathsim_gui.qt_tools import DxfExportDialog
    w = mod.MainWindow(prefs=P.Preferences(), prefs_path=tmp_path / "prefs.json")
    w.vm.new_from_template("industrial")
    assert hasattr(w, "act_export_dxf")
    dlg = DxfExportDialog(w, w)
    dlg.set_form(path=str(tmp_path / "Ref-I.dxf"))
    dlg.set_form(view="segment")
    assert dlg.form.path == str(tmp_path / "Ref-I_segment.dxf")
    dlg.set_form(parts={"rotor", "magnets", "axes"}, angle_text="12")
    dlg.export()
    r = dlg.outcome.result
    assert dlg.outcome.error == "" and r.dxf_path == tmp_path / "Ref-I_segment.dxf"
    assert list(r.counts) == ["ROTOR_LAMINATION", "MAGNETS", "AXES"] and r.rotor_angle_deg == 12.0
    assert D.read_dxf(r.dxf_path)["entities"]
    dlg.set_form(angle_text="x")
    dlg.outcome = None
    dlg.export()
    assert dlg.outcome is None and "angle" in dlg.form.errors
