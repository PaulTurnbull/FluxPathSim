"""WP21: Qt-free view-model (forms from metadata, units, validation, derived values, overrides, documents,
run state machine, main view-model)."""

import json
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from fluxpathsim.model import (
    BarRotor,
    MotorDesign,
    Materials,
    OperatingSpec,
    Overrides,
    Stator,
    VRotor,
    Winding,
    field_info,
)
from fluxpathsim_gui import units as U
from fluxpathsim_gui.document import (
    TEMPLATE_DIR,
    TEMPLATES,
    DesignDocument,
    DocumentError,
    parse_text,
)
from fluxpathsim_gui.forms import (
    ALSO_SHOWN,
    AUTO_FIELDS,
    OVERRIDE_TABS,
    REGION_FIELDS,
    all_specs,
    build_tabs,
    tab_of,
)
from fluxpathsim_gui.run import (
    JobOutcome,
    RunController,
    RunSettings,
    RunState,
    run_fingerprint,
)
from fluxpathsim_gui.viewmodel import MainViewModel

pytestmark = pytest.mark.gui

ROOT = Path(__file__).resolve().parents[1]


def _recorder(vm, *events):
    log = []
    for e in events:
        vm.on(e, lambda e=e, **kw: log.append((e, kw)))
    return log


# ---------------------------------------------------------------------------
# No Qt anywhere in the view-model
# ---------------------------------------------------------------------------

def test_import_does_not_load_qt_or_pyplot():
    code = ("import sys, fluxpathsim_gui, fluxpathsim_gui.viewmodel; vm = fluxpathsim_gui.MainViewModel(); vm.geometry(); "
            "bad = [m for m in sys.modules if m.split('.')[0] in ('PySide6', 'PyQt5', 'PyQt6', 'shiboken6') "
            "or m == 'matplotlib.pyplot']; print(bad); sys.exit(1 if bad else 0)")
    r = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


# ---------------------------------------------------------------------------
# Forms from metadata
# ---------------------------------------------------------------------------

@pytest.mark.parametrize("topology", ["I", "V"])
def test_every_input_is_on_exactly_one_tab(topology):
    tabs = build_tabs(topology)
    paths = [p for k, t in tabs.items() for p in t.paths() if ALSO_SHOWN.get(p) != k]   # second showings aside
    assert len(paths) == len(set(paths))
    rcls = BarRotor if topology == "I" else VRotor
    expected = {f"rotor.{n}" for n in field_info(rcls)} | {"rotor.topology", "rotor.Dr_mm"}   # Dr: window-only (D129)
    for g, cls in (("stator", Stator), ("winding", Winding), ("materials", Materials), ("operating", OperatingSpec),
                   ("overrides", Overrides)):
        expected |= {f"{g}.{n}" for n in field_info(cls)}
    assert set(paths) == expected
    assert list(tabs) == ["rotor", "stator", "winding", "materials", "operating"]      # rotor first (D92)


@pytest.mark.parametrize("topology", ["I", "V"])
def test_pole_count_is_on_the_rotor_tab(topology):
    """D92 (Paul): the pole count sits on the rotor tab, right after the topology, so the cross-section draws
    correctly before the winding tab is visited; it is still stored in the design's winding group."""
    tabs = build_tabs(topology)
    assert [f.path for f in tabs["rotor"].fields[:2]] == ["rotor.topology", "winding.poles"]
    assert "winding.poles" not in [f.path for f in tabs["winding"].fields]
    assert tab_of("winding.poles") == "rotor" and tab_of("winding.Nph") == "winding"


def test_field_specs_carry_metadata_and_kinds():
    s = all_specs("V")
    f = s["stator.g_mm"]
    assert (f.symbol, f.unit, f.kind, f.required, f.typical) == ("g", "mm", "float", True, (0.3, 1.0))
    assert f.bounds == {"gt": 0}
    assert s["stator.Q"].kind == "int"
    assert s["rotor.alpha_deg"].bounds == {"gt": 60, "le": 180}
    assert s["winding.layers"].kind == "choice" and [v for v, _ in s["winding.layers"].choices] == [1, 2]
    assert s["materials.steel"].kind == "choice" and ("M19-29G", "M19-29G") in s["materials.steel"].choices
    assert "N28EH" in [v for v, _ in s["materials.magnet"].choices]
    assert s["operating.speeds_rpm"].kind == "float_list" and s["operating.speeds_rpm"].optional
    assert s["operating.control"].choice_label("fixed").startswith("Fixed")
    assert s["name"].kind == "text" and s["name"].required
    assert "typical 0.3 to 1 mm" == f.range_text()


