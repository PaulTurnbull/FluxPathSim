"""WP30: winding wizard — Nph and z by hand calculation, the check() rules, apply through the view-model, dialog."""
import importlib
import sys

import matplotlib
import pytest

from fluxpathsim import api
from fluxpathsim.model import check, derived
from fluxpathsim_gui import prefs as P
from fluxpathsim_gui import winding_wizard as W

PRIUS = "benchmarks/ref_v_prius2004.ipm.json"
REF_I = "benchmarks/ref_i_oilpump.ipm.json"
QT_ONLY = ["fluxpathsim_gui.app", "fluxpathsim_gui.qt_inputs", "fluxpathsim_gui.qt_geometry", "fluxpathsim_gui.qt_results",
           "fluxpathsim_gui.qt_tools"]

try:
    import PySide6  # noqa: F401
    HAVE_QT = True
except ImportError:
    HAVE_QT = False


@pytest.fixture(scope="module")
def designs():
    return {f: api.load(f) for f in (PRIUS, REF_I)}


def _design(base, Q, poles):
    d = base.model_copy(deep=True)
    d.stator.Q, d.winding.poles = Q, poles
    return d


# (Q, poles, layers, pitch, Nc, a) -> (coils per phase, z, Nph) by hand: coils per phase = Q / 3 (double layer) or
# Q / 6 (single layer); z = Nc x conductor positions; Nph = coils per phase x Nc / a
CASES = [
    ((48, 8, 1, 6, 9, 1), (8, 9, 72)),          # Prius as built
    ((48, 8, 2, 5, 5, 2), (16, 10, 40)),        # Prius, double layer 5/6 pitch, two paths
    ((48, 8, 2, 6, 3, 4), (16, 6, 12)),
    ((36, 4, 2, 7, 10, 1), (12, 20, 120)),
    ((36, 4, 1, 9, 12, 2), (6, 12, 36)),
    ((48, 4, 2, 10, 4, 4), (16, 8, 16)),
    ((24, 4, 2, 5, 20, 2), (8, 40, 80)),
    ((9, 6, 2, 1, 15, 1), (3, 30, 45)),         # FSCW: Ref-I
    ((12, 10, 2, 1, 8, 2), (4, 16, 16)),        # FSCW 12/10
    ((12, 8, 2, 1, 11, 4), (4, 22, 11)),        # FSCW 12/8
]


@pytest.mark.parametrize("inp,expected", CASES)
def test_nph_and_z_by_hand(inp, expected, designs):
    Q, poles, layers, pitch, Nc, a = inp
    d = _design(designs[REF_I] if pitch == 1 else designs[PRIUS], Q, poles)
    r = W.evaluate(d, layers, pitch, Nc, a)
    assert (r.coils_per_phase, r.conductors_per_slot, r.Nph) == expected, r.errors
    assert r.ok
    assert r.winding_type == ("tooth coil" if pitch == 1 else "distributed")


def test_matches_engine_and_check_rules(designs):
    d = designs[PRIUS]
    r = W.evaluate(d, 2, 5, 5, 2)
    e = d.model_copy(deep=True)
    e.winding.layers, e.winding.coil_pitch_slots, e.winding.a, e.winding.Nph = 2, 5, 2, 40
    w = derived(e).winding
    assert r.kw[1] == pytest.approx(w.kw1, abs=1e-12) and r.kw[1] == pytest.approx(0.9330127, abs=1e-6)
    assert (r.Rs_ohm, r.J_rms, r.fill) == (w.Rs_ohm, w.J_rms_A_mm2, w.fill_achieved)
    assert r.wire == w.wire.label
    assert not [i for i in check(e) if i.level == "error" and i.field.startswith("winding")]
    bad = W.evaluate(d, 2, 5, 5, 3)                           # 3 paths do not divide 16 coils
    assert not bad.ok and "do not divide the 16 coils" in bad.errors[0] and bad.Nph == 0
    assert not W.evaluate(d, 2, 99, 5, 1).ok                   # impossible pitch: the layout's own message
    assert not W.evaluate(d, 2, 5, 0, 1).ok
    start = W.from_design(d)
    assert (start.Nc, start.a, start.Nph, start.layers) == (9, 1, 72, 1)


