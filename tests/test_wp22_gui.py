"""WP22: preferences, geometry hit testing, and a smoke test of the main window.

The window test runs on real PySide6 (offscreen) where it is installed (Paul's machine), and on a permissive fake
Qt elsewhere (Claude's workspace), so the window code is exercised in both places."""

import importlib
import json
import os
import sys

import numpy as np
import pytest

from fluxpathsim_gui import prefs as P
from fluxpathsim_gui.geometry_view import GeometryHitTester, region_name
from fluxpathsim_gui.run import RunSettings
from fluxpathsim_gui.viewmodel import MainViewModel

pytestmark = pytest.mark.gui

try:
    import PySide6  # noqa: F401
    HAVE_QT = True
except ImportError:
    HAVE_QT = False


# ---------------------------------------------------------------------------
# Preferences
# ---------------------------------------------------------------------------

def test_prefs_round_trip(tmp_path):
    p = P.Preferences(length_unit="in", run=RunSettings(grid_points=15, n_theta=3, efficiency_map=True,
                                                        back_emf_rpm=2000.0), geometry_view="full",
                      splitter_sizes=[1, 2, 3], window_geometry="abc=")
    for k in range(10):
        f = tmp_path / f"d{k}.ipm.json"
        f.write_text("{}")
        p.add_recent(f)
    assert len(p.recent_files) == P.MAX_RECENT and p.recent_files[0].endswith("d9.ipm.json")
    p.add_recent(tmp_path / "d5.ipm.json")
    assert p.recent_files[0].endswith("d5.ipm.json") and len(set(p.recent_files)) == P.MAX_RECENT
    out = P.save(p, tmp_path / "cfg" / "settings.json")
    q = P.load(out)
    assert q.to_dict() == p.to_dict()
    (tmp_path / "d5.ipm.json").unlink()
    assert not any(r.endswith("d5.ipm.json") for r in q.existing_recent())


def test_prefs_bad_values_fall_back_to_defaults(tmp_path):
    f = tmp_path / "settings.json"
    f.write_text(json.dumps({"length_unit": "furlong", "run": {"grid_points": 20, "n_theta": 4,
                                                               "efficiency_map": "yes", "back_emf_rpm": -5},
                             "recent_files": ["a", 3], "geometry_view": "exploded", "splitter_sizes": ["x"]}))
    p = P.load(f)
    assert p.length_unit == "mm" and p.run == RunSettings() and p.recent_files == ["a"]
    assert p.geometry_view == "pole" and p.splitter_sizes == []
    f.write_text("{broken")
    assert P.load(f).to_dict() == P.Preferences().to_dict()
    assert P.load(tmp_path / "missing.json").length_unit == "mm"
    assert P.Preferences.from_dict([1, 2]).length_unit == "mm"


def test_prefs_location(monkeypatch, tmp_path):
    monkeypatch.setenv("FLUXPATHSIM_CONFIG_DIR", str(tmp_path))
    assert P.config_dir() == tmp_path
    assert P.save(P.Preferences()) == tmp_path / "settings.json"
    monkeypatch.delenv("FLUXPATHSIM_CONFIG_DIR")
    assert "FluxPathSim" in str(P.config_dir()) or "fluxpathsim" in str(P.config_dir())


def test_vm_preferences_apply_and_store():
    vm = MainViewModel()
    p = P.Preferences(length_unit="in", run=RunSettings(n_theta=3), geometry_view="sector")
    vm.apply_preferences(p)
    assert vm.length_unit == "in" and vm.run_settings.n_theta == 3 and vm.geometry_view == "sector"
    vm.set_run_setting("grid_points", 31)
    q = P.Preferences()
    vm.store_preferences(q)
    assert q.run.grid_points == 31 and q.length_unit == "in" and q.geometry_view == "sector"


# ---------------------------------------------------------------------------
# Geometry hit testing and hover text
# ---------------------------------------------------------------------------

def _centroid_of(design, region, kind_index=(0, 0)):
    from fluxpathsim.geometry.draw import motor_patches
    from fluxpathsim.model import derived
    der = derived(design)
    for p in motor_patches(der.stator, der.rotor):
        if p.region == region and p.index[: len(kind_index)] == kind_index[: len(p.index)]:
            return p, p.polygon.mean(axis=0)
    raise LookupError(region)