def test_auto_fields_and_override_placement():
    s = all_specs("V")
    vv = all_specs("VV")                                # double-V inner-layer bridge / fill (WP34)
    for p in AUTO_FIELDS:
        f = s[p] if p in s else vv[p]
        assert f.auto and f.optional
    assert not s["operating.fixed_I_A"].auto            # optional, but not a derived default
    tabs = build_tabs("V")
    for p, t in OVERRIDE_TABS.items():
        assert p in [f.path for f in tabs[t].overrides()]
        assert tab_of(p) == t
    assert tab_of("stator.L_mm") == "stator" and tab_of("name") is None


def test_region_map_points_at_real_fields():
    s = all_specs("V")
    for path in REGION_FIELDS.values():
        assert path in s


# ---------------------------------------------------------------------------
# Units and parsing
# ---------------------------------------------------------------------------

def test_units_round_trip_and_labels():
    assert U.display_unit("mm", "in") == "in" and U.display_unit("mm2", "in") == "in2"
    assert U.display_unit("A peak", "in") == "A rms" and U.factor("A peak") == pytest.approx(2 ** 0.5)   # D69
    assert U.to_display(25.4, "mm", "in") == pytest.approx(1.0)
    assert U.from_display(2.0, "mm", "in") == pytest.approx(50.8)
    assert U.to_display(645.16, "mm2", "in") == pytest.approx(1.0)
    assert U.to_display(3.0, "V", "in") == 3.0
    assert U.fmt_number(269.24) == "269.24" and U.fmt_number(0.0) == "0" and U.fmt_number(None) == ""
    assert U.fmt_derived(1234.567) == "1235" and U.fmt_derived(0.46623) == "0.4662"
    assert U.fmt_derived(1e-5) == "1.000e-05" and U.fmt_derived(None) == "-" and U.fmt_derived("x") == "x"


def test_parse_text_rules():
    s = all_specs("V")
    assert parse_text(s["stator.g_mm"], " 0.75 ") == 0.75
    assert parse_text(s["stator.g_mm"], "0.03", "in") == pytest.approx(0.762)
    with pytest.raises(ValueError, match="Required"):
        parse_text(s["stator.g_mm"], "")
    assert parse_text(s["stator.wt_mm"], "") is None                 # optional
    with pytest.raises(ValueError, match="Enter a number"):
        parse_text(s["stator.g_mm"], "abc")
    with pytest.raises(ValueError, match="greater than 0"):
        parse_text(s["stator.g_mm"], "-1")
    with pytest.raises(ValueError, match="whole number"):
        parse_text(s["stator.Q"], "48.5")
    assert parse_text(s["stator.Q"], "48.0") == 48
    with pytest.raises(ValueError, match="at most 180"):
        parse_text(s["rotor.alpha_deg"], "190")
    with pytest.raises(ValueError, match="less than 1"):
        parse_text(s["winding.kfill"], "1.2")
    assert parse_text(s["operating.speeds_rpm"], "0, 1000; 2000 3000") == [0, 1000, 2000, 3000]
    with pytest.raises(ValueError):
        parse_text(s["operating.speeds_rpm"], "1000, fast")
    assert parse_text(s["winding.layers"], "2 (double layer)") == 2
    assert parse_text(s["materials.steel"], "M19-29G") == "M19-29G"
    with pytest.raises(ValueError, match="Choose one of"):
        parse_text(s["materials.steel"], "Unobtainium")
    with pytest.raises(ValueError, match="nan|finite|number"):
        parse_text(s["stator.g_mm"], "nan")


# ---------------------------------------------------------------------------
# Document: templates, editing, validation
# ---------------------------------------------------------------------------

def test_templates_match_benchmark_designs():
    for key, (_, fname) in TEMPLATES.items():
        a = json.loads((TEMPLATE_DIR / fname).read_text())
        b = json.loads((ROOT / "benchmarks" / fname).read_text())
        assert a == b, f"template {fname} out of step with benchmarks/"
        doc = DesignDocument.from_template(key)
        assert doc.can_run and not doc.dirty and doc.path is None


def test_edit_marks_dirty_and_back_is_clean():
    doc = DesignDocument.from_template("industrial")
    old = doc.text("stator.L_mm")
    doc.set_text("stator.L_mm", "55")
    assert doc.dirty and doc.value("stator.L_mm") == 55.0
    doc.set_text("stator.L_mm", old)
    assert not doc.dirty


def test_entry_error_keeps_text_and_last_good_value():
    doc = DesignDocument.from_template("traction")
    st = doc.set_text("stator.L_mm", "8x")
    assert st.error == "Enter a number." and st.text == "8x" and st.level == "error"
    assert doc.design is None and doc.preview is not None and not doc.can_run
    assert doc.value("stator.L_mm") == 83.56 and doc.dirty
    assert doc.tab_level("stator") == "error" and doc.tab_level("rotor") == "ok"
    doc.set_text("stator.L_mm", "83.56")
    assert doc.can_run and not doc.dirty