def test_options_table(designs):
    d = designs[PRIUS]
    rows = W.options(d, 1, None)
    assert {k: rows[0][k] for k in ("Nc", "a", "Nph", "z")} == {"Nc": 9, "a": 1, "Nph": 72, "z": 9}
    assert all(r["Nph"] * r["a"] == 8 * r["Nc"] for r in rows)
    assert all(W.evaluate(d, 1, None, r["Nc"], r["a"]).ok for r in rows)
    assert {r["a"] for r in rows if r["Nph"] == 72} == {1, 2, 4, 8}


def test_apply_through_viewmodel(tmp_path, monkeypatch):
    monkeypatch.setenv("FLUXPATHSIM_CONFIG_DIR", str(tmp_path / "cfg"))
    from fluxpathsim_gui.viewmodel import MainViewModel
    vm = MainViewModel()
    vm.new_from_template("traction")
    r = W.evaluate(vm.doc.design, 2, 5, 5, 2)
    W.apply(vm, r)
    w = vm.doc.design.winding
    assert (w.layers, w.coil_pitch_slots, w.a, w.Nph) == (2, 5, 2, 40)
    W.apply(vm, W.evaluate(vm.doc.design, 2, None, 3, 1))     # back to the default pitch
    assert vm.doc.design.winding.Nph == 48 and vm.doc.design.winding.coil_pitch_slots is None     # auto (default)
    with pytest.raises(ValueError):
        W.apply(vm, W.evaluate(vm.doc.design, 2, 5, 5, 3))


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
        yield importlib.import_module("fluxpathsim_gui.app")
        app.processEvents()
        matplotlib.use("Agg", force=True)
    else:
        from tests import _fake_qt
        _fake_qt.install(monkeypatch)
        yield importlib.import_module("fluxpathsim_gui.app")
    for m in QT_ONLY:
        sys.modules.pop(m, None)


@pytest.mark.gui
def test_dialog_applies(app_module, tmp_path):
    from fluxpathsim_gui.qt_tools import WindingWizardDialog
    w = app_module.MainWindow(prefs=P.Preferences(), prefs_path=tmp_path / "prefs.json")
    w.vm.new_from_template("traction")
    assert hasattr(w, "act_wizard")
    dlg = WindingWizardDialog(w, w)
    assert dlg.result.Nph == 72
    dlg.set_values(layers=2, pitch=5, Nc=5, a=2)
    assert dlg.result.ok and dlg.result.Nph == 40
    dlg.use_option(0)                                          # nearest valid choice to the design's Nph (72)
    assert dlg.result.Nph == 72 and dlg.result.layers == 2
    dlg.set_values(Nc=5, a=2)
    dlg.apply()
    assert w.vm.doc.design.winding.Nph == 40 and w.vm.doc.design.winding.a == 2


# ---- D103 (Paul at CP-C): reverse engineering from conductors per slot, short-time current density warning ----



def high_current_density_design(prius):
    """The Prius with 1.6 x its maximum current: about 48 A/mm2 rms at Imax, a few-seconds rating."""
    d = prius.model_copy(deep=True)
    d.operating.Imax_A *= 1.6
    return d


def test_same_z_options_match_engine(designs):
    d = designs[PRIUS]
    rows = W.same_z_options(d, 1, None)                       # Prius as built: z = 9, 8 coils per phase
    first = [r for r in rows if r["z"] == 9]
    assert rows[:4] == first and [(r["a"], r["Nph"]) for r in first] == [(1, 72), (2, 36), (4, 18), (8, 9)]
    assert {r["z"] for r in rows} == {8, 9, 10}
    for r in rows:                                            # J and Rs scaled from a = 1 equal the engine's own
        e = W.evaluate(d, 1, None, r["Nc"], r["a"])
        assert e.ok and e.Nph == r["Nph"] == 48 * r["z"] // (6 * r["a"])
        assert r["J"] == pytest.approx(e.J_rms, rel=1e-12) and r["Rs"] == pytest.approx(e.Rs_ohm, rel=1e-12)
    dl = W.same_z_options(d, 2, 5, z=10)                      # double layer: z = 2 Nc, 16 coils per phase
    assert [(r["Nc"], r["a"], r["Nph"]) for r in dl if r["z"] == 10] == [(5, 1, 80), (5, 2, 40), (5, 4, 20),
                                                                         (5, 8, 10), (5, 16, 5)]
    e = d.model_copy(deep=True)
    e.overrides.Rs_ohm = 0.05
    assert all(r["Rs"] is None for r in W.same_z_options(e, 1, None))


