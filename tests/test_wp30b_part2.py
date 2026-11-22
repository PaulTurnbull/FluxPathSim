"""WP30 part 2 (D104): wire overrides, back-EMF constant and target, winding drawings, Winding-tab button, masses."""
import importlib
import math
import sys

import matplotlib
import pytest
from matplotlib.figure import Figure

from fluxpathsim import api
from fluxpathsim.mass import masses
from fluxpathsim.model import check, derived
from fluxpathsim.winding import build_layout
from fluxpathsim_gui import prefs as P
from fluxpathsim_gui import winding_plots as WP
from fluxpathsim_gui import winding_wizard as W
from fluxpathsim_gui.run import RunSettings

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
def prius():
    return api.load(PRIUS)


@pytest.fixture(scope="module")
def ref_i():
    return api.load(REF_I)


def _with_wire(d, awg, strands):
    e = d.model_copy(deep=True)
    e.overrides.wire_awg, e.overrides.wire_strands = awg, strands
    return e


# ---- wire overrides ----------------------------------------------------------------------------------------------

def test_wire_override_reproduces_auto_choice(prius, ref_i):
    for d in (prius, ref_i):
        w0 = derived(d).winding
        assert w0.wire_source == "auto"
        for awg, n in ((w0.wire.gauge, w0.wire.strands), (w0.wire.gauge, None), (None, w0.wire.strands)):
            w = derived(_with_wire(d, awg, n)).winding
            assert w.wire_source == "override" and w.wire == w0.wire
            assert (w.Rs_ohm, w.J_rms_A_mm2, w.fill_achieved, w.fill_gross) == (
                w0.Rs_ohm, w0.J_rms_A_mm2, w0.fill_achieved, w0.fill_gross)


def test_wire_override_used_as_given_and_checked(prius):
    w = derived(_with_wire(prius, 15, 6)).winding                # 6 x AWG 15: more copper than kfill allows
    assert w.wire.label == "6 x AWG 15" and w.fill_achieved > prius.winding.kfill
    iss = [i for i in check(_with_wire(prius, 15, 6)) if i.field == "overrides.wire_awg"]
    assert [i.level for i in iss] == ["warning"] and "above the slot fill factor" in iss[0].message
    assert w.Rs_ohm < derived(prius).winding.Rs_ohm             # more copper, lower resistance
    big = [i for i in check(_with_wire(prius, 10, 5)) if i.level == "error"]
    assert big and big[0].field == "overrides.wire_awg" and "does not fit" in big[0].message
    odd = [i for i in check(_with_wire(prius, 14.3, 4)) if i.level == "error"]
    assert odd and "half AWG" in odd[0].message
    assert derived(_with_wire(prius, 20, None)).winding.wire.strands > 4    # thinner wire: more strands fit


def test_masses_prius(prius):
    m = masses(prius)
    assert m.magnets_kg == pytest.approx(16 * 0.077, rel=0.01)      # 16 pieces of 77 g (published, R6)
    assert 15 < m.stator_steel_kg < 19 and 4 < m.rotor_steel_kg < 6 and 6 < m.winding_kg < 8
    assert m.total_kg == pytest.approx(m.stator_steel_kg + m.rotor_steel_kg + m.winding_kg + m.magnets_kg)
    al = prius.model_copy(deep=True)
    al.materials.conductor = "aluminium"
    ma = masses(al)
    assert ma.conductor == "aluminium" and ma.winding_kg < m.winding_kg      # same volume, lighter metal
    assert [k for k, _ in m.rows()][-1] == "Total active mass"


# ---- back-EMF constant ---------------------------------------------------------------------------------------------