def test_design_issue_attaches_to_field_and_blocks_run():
    doc = DesignDocument.from_template("traction")
    st = doc.set_text("stator.Dsi_mm", "300")
    assert "smaller than outer diameter" in st.error
    assert doc.design is not None and not doc.can_run             # constructible, but inconsistent (D8)
    assert doc.validation.n_errors == 1
    lvl, where, msg = doc.messages()[0]
    assert lvl == "error" and where == "Stator bore diameter (Stator)"


def test_warning_does_not_block_run():
    doc = DesignDocument.from_template("traction")
    doc.set_text("materials.Tm_C", "250")
    st = doc.field_state("materials.Tm_C")
    assert st.level == "warning" and "maximum working temperature" in st.warnings[0]
    assert doc.can_run and doc.validation.n_warnings >= 1


def test_blank_document_lists_required_inputs():
    doc = DesignDocument.new_blank()
    assert not doc.dirty and doc.preview is None and not doc.can_run
    errs = doc.validation.entry_errors
    for p in ("stator.Dso_mm", "stator.Q", "rotor.alpha_deg", "winding.poles", "operating.Imax_A"):
        assert errs[p] == "Required."
    assert "stator.wt_mm" not in errs and "materials.steel" not in errs
    assert doc.derived_rows("stator") == [] and doc.text("stator.wt_mm") == ""


def test_blank_document_filled_in_becomes_runnable():
    doc = DesignDocument.new_blank()
    ref = json.loads((ROOT / "benchmarks" / "ref_v_prius2004.ipm.json").read_text())
    for g in ("stator", "rotor", "winding", "operating"):
        for k, v in ref[g].items():
            if v is None or k == "topology":
                continue
            p = f"{g}.{k}"
            if all_specs("V")[p].kind == "choice":
                doc.set_value(p, v)
            else:
                doc.set_text(p, U.fmt_number(v))
    doc.set_value("materials.magnet", "N28EH")
    assert doc.can_run, doc.messages()


def test_topology_switch_keeps_shared_and_restores_v_values():
    doc = DesignDocument.from_template("traction")
    doc.set_text("rotor.alpha_deg", "150")
    doc.set_topology("I")
    assert doc.topology == "I" and doc.value("rotor.alpha_deg") is None
    assert doc.value("rotor.lm_mm") == 6.5 and "rotor.alpha_deg" not in doc.specs()
    doc.set_topology("V")
    assert doc.value("rotor.alpha_deg") == 150.0 and doc.value("rotor.tc_mm") == 0.0
    doc2 = DesignDocument.from_template("industrial")       # a bar rotor: V gets the starting values
    doc2.set_value("rotor.topology", "V")
    assert doc2.value("rotor.alpha_deg") == 140.0 and doc2.preview is not None
    with pytest.raises(ValueError):
        doc2.set_topology("W")


def test_auto_fields_show_derived_and_switch_to_manual():
    doc = DesignDocument.from_template("industrial")
    assert doc.is_auto("overrides.Rs_ohm") is True
    rs = doc.auto_value("overrides.Rs_ohm")
    assert rs == pytest.approx(doc.derived.winding.Rs_ohm)
    assert doc.text("overrides.Rs_ohm") == U.fmt_number(round(rs, 4 - 1 - int(__import__("math").floor(
        __import__("math").log10(rs)))))
    doc.set_auto("overrides.Rs_ohm", False)                  # override: starts from the derived value
    assert doc.is_auto("overrides.Rs_ohm") is False and doc.value("overrides.Rs_ohm") == pytest.approx(rs, rel=1e-3)
    doc.set_text("overrides.Rs_ohm", "0.2")
    assert doc.derived.winding.Rs_ohm == pytest.approx(0.2)
    assert doc.auto_value("overrides.Rs_ohm") == pytest.approx(rs)       # derived default still shown
    doc.set_auto("overrides.Rs_ohm", True)
    assert doc.value("overrides.Rs_ohm") is None and doc.derived.winding.Rs_ohm == pytest.approx(rs)
    # an input-valued auto field: wt is entered in Ref-I; auto shows the S3 default
    assert doc.is_auto("stator.wt_mm") is False
    doc.set_auto("stator.wt_mm", True)
    assert doc.value("stator.wt_mm") is None and doc.derived.wt_source == "default"
    with pytest.raises(KeyError):
        doc.set_auto("stator.L_mm", True)