@pytest.mark.parametrize("template", ["traction", "industrial"])
def test_hit_test_finds_regions(template):
    vm = MainViewModel()
    vm.new_from_template(template)
    d = vm.doc.design
    h = GeometryHitTester()
    h.update(d)
    for region in ("magnet", "tooth_body", "yoke", "winding", "rotor_yoke"):
        p, c = _centroid_of(d, region)
        key = h.hit(*c)
        assert key is not None and key.split("[")[0].endswith(region), (region, key)
    assert h.hit(0.0, 0.0) == "rotor.shaft"
    assert h.hit(1e4, 0.0) is None and h.hit(None, None) is None
    # a magnet sits inside its pocket: the magnet wins
    p, _ = _centroid_of(d, "magnet")
    inner = p.polygon.mean(axis=0) * 0.999
    assert h.hit(*inner).startswith("rotor.magnet")


def test_hit_tester_caches_and_resets():
    vm = MainViewModel()
    h = GeometryHitTester()
    h.update(vm.doc.design)
    n = len(h._items)
    h.update(vm.doc.design)                      # same design: not rebuilt
    assert len(h._items) == n and n > 100
    h.update(None)
    assert h.hit(0, 0) is None


def test_region_names_and_hover_text():
    assert region_name("rotor.bridge[2][1]") == "rotor bridge (pole 3)"
    assert region_name("stator.tooth_body[0]") == "stator tooth body (tooth 1)"
    assert region_name("stator.winding[4]") == "stator winding (slot 5)"
    assert region_name("rotor.shaft") == "rotor shaft"
    vm = MainViewModel()
    t = vm.region_info("rotor.bridge[0][1]")
    assert t == "rotor bridge (pole 1): Tangential bridge thickness tb = 1.5 mm"
    assert vm.region_info("rotor.shaft").endswith("Dsh = 110.64 mm")
    assert vm.region_info(None) == ""
    vm.set_length_unit("in")
    assert vm.region_info("rotor.bridge[0][1]").endswith("in")


def test_issue_list_has_paths_and_focus():
    vm = MainViewModel()
    log = []
    vm.on("select", lambda **kw: log.append(kw))
    vm.set_text("stator.Dsi_mm", "300")
    rows = vm.issue_list()
    assert rows[0][:2] == ("error", "stator.Dsi_mm")
    vm.focus_field(rows[0][1])
    assert log[-1] == {"path": "stator.Dsi_mm", "tab": "stator"}
    vm.focus_field("")                           # general issue: nothing to focus
    assert len(log) == 1


def test_file_event_on_open_and_save(tmp_path):
    vm = MainViewModel()
    log = []
    vm.on("file", lambda **kw: log.append(kw["path"]))
    p = vm.save(tmp_path / "a")
    assert vm.open(p) and log == [p, p]


# ---------------------------------------------------------------------------
# Window smoke test (real Qt offscreen, or the fake)
# ---------------------------------------------------------------------------

GUI_MODULES = ("fluxpathsim_gui.app", "fluxpathsim_gui.qt_inputs", "fluxpathsim_gui.qt_geometry")


@pytest.fixture
def app_module(monkeypatch, tmp_path):
    monkeypatch.setenv("FLUXPATHSIM_CONFIG_DIR", str(tmp_path / "cfg"))
    for m in GUI_MODULES:
        monkeypatch.delitem(sys.modules, m, raising=False)
    if HAVE_QT:
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
        import matplotlib
        matplotlib.use("QtAgg", force=True)
        from PySide6 import QtWidgets
        app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
        mod = importlib.import_module("fluxpathsim_gui.app")
        B = QtWidgets.QMessageBox.StandardButton
        monkeypatch.setattr(QtWidgets.QMessageBox, "question", staticmethod(lambda *a, **k: B.Discard))
        monkeypatch.setattr(QtWidgets.QMessageBox, "warning", staticmethod(lambda *a, **k: B.Ok))
        yield mod
        app.processEvents()
        matplotlib.use("Agg", force=True)
    else:
        from tests import _fake_qt
        _fake_qt.install(monkeypatch)
        yield importlib.import_module("fluxpathsim_gui.app")
    for m in GUI_MODULES:
        sys.modules.pop(m, None)


class _Ev:
    def __init__(self, x, y, button=1):
        self.xdata, self.ydata, self.button = x, y, button
        self.inaxes = object()


