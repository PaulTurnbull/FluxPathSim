"""WP33: hairpin connection scheme (both ends, D106), winding wizard for bar windings, FEMM model / export of bar
stators, the hairpin benchmark Ref-H and its template."""
import importlib
import math
import sys

import matplotlib
import numpy as np
import pytest
from matplotlib.figure import Figure

from fluxpathsim import api
from fluxpathsim.model import check, derived
from fluxpathsim.winding import build_layout, hairpin_scheme
from fluxpathsim_gui import prefs as P
from fluxpathsim_gui import winding_plots as WP
from fluxpathsim_gui import winding_wizard as W

REF_H = "benchmarks/ref_h_hairpin.ipm.json"
QT_ONLY = ["fluxpathsim_gui.app", "fluxpathsim_gui.qt_inputs", "fluxpathsim_gui.qt_geometry", "fluxpathsim_gui.qt_results",
           "fluxpathsim_gui.qt_tools"]

try:
    import PySide6  # noqa: F401
    HAVE_QT = True
except ImportError:
    HAVE_QT = False


@pytest.fixture(scope="module")
def ref_h():
    return api.load(REF_H)


# ---- connection scheme ------------------------------------------------------------------------------------------

CASES = [(54, 6, 5, 9, 3), (48, 8, 4, 6, 1), (48, 8, 4, 6, 2), (48, 8, 4, 6, 4), (48, 8, 6, 6, 4), (72, 8, 6, 9, 2),
         (48, 8, 4, 5, 2), (36, 6, 2, 6, 1), (48, 8, 1, 6, 2), (36, 4, 3, 9, 3)]