@pytest.mark.parametrize("path", AUTO_FIELDS)
def test_every_auto_field_has_a_derived_value(path):
    from fluxpathsim_gui.forms import BAR_ONLY, ROUND_WIRE_ONLY
    for key in TEMPLATES:
        doc = DesignDocument.from_template(key)
        if path in BAR_ONLY:                                   # bar-slot inputs (D108): checked on a bar design
            doc.set_value("stator.slot_type", "bar")
        elif path in ROUND_WIRE_ONLY:                          # round-wire inputs on a round-wire design (Ref-H, WP33)
            doc.set_value("stator.slot_type", "round_wire")
        if path.startswith("rotor.") and path not in doc.specs():   # an input the template's rotor lacks (WP36)
            continue
        v = doc.auto_value(path)
        assert v is not None and v > 0, (key, path)


def test_manual_without_derived_value_asks_for_entry():
    doc = DesignDocument.from_template("industrial")
    doc.set_text("rotor.magnet_fill", "0")                   # SynRM: no S3 default for wt / hy
    doc.set_auto("stator.hy_mm", True)
    assert doc.auto_value("stator.hy_mm") is None
    assert "Enter a value" in doc.field_state("stator.hy_mm").error
    doc.set_auto("stator.hy_mm", False)
    assert "Enter a value" in doc.field_state("stator.hy_mm").error
    doc.set_text("stator.hy_mm", "6")
    assert doc.field_state("stator.hy_mm").error == "" and doc.can_run


def test_enabled_rules_for_operating_inputs():
    doc = DesignDocument.from_template("traction")
    assert not doc.enabled("operating.fixed_I_A") and doc.enabled("operating.speed_points")
    doc.set_value("operating.control", "fixed")
    assert doc.enabled("operating.fixed_I_A") and doc.enabled("operating.fixed_gamma_deg")
    assert "current and a current angle" in doc.field_state("operating.control").error
    doc.set_text("operating.fixed_I_A", "300")
    doc.set_text("operating.fixed_gamma_deg", "45")
    assert doc.can_run
    doc.set_text("operating.speeds_rpm", "1000, 3000")
    assert not doc.enabled("operating.speed_points")
    assert doc.text("operating.speeds_rpm") == "1000, 3000"


def test_unit_toggle_never_changes_stored_values():
    doc = DesignDocument.from_template("traction")
    before = doc.data()
    t_in = doc.text("stator.g_mm", "in")
    assert float(t_in) == pytest.approx(0.75 / 25.4, rel=1e-4)
    assert doc.field_state("stator.g_mm", "in").unit == "in"
    assert doc.data() == before and not doc.dirty
    doc.set_text("stator.L_mm", "4", "in")
    assert doc.value("stator.L_mm") == pytest.approx(101.6)
    assert doc.text("stator.Q", "in") == "48"


def test_derived_rows_every_tab():
    doc = DesignDocument.from_template("traction")
    rows = {t: {r.label: r for r in doc.derived_rows(t)} for t in ("stator", "rotor", "winding", "materials",
                                                                   "operating")}
    assert rows["stator"]["Rotor diameter Dr"].value == pytest.approx(161.93 - 1.5)
    assert rows["rotor"]["Magnet width per piece"].value == pytest.approx(18.9)
    assert rows["winding"]["Wire"].value == "4 x AWG 14"
    assert rows["materials"]["Phase resistance at Tw"].value == pytest.approx(86.67, abs=0.01)
    assert rows["operating"]["Max phase voltage Vmax (peak)"].value == pytest.approx(0.95 * 500 / 3 ** 0.5)
    with pytest.raises(KeyError):
        doc.derived_rows("nope")


def test_save_open_round_trip(tmp_path):
    doc = DesignDocument.from_template("industrial")
    with pytest.raises(DocumentError, match="Save As"):
        doc.save()
    doc.set_text("stator.L_mm", "42")
    p = doc.save(tmp_path / "pump")
    assert p.name == "pump.ipm.json" and not doc.dirty and doc.file_name == "pump"
    doc2 = DesignDocument.open(p)
    assert doc2.data() == doc.data() and not doc2.dirty and doc2.path == p
    doc2.set_text("stator.L_mm", "4x")
    with pytest.raises(DocumentError, match="Fix the highlighted"):
        doc2.save()
    doc3 = DesignDocument.from_template("traction")
    doc3.set_text("stator.Dsi_mm", "300")                    # design issue: still saveable (D8)
    assert doc3.save(tmp_path / "bad.ipm.json").exists()


def test_open_reports_bad_files(tmp_path):
    with pytest.raises(DocumentError, match="not found"):
        DesignDocument.open(tmp_path / "none.ipm.json")
    (tmp_path / "a.ipm.json").write_text("{not json")
    with pytest.raises(DocumentError, match="not a valid design file"):
        DesignDocument.open(tmp_path / "a.ipm.json")
    data = json.loads((TEMPLATE_DIR / "ref_i_oilpump.ipm.json").read_text())
    data["stator"]["g_mm"] = -1
    (tmp_path / "b.ipm.json").write_text(json.dumps(data))
    with pytest.raises(DocumentError, match="stator.g_mm"):
        DesignDocument.open(tmp_path / "b.ipm.json")
    data["stator"]["g_mm"] = 0.5
    data["format_version"] = 99
    (tmp_path / "c.ipm.json").write_text(json.dumps(data))
    with pytest.raises(DocumentError, match="newer"):
        DesignDocument.open(tmp_path / "c.ipm.json")