def test_main_window_smoke(app_module, tmp_path):
    w = app_module.MainWindow(prefs=P.Preferences(), prefs_path=tmp_path / "prefs.json")
    vm = w.vm
    assert vm.title().startswith("Ref-V") and vm.doc.topology == "V"
    assert set(w.inputs.tab_widgets) == {"stator", "rotor", "winding", "materials", "operating"}
    assert "rotor.alpha_deg" in w.inputs.tab_widgets["rotor"].rows
    # geometry drawn on the real Matplotlib figure
    w.geometry_pane.redraw()
    assert w.geometry_pane.figure.axes and w.geometry_pane.hits.hit(0, 0) == "rotor.shaft"

    # typing into a field goes through the view-model
    row = w.inputs.tab_widgets["stator"].rows["stator.L_mm"]
    row._on_text("90")
    assert vm.doc.value("stator.L_mm") == 90.0 and vm.unsaved_changes
    row._on_text("9x")
    assert not vm.can_run and vm.status().n_errors == 1
    w.issues.refresh()
    row._on_text("83.56")
    assert vm.can_run and not vm.unsaved_changes

    # override check box, topology switch rebuilds the rotor tab
    w.inputs.tab_widgets["stator"].rows["overrides.carter"]._on_override(True)
    assert vm.field("overrides.carter").auto is False
    vm.choose("rotor.topology", "Bar (I)")
    assert "rotor.alpha_deg" not in w.inputs.tab_widgets["rotor"].rows
    vm.choose("rotor.topology", "V")

    # units, hover and click on the geometry
    vm.set_length_unit("in")
    w.geometry_pane.redraw()
    _, c = _centroid_of(vm.doc.preview, "tooth_body")
    w.geometry_pane.on_click(_Ev(*c))
    assert w.geometry_pane.hits.hit(*c).startswith("stator.tooth_body")
    w.geometry_pane.on_move(_Ev(*c))
    vm.set_geometry_view("full")
    w.geometry_pane.redraw()

    # files and preferences
    p = vm.save(tmp_path / "w")
    assert p.exists() and str(p) in w.prefs.recent_files
    w.rebuild_recent_menu()
    vm.new_blank()
    assert not vm.can_run and "rotor.alpha_deg" in w.inputs.tab_widgets["rotor"].rows
    w.geometry_pane.redraw()                                    # nothing to draw: no exception
    assert w.open_path(p) and vm.doc.value("stator.L_mm") == 83.56
    vm.set_run_setting("n_theta", 3)
    w.refresh_everything()
    w.save_prefs()
    saved = P.load(tmp_path / "prefs.json")
    assert saved.length_unit == "in" and saved.run.n_theta == 3 and saved.geometry_view == "full"
    assert saved.recent_files and saved.recent_files[0] == str(p)
    w.show_message("info", "hello")
    w.close()


def test_gui_package_entry_points_exist():
    import tomllib
    from pathlib import Path
    cfg = tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml").read_text())
    assert cfg["project"]["gui-scripts"]["fluxpathsim"] == "fluxpathsim_gui.launcher:main"   # WP27 (was app:main)
    assert (Path(__file__).resolve().parents[1] / "fluxpathsim_gui" / "__main__.py").exists()
    assert os.path.exists(Path(__file__).resolve().parents[1] / "fluxpathsim_gui" / "templates")
    assert np  # numpy imported for helpers


def test_suggested_file_name_is_valid_on_windows(tmp_path):
    from fluxpathsim_gui.document import safe_file_name
    assert safe_file_name("Ref-V: 2004 Toyota Prius traction motor") == "Ref-V 2004 Toyota Prius traction motor"
    assert safe_file_name('a<b>c"d/e\\f|g?h*i') == "a b c d e f g h i"
    assert safe_file_name("  trailing dots... ") == "trailing dots"
    assert safe_file_name(":::") == "design" and safe_file_name("") == "design"
    assert safe_file_name("CON") == "CON_" and safe_file_name("x" * 300) == "x" * 120
    vm = MainViewModel()                                   # Paul, CP9: Save As refused the colon in the Ref-V name
    name = vm.suggested_file_name()
    assert name == "Ref-V 2004 Toyota Prius traction motor"
    p = vm.save(tmp_path / f"{name}.ipm.json")
    assert p.name == f"{name}.ipm.json" and vm.suggested_file_name() == name


def test_labels_have_no_development_references():
    from fluxpathsim_gui.forms import all_specs
    for topo in ("I", "V"):
        for path, spec in all_specs(topo).items():
            assert "(WP" not in spec.label and "(D" not in spec.label, (path, spec.label)
            assert "(WP" not in spec.tooltip, (path, spec.tooltip)
    s = all_specs("V")
    assert s["overrides.Rs_ohm"].label == "Phase resistance"
    assert s["overrides.mech_loss_W_per_krpm2"].label == "Friction and windage coefficient"