def test_psi_per_turn_is_exactly_linear(prius):
    from fluxpathsim.mec import machine as M
    psi_u = W.psi_per_turn(prius, 1, None)
    sp, rp = M.machine_parts(prius)                          # the design as built: Nc = 9, a = 1
    psi_9 = M.no_load(sp, rp, n=W.NOLOAD_POSITIONS).psi_1
    assert psi_u * 9 == pytest.approx(psi_9, rel=1e-9)
    r = W.evaluate(prius, 1, None, 9, 1, psi_unit=psi_u)
    assert r.ke(8) == pytest.approx(92.1, rel=0.01)           # full run: 92.2 V LL rms at 1000 rpm (fundamental)
    assert W.evaluate(prius, 1, None, 9, 2, psi_unit=psi_u).ke(8) == pytest.approx(r.ke(8) / 2, rel=1e-12)
    nph = W.nph_for_target(r.ke(8), psi_u, 8, 8)
    assert nph == pytest.approx(72, rel=1e-9)
    rows = W.options(prius, 1, None, target_Nph=36, psi_unit=psi_u)
    assert rows[0]["Nph"] == 36 and rows[0]["Ke"] == pytest.approx(r.ke(8) / 2, rel=1e-9)
    z = W.same_z_options(prius, 1, None, psi_unit=psi_u)
    assert z[1]["a"] == 2 and z[1]["Ke"] == pytest.approx(r.ke(8) / 2, rel=1e-9)


# ---- wizard with a wire ------------------------------------------------------------------------------------------

def test_wizard_wire_and_apply(tmp_path, monkeypatch):
    monkeypatch.setenv("FLUXPATHSIM_CONFIG_DIR", str(tmp_path / "cfg"))
    from fluxpathsim_gui.viewmodel import MainViewModel
    vm = MainViewModel()
    vm.new_from_template("traction")
    d = vm.doc.design
    r = W.evaluate(d, 1, None, 9, 1, 15, 3)
    assert r.ok and r.wire == "3 x AWG 15" and (r.wire_gauge, r.wire_n) == (15, 3)
    assert dict(W.summary_rows(r, d.operating.Imax_A))["Wire (as entered)"] == "3 x AWG 15"
    W.apply(vm, r)
    o = vm.doc.design.overrides
    assert (o.wire_awg, o.wire_strands) == (15, 3)
    assert W.from_design(vm.doc.design).wire == "3 x AWG 15"
    W.apply(vm, W.evaluate(vm.doc.design, 1, None, 9, 1))     # back to auto
    o = vm.doc.design.overrides
    assert (o.wire_awg, o.wire_strands) == (None, None)
    assert not W.evaluate(d, 1, None, 9, 1, 10, 5).ok           # does not fit: Apply refused
    assert not W.evaluate(d, 1, None, 9, 1, 14.3, None).ok
    assert not W.evaluate(d, 1, 30, 9, 1).ok                    # pitch above Q / 2 (the check() rule)


def test_auto_values_for_wire_fields(tmp_path, monkeypatch):
    monkeypatch.setenv("FLUXPATHSIM_CONFIG_DIR", str(tmp_path / "cfg"))
    from fluxpathsim_gui.viewmodel import MainViewModel
    vm = MainViewModel()
    vm.new_from_template("traction")
    assert vm.doc.auto_value("overrides.wire_awg") == 14 and vm.doc.auto_value("overrides.wire_strands") == 4
    W.apply(vm, W.evaluate(vm.doc.design, 1, None, 9, 1, 15, 3))
    assert vm.doc.auto_value("overrides.wire_awg") == 14         # still the kfill choice behind the override
    rows = {r[0]: r for r in vm.derived_rows("winding")}
    assert rows["Wire"][1] == "3 x AWG 15" and rows["Wire"][3] == "as entered"


# ---- drawings ------------------------------------------------------------------------------------------------------

def test_star_of_slots():
    sp = WP.star_spokes(build_layout(48, 8, 1, 6))          # 48 / 8: t = 4, 12 spokes of 4 slots
    assert len(sp) == 12 and all(len(s[3]) == 4 for s in sp)
    assert sp[0][0] == 0 and sp[0][1:3] == (0, 1) and sp[0][3] == [1, 13, 25, 37]
    sp = WP.star_spokes(build_layout(9, 6, 2, 1))           # Ref-I tooth coils: 3 spokes
    assert len(sp) == 3


@pytest.mark.parametrize("args,nc,a", [((48, 8, 1, 6), 9, 1), ((48, 8, 2, 5), 5, 2), ((9, 6, 2, 1), 15, 1),
                                       ((72, 12, 2, 6), 9, 6), ((12, 10, 2, 1), 8, 2)])