def test_nc_from_z(designs):
    d = designs[PRIUS]
    assert W.nc_from_z(d, 1, None, 9) == (9, None)
    assert W.nc_from_z(d, 2, 5, 10) == (5, None)
    Nc, err = W.nc_from_z(d, 2, 5, 9)
    assert Nc is None and "even" in err


def test_short_time_current_density_warning(designs):
    alt = high_current_density_design(designs[PRIUS])
    r = W.from_design(alt)
    assert r.J_rms > W.J_SHORT_TIME_A_MM2 and r.ok
    assert any("only a few seconds" in m for m in r.warnings)
    assert dict(W.summary_rows(r, alt.operating.Imax_A))[
        f"Current density at Imax ({alt.operating.Imax_A / W.SQRT2:.4g} A rms)"].endswith("(a few seconds only)")
    p = W.from_design(designs[PRIUS])                         # 30 A/mm2: no warning
    assert p.J_rms < W.J_SHORT_TIME_A_MM2 and not any("few seconds" in m for m in p.warnings)


@pytest.mark.gui
def test_dialog_reverse_engineering(app_module, tmp_path):
    from fluxpathsim_gui.qt_tools import WindingWizardDialog
    w = app_module.MainWindow(prefs=P.Preferences(), prefs_path=tmp_path / "prefs.json")
    w.vm.new_from_template("traction")
    dlg = WindingWizardDialog(w, w)
    dlg.set_values(Nc=9, a=1)                                 # (the fake Qt's line edits hold no text)
    assert [o["Nph"] for o in dlg._z_options[:4]] == [72, 36, 18, 9]
    dlg.use_z_option(1)                                       # same z = 9, two parallel paths
    assert (dlg.result.Nc, dlg.result.a, dlg.result.Nph) == (9, 2, 36)
    dlg.set_values(layers=2, pitch=5)
    dlg.set_z(10)                                             # double layer: Nc = z / 2
    assert (dlg.result.Nc, dlg.result.conductors_per_slot) == (5, 10)
    dlg.set_z(9)                                              # odd z refused, the winding is unchanged
    assert dlg.result.Nc == 5


@pytest.mark.gui
def test_fit_dialog_uses_height_for_width_and_screen(app_module):
    """D123: the wizards ask for the height their wrapped text needs at the chosen width (Paul saw Qt's
    "Unable to set geometry" message: 972 px asked, 988 px needed), capped to the screen."""
    from fluxpathsim_gui.qt_tools import fit_dialog

    class Size:
        def __init__(self, w, h): self._w, self._h = w, h
        def width(self): return self._w
        def height(self): return self._h

    class Layout:
        def activate(self): pass
        def hasHeightForWidth(self): return True
        def totalHeightForWidth(self, w): return 988 if w == 1228 else 0
        def totalMinimumSize(self): return Size(967, 972)

    class Screen:
        def __init__(self, h): self.h = h
        def availableGeometry(self): return Size(2560, self.h)

    class Dlg:
        def __init__(self, h_screen): self.size, self.scr = (0, 0), Screen(h_screen)
        def layout(self): return Layout()
        def adjustSize(self): self.size = (1228, 972)
        def width(self): return self.size[0]
        def height(self): return self.size[1]
        def screen(self): return self.scr
        def resize(self, w, h): self.size = (w, h)

    d = Dlg(1400)
    fit_dialog(d)
    assert d.size == (1228, 988)
    d = Dlg(900)                                      # small screen: capped, leaving room for the title bar
    fit_dialog(d)
    assert d.size == (1228, 860)