@pytest.mark.parametrize("Q, poles, L, y, a", CASES)
def test_scheme_uses_every_bar_once_with_its_sign(Q, poles, L, y, a):
    lay = build_layout(Q, poles, L, y, bar=True)
    s = hairpin_scheme(lay, a)
    hp_per_phase = Q * L // 3
    for m in range(3):
        assert len(s.paths[m]) == a and all(len(p) == hp_per_phase // a for p in s.paths[m])
        bars = []
        for p in s.paths[m]:
            for u in p:
                assert lay.C[m, u.entry[0], u.entry[1]] == -1 and lay.C[m, u.exit[0], u.exit[1]] == 1
                bars += [u.entry, u.exit]
        assert len(bars) == len(set(bars)) == int(np.abs(lay.C[m]).sum())
        c = s.counts(m)
        assert c["weld"] == hp_per_phase and c["lead"] == c["neutral"] == a and c["I-pin"] == 2 * a
        assert c["pin"] + c["special"] == hp_per_phase - a                 # crown pins inside the paths
        assert c["special"] == c["step"] + c["layer change"] + c["jumper"]
    mags = [abs(e) for m in range(3) for e in s.path_emf[m]]
    assert max(mags) - min(mags) < 1e-9 * max(mags)
    assert s.balanced


@pytest.mark.parametrize("Q, poles, L, y, a", CASES)
def test_fixed_twist_rule(Q, poles, L, y, a):
    """D117 (Paul): the twisting machine twists every leg of a slot position alike, so every weld of a hairpin layer
    joins position 2k + 1 in slot s to position 2k in slot s + w (w = Q / p - y), and every connection that differs is
    a crown-end pin; leads are single-sided I-pins at the crown end."""
    lay = build_layout(Q, poles, L, y, bar=True)
    s = hairpin_scheme(lay, a)
    w = Q // (poles // 2) - y
    assert s.weld_span == w and s.twist[0] == -w / 2 and s.twist[1] == w / 2
    for m in range(3):
        for c in s.of(m):
            if c.kind == "weld":
                odd, even = (c.a, c.b) if c.a[1] % 2 else (c.b, c.a)
                assert c.end == "weld" and even[1] == odd[1] - 1 and even[0] == (odd[0] + w) % Q
            else:
                assert c.end == "crown"
            if c.kind == "pin":                                        # standard hairpin: 2k in s, 2k + 1 in s + y
                lo, hi = sorted((c.a, c.b), key=lambda b: b[1])
                assert hi[1] == lo[1] + 1 and lo[1] % 2 == 0 and hi[0] == (lo[0] + y) % Q
            if c.kind == "special" and c.note == "jumper":
                assert c.a[1] == c.b[1]


def test_scheme_is_a_wave_with_grouped_special_pins():
    s = hairpin_scheme(build_layout(48, 8, 4, 6, bar=True), 1)
    c = s.counts(0)
    assert (c["pin"], c["special"], c["jumper"], c["layer change"], c["step"]) == (48, 15, 1, 6, 8)
    assert {abs(x.span) for x in s.of(0, "special") if x.note == "step"} <= {5, 7}     # y -+ 1
    assert len(s.special_pins(0)) <= 8
    slots = [x.a[0] for x in s.of(0, "special")] + [x.b[0] for x in s.of(0, "special")]
    rel = [(k - slots[0] + 24) % 48 - 24 for k in slots]                      # round the machine from the first
    assert max(rel) - min(rel) <= 2 * 48 // 8 + 2                             # within two pole pitches
    s2 = hairpin_scheme(build_layout(48, 8, 4, 6, bar=True), 2)             # two paths: split at the jumper
    assert s2.counts(0)["jumper"] == 0
    assert all(x.a[1] == 7 for x in s.of(0) if x.kind in ("lead", "neutral"))    # a = 1: I-pins at the slot bottom
    assert sorted(x.a[1] for x in s2.of(0) if x.kind in ("lead", "neutral")) == [0, 0, 7, 7]   # a = 2: split at 0


def test_scheme_reports_unequal_paths_and_refuses_round_wire():
    s = hairpin_scheme(build_layout(36, 4, 1, 9, bar=True), 3)              # 4 hairpins of each belt slot, 3 paths
    assert not s.balanced
    with pytest.raises(ValueError):
        hairpin_scheme(build_layout(48, 8, 2, 5), 1)
    with pytest.raises(ValueError):
        hairpin_scheme(build_layout(48, 8, 4, 6, bar=True), 3)              # 3 does not divide 64 hairpins


def test_scheme_matches_the_back_emf():
    """Each path's EMF phasor x a = the phase's winding phasor (the scheme carries the winding exactly)."""
    lay = build_layout(54, 6, 5, 9, bar=True)
    s = hairpin_scheme(lay, 3)
    for m in range(3):
        assert sum(s.path_emf[m]) == pytest.approx(lay.phasor(m), abs=1e-9)


# ---- two-ended diagram ------------------------------------------------------------------------------------------

def test_hairpin_diagram_draws_both_ends():
    matplotlib.use("Agg", force=True)
    lay = build_layout(54, 6, 5, 9, bar=True)
    fig = Figure(figsize=(12, 4))
    WP.draw_winding(fig, lay, 1, 3)
    ax = fig.axes[1]
    title = ax.get_title(loc="left")
    assert "both ends" in title and "3 parallel paths of 30 weld pairs" in title and "special pins" in title
    assert "twisted 4.5 slots" in title
    texts = [t.get_text() for t in ax.texts]
    assert sorted(t for t in texts if t.startswith("A")) == ["A1", "A2", "A3"] and texts.count("N") == 3
    assert "crown end" in texts and "weld end" in texts
    fig2 = Figure()
    WP.draw_winding(fig2, build_layout(48, 8, 4, 6, bar=True), 1, 3)        # a that does not divide: a message
    assert any("do not divide" in t.get_text() for t in fig2.axes[1].texts)


# ---- wizard -----------------------------------------------------------------------------------------------------

def test_evaluate_bar_matches_the_engine(ref_h):
    psi = W.bar_psi_per_turn(ref_h, None)
    r = W.bar_from_design(ref_h, psi_unit=psi)
    w = derived(ref_h).winding
    assert r.ok and r.bar and (r.layers, r.a, r.Nph, r.conductors_per_slot) == (6, 4, 24, 12)
    assert r.Rs_ohm == w.Rs_ohm and r.J_rms == w.J_rms_A_mm2 and r.fill == w.fill_achieved
    assert r.f_max_Hz == pytest.approx(4 * 14000 / 60)
    assert r.ac_max == pytest.approx(float(w.ac_factor(r.f_max_Hz)))
    assert r.paths_balanced and r.kw[1] == pytest.approx(w.kw1)
    assert r.welds == 96 and r.i_pins == 8 and r.special_pins == 20 and r.special_shapes >= 1
    # no-load flux linkage scales exactly with layers / a; the run's psi_m agrees within the averaging
    res = api.run(ref_h)
    assert r.psi_1_Wb == pytest.approx(res.summary()["pm_psi_m_Wb"], rel=0.03)
    assert r.base_source == "n0" and r.base_rpm > res.envelope.base_speed_rpm      # n0 is above base speed
    rb = W.bar_from_design(ref_h, base_ref=(res.envelope.base_speed_rpm, 24), psi_unit=psi)
    assert rb.base_source == "run" and rb.base_rpm == pytest.approx(res.envelope.base_speed_rpm)
    assert 1 < rb.ac_base < rb.ac_max
    rows = dict(W.bar_summary_rows(rb, ref_h.operating.Imax_A, 8))
    assert rows["Series turns per phase Nph"] == "24" and "equal EMFs" in rows[
        "Parallel paths in the generated connection"]


def test_evaluate_bar_errors_and_options(ref_h):
    assert not W.evaluate_bar(ref_h, 6, None, 5).ok                        # 5 does not divide 96 hairpins
    assert not W.evaluate_bar(ref_h, 7, None, 1).ok
    assert not W.evaluate_bar(ref_h, 6, 30, 1).ok                          # pitch above Q / 2
    short = W.evaluate_bar(ref_h, 6, 5, 4)
    assert short.ok and any("two phases" in m for m in short.warnings)
    assert not W.evaluate_bar(ref_h, 6, None, 4, bar_width_mm=9.0).ok      # too wide for the slot
    opts = W.bar_options(ref_h, None)
    assert opts[0]["Nph"] == 24 and len({(o["L"], o["a"]) for o in opts}) == len(opts)
    for o in opts[:6]:
        e = W.evaluate_bar(ref_h, o["L"], None, o["a"])
        assert e.Nph == o["Nph"] == 48 * o["L"] // (3 * o["a"])
        assert o["J"] == pytest.approx(e.J_rms, rel=1e-12) and o["Rs"] == pytest.approx(e.Rs_ohm, rel=1e-12)
        assert o["ac_max"] == pytest.approx(e.ac_max) and o["balanced"] == e.paths_balanced
        assert o["special"] == e.special_pins
    thin = [o for o in W.bar_options(ref_h, None, n=40) if o["a"] == 1]
    ac = [o["ac_max"] for o in sorted(thin, key=lambda o: o["L"])]
    assert ac == sorted(ac, reverse=True)                                  # more, thinner bars: lower AC factor


def test_apply_bar_through_the_viewmodel(tmp_path, monkeypatch):
    monkeypatch.setenv("FLUXPATHSIM_CONFIG_DIR", str(tmp_path / "cfg"))
    from fluxpathsim_gui.viewmodel import MainViewModel
    vm = MainViewModel()
    vm.new_from_template("hairpin")
    d = vm.doc.design
    assert d.stator.slot_type == "bar" and vm.doc.can_run
    W.apply_bar(vm, W.evaluate_bar(d, 4, None, 2))
    w = vm.doc.design.winding
    assert (w.hairpin_layers, w.a, w.Nph, w.coil_pitch_slots) == (4, 2, 32, None)
    W.apply_bar(vm, W.evaluate_bar(vm.doc.design, 4, 5, 2, bar_width_mm=3.0, bar_height_mm=1.5))
    w = vm.doc.design.winding
    assert (w.coil_pitch_slots, w.bar_width_mm, w.bar_height_mm) == (5, 3.0, 1.5)
    with pytest.raises(ValueError):
        W.apply_bar(vm, W.evaluate_bar(vm.doc.design, 4, None, 3))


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
def test_bar_wizard_dialog(app_module, tmp_path):
    from fluxpathsim_gui.qt_tools import BarWizardDialog
    w = app_module.MainWindow(prefs=P.Preferences(), prefs_path=tmp_path / "prefs.json")
    w.vm.new_from_template("hairpin")
    dlg = BarWizardDialog(w, w)
    assert dlg.result.ok and dlg.result.Nph == 24 and dlg._options[0]["Nph"] == 24
    dlg.set_values(layers=4, a=2)
    assert dlg.result.Nph == 32 and dlg.result.ok
    dlg._text_changed("bar_w", "abc")
    assert dlg._bad is not None
    dlg._text_changed("bar_w", "")
    assert dlg._bad is None and dlg.result.bar_width_mm is None
    dlg.set_values(ke_target=dlg.result.ke(8) * 0.75)                      # 3/4 of the back-EMF: Nph 24
    assert dlg._target_Nph == pytest.approx(24, rel=0.01) and dlg._options[0]["Nph"] == 24
    dlg.use_option(0)
    dlg.tabs.setCurrentIndex(1)
    dlg._draw()
    dlg.apply()
    assert w.vm.doc.design.winding.Nph == 24


# ---- FEMM model and export of bar stators -------------------------------------------------------------------------

def test_femm_model_of_a_bar_stator(ref_h, tmp_path):
    from fluxpathsim.femm.export import export_femm
    from fluxpathsim.femm.model import build_model, check_model
    m = build_model(ref_h)
    assert check_model(m) == []
    bars = [lb for lb in m.labels if lb.region.startswith("winding[")]
    assert len(bars) == 48 * 12 and {abs(lb.turns) for lb in bars} == {1} and all(lb.circuit for lb in bars)
    lay = derived(ref_h).winding.layout
    for lb in bars[:24]:
        k, pos = (int(x) for x in lb.region[len("winding["):-1].split("]["))
        ph = "ABC".index(lb.circuit)
        assert lb.turns == lay.C[ph, k, pos]
    assert sum(1 for lb in m.labels if lb.region.startswith("slot_air[")) >= 48     # liner / gaps stay air
    assert m.parallel_paths == 4
    res = export_femm(ref_h, tmp_path / "refh.fem", "current", I_A_rms=200.0, gamma_deg=40.0)
    assert res.fem_path.exists() and res.counts["block_labels"] == len(m.labels)
    note = res.note_path.read_text()
    assert "4 parallel path" in note


def test_cp_d_batch_plan_and_dry_run(tmp_path):
    from benchmarks import benchmark_set as BS
    from benchmarks.femm import batch as B
    js = B.jobs(BS.select("cp-d"), ("noload", "mtpa"), runs=tmp_path, mtpa_positions=3)
    assert [(b.key, st, n) for b, st, _, _, n in js] == [("ref_h_hairpin", "noload", 24),
                                                          ("ref_h_hairpin", "mtpa", 27)]


@pytest.mark.slow
def test_cp_d_dry_run_through_the_harness(tmp_path):
    from benchmarks.femm import batch as B
    assert B.main(["run", "--set", "cp-d", "--stages", "mtpa", "--mtpa-positions", "3", "--dry-run",
                   "--runs", str(tmp_path)]) == 0
    assert (tmp_path / "ref_h_hairpin" / "mtpa.csv").exists()


# ---- benchmarks and template -------------------------------------------------------------------------------------

def test_hairpin_benchmarks(ref_h):
    from benchmarks import benchmark_set as BS
    for key, d in (("ref_h_hairpin", ref_h),):
        b = BS.get(key)
        assert b.slot == "bar" == d.stator.slot_type
        assert not [i for i in check(d) if i.level == "error"], key
        assert BS.winding_kind(d) == b.winding and d.rotor.topology == b.topology
    public = [b for b in BS.BENCHMARKS if b not in BS.PRIVATE_BENCHMARKS]
    assert sum(b.slot == "bar" for b in public) == 2 and BS.coverage()["ok"]                # Ref-H, Ref-W (WP35)
    w = derived(ref_h).winding
    assert (ref_h.winding.hairpin_layers, ref_h.winding.a, ref_h.winding.Nph) == (6, 4, 24)
    assert w.bars.n_bars == 12 and "made-up" in ref_h.name


@pytest.mark.slow
def test_hairpin_benchmarks_pass_the_mec_checks():
    from benchmarks import benchmark_set as BS
    from benchmarks import mec_checks
    for key in ("ref_h_hairpin",):
        r = mec_checks.check_design(BS.load(key))
        assert all(ok for _, ok, _ in r["tests"]), (key, r["tests"])