def test_unknown_path_is_rejected():
    doc = DesignDocument.from_template("traction")
    with pytest.raises(KeyError):
        doc.set_text("stator.nope", "1")


def test_edit_is_fast_enough_for_live_geometry():
    doc = DesignDocument.from_template("traction")
    t = time.perf_counter()
    for v in ("6.4", "6.5", "6.6", "6.5"):
        doc.set_text("rotor.lm_mm", v)
    assert (time.perf_counter() - t) / 4 < 0.25           # about 40 ms measured; geometry redraw ~60 ms more


# ---------------------------------------------------------------------------
# Run state machine
# ---------------------------------------------------------------------------

class FakeEngine:
    """Stands in for api.run: reports progress, honours cancel, can fail."""

    def __init__(self, total=10, fail=False, gate: threading.Event | None = None):
        self.total, self.fail, self.gate, self.calls = total, fail, gate, 0

    def __call__(self, design, options, progress=None):
        from fluxpathsim.fluxmap import FluxMapCancelled
        self.calls += 1
        for k in range(1, self.total + 1):
            if self.gate is not None and k == self.total // 2:
                self.gate.wait(5)
            if progress is not None and progress(k, self.total) is False:
                raise FluxMapCancelled("cancelled")
        if self.fail:
            raise RuntimeError("solver blew up")
        return {"design": design.name, "options": options}


def test_run_settings_check_and_options():
    s = RunSettings()
    assert s.check() == [] and s.map_settings().n_theta == 5 and s.map_settings().n_id == 21
    assert "odd" in RunSettings(n_theta=4).check()[0]
    assert RunSettings(grid_points=12).check()
    o = RunSettings(efficiency_map=True, grid_points=15).options()
    assert o.efficiency_map and o.map_settings.n_iq == 15


def test_state_machine_done_and_stale():
    doc = DesignDocument.from_template("industrial")
    rc = RunController(FakeEngine())
    assert rc.state is RunState.IDLE and rc.can_start(doc) and not rc.stale(doc, RunSettings())
    job = rc.start(doc, RunSettings())
    assert rc.state is RunState.RUNNING and rc.busy and not rc.can_start(doc)
    with pytest.raises(RuntimeError):
        rc.start(doc, RunSettings())
    seen = []
    out = job.execute(lambda d, t: seen.append(rc.report_progress(job.job_id, d, t)))
    assert out.status == "done" and all(seen) and rc.progress == (10, 10)
    assert rc.finish(job.job_id, out) and rc.state is RunState.DONE and rc.last_run_s is not None
    assert rc.results["design"] == doc.design.name and not rc.stale(doc, RunSettings())
    doc.set_text("operating.Vdc_V", "60")
    assert rc.stale(doc, RunSettings())
    doc.set_text("operating.Vdc_V", "48")
    assert not rc.stale(doc, RunSettings()) and rc.stale(doc, RunSettings(n_theta=3))
    doc.set_text("stator.L_mm", "x")
    assert rc.stale(doc, RunSettings())


def test_state_machine_cancel_and_fail_and_outdated_jobs():
    doc = DesignDocument.from_template("industrial")
    rc = RunController(FakeEngine())
    job = rc.start(doc, RunSettings())
    assert rc.cancel() and rc.state is RunState.CANCELLING and not rc.cancel()
    out = job.execute()
    assert out.status == "cancelled"
    assert not rc.finish(job.job_id + 7, out)                 # someone else's job: ignored
    assert rc.finish(job.job_id, out) and rc.state is RunState.CANCELLED and rc.results is None
    rc2 = RunController(FakeEngine(fail=True))
    job2 = rc2.start(doc, RunSettings())
    out2 = job2.execute()
    assert out2.status == "failed" and "solver blew up" in out2.error and "Traceback" in out2.detail
    rc2.finish(job2.job_id, out2)
    assert rc2.state is RunState.FAILED and rc2.error.startswith("RuntimeError")
    assert not rc2.report_progress(job2.job_id, 1, 2)       # finished: late progress ignored
    rc2.clear_results()
    assert rc2.state is RunState.IDLE and rc2.results is None


def test_cannot_start_with_errors_or_bad_settings():
    doc = DesignDocument.from_template("industrial")
    rc = RunController(FakeEngine())
    with pytest.raises(ValueError, match="odd"):
        rc.start(doc, RunSettings(n_theta=2))
    assert rc.state is RunState.IDLE
    doc.set_text("stator.Dsi_mm", "999")
    assert not rc.can_start(doc)
    with pytest.raises(RuntimeError, match="errors"):
        rc.start(doc, RunSettings())