def test_winding_drawing(args, nc, a):
    matplotlib.use("Agg", force=True)
    lay = build_layout(*args)
    fig = Figure(figsize=(10, 3.6))
    WP.draw_winding(fig, lay, nc, a)
    star, dev = fig.axes
    n = WP.slots_shown(lay)
    assert 6 <= n <= lay.Q and dev.get_xlim() == (0, n)
    assert f"Nph = {lay.coils_per_phase * nc // a}" in dev.get_title(loc="left")
    arcs = [p for p in dev.patches if type(p).__name__ == "Arc"]
    assert arcs and all(abs(p.width - (lay.pitch - (0.5 if lay.arrangement == "side" else 0))) < 1e-9 for p in arcs)
    ends = [p.center[0] + sgn * p.width / 2 for p in arcs for sgn in (-1, 1)]
    for k in range(n):                                       # every coil side shown has its end-turn arc (D105)
        sides = int(sum(abs(lay.C[m, k, pos]) for m in range(3) for pos in range(lay.positions)))
        assert sum(k < x < k + 1 for x in ends) >= sides, k


# ---- Results: masses ------------------------------------------------------------------------------------------------

@pytest.fixture(scope="module")
def ref_i_res(ref_i):
    return api.run(ref_i, RunSettings(grid_points=11, n_theta=3).options())


def test_masses_in_results(ref_i, ref_i_res):
    from fluxpathsim import report
    from fluxpathsim_gui.quantities import QUANTITIES
    from fluxpathsim_gui import compare as C
    m = masses(ref_i)
    assert ref_i_res.masses == m
    s = ref_i_res.summary()
    assert s["mass_total_kg"] == pytest.approx(m.total_kg) and s["mass_magnets_kg"] == m.magnets_kg
    assert QUANTITIES["mass_total"].value(ref_i_res) == pytest.approx(m.total_kg)
    assert {"mass_total", "mass_magnets"} <= set(C.TABLE_KEYS)
    assert [r for r in report._mass_rows(ref_i_res)][1][0] == "Mass copper / magnets / total"


def test_masses_in_summary_rows(tmp_path, monkeypatch):
    monkeypatch.setenv("FLUXPATHSIM_CONFIG_DIR", str(tmp_path / "cfg"))
    from fluxpathsim_gui.viewmodel import MainViewModel
    vm = MainViewModel()
    vm.new_from_template("industrial")
    vm.set_run_setting("grid_points", 11)
    vm.set_run_setting("n_theta", 3)
    assert vm.run_blocking().status == "done"
    labels = [r[0] for r in vm.summary_rows()]
    i = labels.index("Mass (active parts; no housing or shaft)")
    assert labels[i + 1:i + 6] == ["Stator steel", "Rotor steel", "Winding (copper)", "Magnets", "Total active mass"]
    assert [r[2] for r in vm.summary_rows()[i + 1:i + 6]] == ["kg"] * 5


# ---- dialog and the Winding-tab button --------------------------------------------------------------------------------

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
def test_dialog_part2(app_module, tmp_path):
    from fluxpathsim_gui.qt_tools import WindingWizardDialog
    w = app_module.MainWindow(prefs=P.Preferences(), prefs_path=tmp_path / "prefs.json")
    w.vm.new_from_template("traction")
    assert w.inputs.on_wizard == w.open_wizard and w.inputs.wizard_btn is not None
    dlg = WindingWizardDialog(w, w)
    assert dlg.result.Nph == 72 and dlg.result.ke(8) == pytest.approx(92.1, rel=0.01)
    dlg.set_values(ke_target=46.0)                              # half the back-EMF: about 36 turns
    assert dlg._target_Nph == pytest.approx(36, rel=0.01) and dlg._options[0]["Nph"] == 36
    dlg.use_option(0)
    assert dlg.result.Nph == 36
    dlg._text_changed("wire_awg", "15")
    dlg._text_changed("wire_strands", "3")
    assert dlg.result.wire == "3 x AWG 15" and dlg.result.ok
    dlg._text_changed("wire_awg", "abc")
    assert dlg._bad is not None
    dlg._text_changed("wire_awg", "")                           # blank: auto again
    assert dlg._bad is None and dlg.result.wire_awg is None
    dlg._text_changed("wire_awg", "15")
    dlg.apply()
    o = w.vm.doc.design.overrides
    assert w.vm.doc.design.winding.Nph == 36 and (o.wire_awg, o.wire_strands) == (15, 3)