def test_job_runs_on_a_worker_thread_and_cancels():
    doc = DesignDocument.from_template("industrial")
    gate = threading.Event()
    rc = RunController(FakeEngine(total=100, gate=gate))
    job = rc.start(doc, RunSettings())
    box = {}
    th = threading.Thread(target=lambda: box.setdefault("out", job.execute()))
    th.start()
    rc.cancel()                                                # GUI thread
    gate.set()
    th.join(5)
    assert box["out"].status == "cancelled"
    rc.finish(job.job_id, box["out"])
    assert rc.state is RunState.CANCELLED


def test_job_copies_the_design():
    doc = DesignDocument.from_template("industrial")
    rc = RunController(FakeEngine())
    job = rc.start(doc, RunSettings())
    doc.set_text("stator.L_mm", "99")
    assert job.design.stator.L_mm != 99 and job.fingerprint == run_fingerprint(job.design, RunSettings())


def test_phase_text_and_fraction():
    doc = DesignDocument.from_template("industrial")
    rc = RunController(FakeEngine())
    job = rc.start(doc, RunSettings())
    assert rc.phase_text() == "Starting..." and rc.fraction() is None
    rc.report_progress(job.job_id, 5, 10)
    assert rc.phase_text() == "Flux maps 5 / 10 solves" and rc.fraction() == 0.5
    rc.report_progress(job.job_id, 10, 10)
    assert "Envelope" in rc.phase_text() and rc.fraction() is None
    rc.cancel()
    assert rc.phase_text() == "Cancelling..."


# ---------------------------------------------------------------------------
# Main view-model
# ---------------------------------------------------------------------------

def test_vm_starts_with_traction_template_clean():
    vm = MainViewModel()
    assert vm.title() == "Ref-V: 2004 Toyota Prius traction motor - FluxPathSim"
    assert not vm.unsaved_changes and vm.needs_save_as and vm.can_run
    assert [k for k, _ in vm.templates()] == ["traction", "industrial", "hairpin", "double_v", "spm_servo"]
    st = vm.status()
    assert st.validity == "Valid" and st.n_errors == 0 and not st.stale


def test_vm_edit_emits_events_and_updates_title():
    vm = MainViewModel()
    log = _recorder(vm, "fields", "validation", "derived", "geometry", "status", "title", "run_state")
    vm.set_text("stator.L_mm", "90")
    assert {e for e, _ in log} == {"fields", "validation", "derived", "geometry", "status", "title", "run_state"}
    assert vm.title().endswith(" * - FluxPathSim")
    vm.set_text("name", "My motor")
    assert vm.title().startswith("My motor *")


def test_vm_error_disables_run_and_geometry_keeps_last_valid():
    vm = MainViewModel()
    msgs = _recorder(vm, "message")
    vm.set_text("stator.g_mm", "")
    assert not vm.can_run and vm.status().validity == "1 error"
    g = vm.geometry()
    assert g.design is not None and not g.up_to_date and "last valid" in g.note
    assert vm.start_run() is None and msgs[-1][1]["level"] == "warning"


def test_vm_units_event_and_texts():
    vm = MainViewModel()
    log = _recorder(vm, "units", "fields", "derived")
    vm.set_length_unit("in")
    assert [e for e, _ in log] == ["units", "fields", "derived"]
    assert vm.field("stator.Dso_mm").text == "10.6" and vm.field("stator.Dso_mm").unit == "in"
    assert vm.derived_rows("stator")[0][2] == "in"
    assert "in" in vm.tooltip("stator.g_mm") and "Typical" in vm.tooltip("stator.g_mm")
    vm.set_length_unit("in")                     # no change, no events
    assert len(log) == 3
    with pytest.raises(ValueError):
        vm.set_length_unit("furlong")


def test_vm_topology_switch_rebuilds_rotor_tab():
    vm = MainViewModel()
    log = _recorder(vm, "tabs")
    vm.choose("rotor.topology", "Bar (I)")
    assert log and "rotor.alpha_deg" not in vm.tabs()["rotor"].paths()
    with pytest.raises(ValueError):
        vm.choose("rotor.topology", "Delta")


def test_vm_override_checkbox():
    vm = MainViewModel()
    assert vm.field("overrides.carter").auto is True
    vm.set_override("overrides.carter", True)
    assert vm.field("overrides.carter").auto is False and vm.doc.value("overrides.carter") > 1
    vm.set_override("overrides.carter", False)
    assert vm.field("overrides.carter").auto is True
    assert "Override" in vm.tooltip("overrides.carter")


def test_vm_select_region_from_geometry():
    vm = MainViewModel()
    log = _recorder(vm, "select")
    assert vm.select_region("rotor.bridge[2][1]") == "rotor.tb_mm"
    assert log[-1][1] == {"path": "rotor.tb_mm", "tab": "rotor"}
    assert vm.select_region("stator.tooth_body[3]") == "stator.wt_mm"
    assert vm.select_region("rotor.center_post[0]") == "rotor.tc_mm"
    vm.set_topology("I")
    assert vm.select_region("rotor.center_post[0]") is None          # no post on a bar rotor
    assert vm.select_region("rotor.unknown") is None


def test_vm_geometry_options():
    vm = MainViewModel()
    vm.set_geometry_view("full")
    assert vm.geometry().view == "full"
    assert vm.geometry_colours_available() == ["material", "regions"]
    vm.set_geometry_colour("B_noload")                                # no results yet
    g = vm.geometry()
    assert g.color_by == "material" and g.B is None and "up-to-date run" in g.note
    with pytest.raises(ValueError):
        vm.set_geometry_view("exploded")


def test_vm_open_save_and_new(tmp_path):
    vm = MainViewModel()
    msgs = _recorder(vm, "message")
    assert vm.open(tmp_path / "missing.ipm.json") is False and msgs[-1][1]["level"] == "error"
    vm.set_text("stator.L_mm", "x")
    assert vm.save(tmp_path / "x") is None and "Fix" in msgs[-1][1]["text"]
    vm.set_text("stator.L_mm", "80")
    p = vm.save(tmp_path / "prius")
    assert p.exists() and not vm.unsaved_changes and vm.title() == "prius - FluxPathSim"
    log = _recorder(vm, "document", "results")
    vm.new_blank()
    assert vm.title() == "Untitled - FluxPathSim" and not vm.can_run and {e for e, _ in log} == {"document", "results"}
    assert vm.open(p) and vm.doc.value("stator.L_mm") == 80.0
    vm.new_from_template("industrial")
    assert vm.doc.topology == "I"


def test_vm_run_settings():
    vm = MainViewModel()
    vm.set_run_setting("n_theta", 3)
    vm.set_run_setting("efficiency_map", True)
    assert vm.run_settings.n_theta == 3 and vm.run_settings.efficiency_map
    with pytest.raises(ValueError):
        vm.set_run_setting("n_theta", 4)
    with pytest.raises(ValueError):
        vm.set_run_setting("grid_points", 20)
    assert vm.run_setting_choices()["n_theta"] == (1, 3, 5, 7)


def test_vm_run_with_fake_engine_events_and_throttled_progress():
    vm = MainViewModel(run_fn=FakeEngine(total=2205))
    log = _recorder(vm, "run_state", "progress", "results", "message")
    out = vm.run_blocking()
    assert out.status == "done" and vm.run.state is RunState.DONE
    n_prog = sum(e == "progress" for e, _ in log)
    assert 90 <= n_prog <= 110                       # about one per percent, not 2205
    assert ("results", {}) in log
    vm2 = MainViewModel(run_fn=FakeEngine(fail=True))
    log2 = _recorder(vm2, "message")
    vm2.run_blocking()
    assert vm2.run.state is RunState.FAILED and "Run failed" in log2[-1][1]["text"]
    assert vm2.status().run == "Run failed"


def test_vm_cancel_flow():
    gate = threading.Event()
    vm = MainViewModel(run_fn=FakeEngine(total=50, gate=gate))
    log = _recorder(vm, "message", "run_state")
    job = vm.start_run()
    assert vm.can_cancel and not vm.can_run and vm.start_run() is None
    box = {}
    th = threading.Thread(target=lambda: box.setdefault("o", job.execute()))
    th.start()
    vm.cancel_run()
    assert vm.status().run == "Cancelling..."
    gate.set()
    th.join(5)
    vm.job_finished(job.job_id, box["o"])
    assert vm.run.state is RunState.CANCELLED and vm.can_run
    assert ("message", {"level": "info", "text": "Run cancelled."}) in log


def test_vm_new_document_drops_running_job():
    vm = MainViewModel(run_fn=FakeEngine())
    job = vm.start_run()
    vm.new_from_template("industrial")
    assert job.cancelled and vm.run.state is RunState.IDLE
    vm.job_finished(job.job_id, JobOutcome("done", results={"x": 1}))   # late outcome: ignored
    assert vm.results is None


# ---------------------------------------------------------------------------
# Integration with the real engine (Ref-I, coarse map)
# ---------------------------------------------------------------------------

@pytest.mark.slow
def test_vm_real_run_ref_i():
    from fluxpathsim.fluxmap import default_cache
    vm = MainViewModel()
    vm.new_from_template("industrial")
    vm.set_run_setting("grid_points", 11)
    vm.set_run_setting("n_theta", 3)
    default_cache().clear()
    assert vm.status().cache == "Flux maps to compute"
    out = vm.run_blocking()
    assert out.status == "done", out.error
    st = vm.status()
    assert st.cache == "Flux maps cached" and st.last_run.startswith("Last run") and not st.stale
    rows = {}
    for r in vm.summary_rows():                                   # first occurrence: the rated point section
        rows.setdefault(r[0], r)
    assert float(rows["Shaft torque"][1]) == pytest.approx(3.78, rel=0.05)                   # D89
    rms, pk = (float(x) for x in rows["Current rms / peak"][1].split(" / "))
    assert pk == pytest.approx(45.0) and rms == pytest.approx(45.0 / 2 ** 0.5, rel=1e-3)
    assert float(rows["psi_m"][1]) == pytest.approx(16.3, rel=0.05)
    flags = vm.flag_rows()
    assert flags[0][0] == "amber" and any(f[1] == "back emf" for f in flags)
    assert vm.geometry_colours_available()[-2:] == ["B_noload", "B_rated"]
    vm.set_geometry_colour("B_rated")
    g = vm.geometry()
    assert g.B and max(g.B.values()) > 1.0 and g.color_by == "material"
    # operating-only edit: stale, flux maps reused, re-run faster
    vm.set_text("operating.Vdc_V", "60")
    assert vm.stale and vm.status().cache == "Flux maps cached" and vm.geometry().B is None
    t = time.perf_counter()
    assert vm.run_blocking().status == "done"
    assert time.perf_counter() - t < out.elapsed_s and not vm.stale


def test_vm_flag_rows_green_when_no_warnings():
    class R:
        flags, issues = [], []
    vm = MainViewModel()
    vm.run.results = R()
    assert vm.flag_rows() == [("green", "design checks", "No design warnings.")]


def test_committing_unchanged_text_never_rounds_a_value():
    doc = DesignDocument.from_template("traction")
    shown = doc.text("stator.g_mm", "in")
    assert shown == "0.029528"                                   # 5 significant figures in inches
    doc.set_text("stator.g_mm", shown, "in")                    # focus-out commit of an untouched field
    assert doc.value("stator.g_mm") == 0.75 and not doc.dirty
    doc.set_text("stator.g_mm", "0.0295", "in")                 # a real edit is converted
    assert doc.value("stator.g_mm") == pytest.approx(0.7493)


def test_currents_shown_and_entered_as_rms():
    """Paul, CP9 (D69): the window shows the AC current as rms; the design keeps peak (D12)."""
    doc = DesignDocument.from_template("traction")
    st = doc.field_state("operating.Imax_A")
    assert st.text == "250" and st.unit == "A rms"                     # 353.55 A peak
    assert all_specs("V")["operating.Imax_A"].label == "Max phase current (rms)"
    doc.set_text("operating.Imax_A", "250")                             # untouched commit: value kept exactly
    assert doc.value("operating.Imax_A") == 353.55 and not doc.dirty
    doc.set_text("operating.Imax_A", "200")
    assert doc.value("operating.Imax_A") == pytest.approx(200 * 2 ** 0.5)
    doc.set_value("operating.control", "fixed")
    doc.set_text("operating.fixed_I_A", "100")
    assert doc.value("operating.fixed_I_A") == pytest.approx(141.421, rel=1e-5)
    assert doc.field_state("operating.fixed_I_A").unit == "A rms"
    rows = {r.label: r for r in doc.derived_rows("operating")}
    assert rows["Max phase current (peak)"].value == pytest.approx(200 * 2 ** 0.5)


def test_renamed_design_is_not_saved_over_its_old_file(tmp_path):
    """Paul (WP25): a second Save overwrote the first file even after the design was renamed and changed. A renamed
    design is a new design: Save asks for a file name, offering the new name."""
    vm = MainViewModel()
    first = vm.save(tmp_path / "Servo Motor A")
    assert not vm.needs_save_as and vm.suggested_file_name() == "Servo Motor A"
    vm.set_text("stator.L_mm", "20")                     # an ordinary edit: Save writes the same file
    assert not vm.needs_save_as and vm.save() == first
    vm.set_text("name", "Pump Motor B")
    vm.set_text("stator.L_mm", "28")
    assert vm.needs_save_as and vm.suggested_file_name() == "Pump Motor B"
    second = vm.save(tmp_path / f"{vm.suggested_file_name()}.ipm.json")
    assert second != first and not vm.needs_save_as
    assert MotorDesign.load(first).stator.L_mm == 20.0 and MotorDesign.load(second).stator.L_mm == 28.0
    assert MotorDesign.load(first).name != MotorDesign.load(second).name
    vm.set_text("name", "Servo Motor A x")        # renaming back and forth follows the file now open
    assert vm.needs_save_as
