"""D128 (Paul, 2026-11-21): getting a design to draw.

The inputs that decide whether the cross-section can be drawn come first on the Rotor and Stator tabs (the bore and
gap are also on the Rotor tab), and an error that stops part of the drawing names every input that can fix it: the
field the error is on is shown in red as before, the other inputs get a dashed border and a marker, their tabs an
information badge, and the geometry pane lists the problem with links to those inputs.
"""

from __future__ import annotations

import importlib
import random
import sys

import pytest

from fluxpathsim._issues import Issue
from fluxpathsim.geometry.rotor import check_rotor
from fluxpathsim.model import derived, rotor_geometry_inputs
from fluxpathsim_gui.document import DesignDocument
from fluxpathsim_gui.forms import ALSO_SHOWN, all_specs, build_tabs, tab_of
from fluxpathsim_gui.viewmodel import MainViewModel


# ---- order of the inputs ---------------------------------------------------------------------------------------------
@pytest.mark.parametrize("topology,first", [("I", ["rotor.dm_mm", "rotor.wm_mm", "rotor.lm_mm", "rotor.tb_mm"]),
                                            ("V", ["rotor.dm_mm", "rotor.alpha_deg", "rotor.wm_mm", "rotor.lm_mm"]),
                                            ("VV", ["rotor.dm_mm", "rotor.alpha_deg", "rotor.wm_mm", "rotor.lm_mm"]),
                                            ("SPM", ["rotor.lm_mm", "rotor.pole_arc", "rotor.sleeve_mm",
                                                     "rotor.Dsh_mm"])])
def test_rotor_tab_puts_the_drawing_inputs_first(topology, first):
    paths = [f.path for f in build_tabs(topology)["rotor"].inputs()]
    assert paths[:4] == ["rotor.topology", "winding.poles", "rotor.Dr_mm", "stator.g_mm"]     # Dr, g calculated (D129)
    assert paths[4:8] == first
    tail = {"I": "rotor.magnet_fill", "V": "rotor.magnet_fill", "VV": "rotor.magnet_fill2",
            "SPM": "rotor.magnetization"}[topology]
    assert paths[-1] == tail                                      # outline-neutral inputs last
    if topology == "VV":                                          # outer layer, then the inner layer
        assert paths.index("rotor.tc_mm") < paths.index("rotor.dm2_mm") < paths.index("rotor.lm2_mm")


def test_stator_tab_order_and_shared_fields():
    paths = [f.path for f in build_tabs("V")["stator"].inputs()]
    assert paths[:5] == ["stator.Dso_mm", "stator.Dsi_mm", "stator.g_mm", "stator.Q", "stator.slot_type"]
    assert paths.index("stator.hy_mm") < paths.index("stator.wt_mm") < paths.index("stator.L_mm")
    assert paths[-1] == "stator.L_mm"
    assert ALSO_SHOWN["stator.g_mm"] == "rotor" and "stator.Dsi_mm" not in ALSO_SHOWN       # D129
    assert tab_of("stator.g_mm") == "stator" and tab_of("rotor.Dr_mm") == "rotor"
    assert build_tabs("V")["winding"].inputs()[0].path == "stator.slot_type"


def test_gap_shown_on_both_tabs_read_only():
    vm = MainViewModel()
    assert "stator.g_mm" in vm.tabs()["rotor"].paths() and "stator.g_mm" in vm.tabs()["stator"].paths()
    assert vm.doc.specs()["stator.g_mm"].computed and not vm.doc.specs()["rotor.Dr_mm"].computed


# ---- issues carry the inputs that can fix them -----------------------------------------------------------------------
def test_issue_equality_ignores_the_drawing_aid():
    a = Issue("error", "rotor.dm_mm", "m")
    assert a == Issue("error", "rotor.dm_mm", "m", related=("rotor.lm_mm",), part="rotor")
    assert a in [Issue("error", "rotor.dm_mm", "m", part="rotor")]


def test_shaft_overlap_names_its_related_inputs():
    doc = DesignDocument.from_template("traction")
    doc.set_text("rotor.dm_mm", "40")
    blk = [b for b in doc.drawing_blockers() if b.part == "rotor"]
    assert blk and blk[0].field == "rotor.dm_mm"
    assert doc.fix_fields(blk[0])[:4] == ["rotor.dm_mm", "rotor.lm_mm", "rotor.alpha_deg", "rotor.wm_mm"]
    assert doc.derived.rotor is None and doc.derived.stator is not None
    st = doc.field_state("rotor.dm_mm")
    assert st.blocking == "primary" and st.error and st.hint.startswith("Also adjustable: lm, alpha, wm")
    rel = doc.field_state("rotor.lm_mm")
    assert rel.blocking == "related" and not rel.error and rel.hint.startswith("Can fix the drawing problem on dm")
    assert doc.field_state("stator.L_mm").blocking == ""
    assert doc.tab_hint("rotor") and not doc.tab_hint("operating")
    assert doc.tab_level("rotor") == "error"                      # badges unchanged; tab_hint is separate


def test_bar_rotor_drops_inputs_it_does_not_have():
    doc = DesignDocument.from_template("industrial")
    assert doc.topology == "I"
    doc.set_text("rotor.dm_mm", "30")
    fix = [p for b in doc.drawing_blockers() for p in doc.fix_fields(b)]
    assert fix and "rotor.alpha_deg" not in fix and "rotor.tc_mm" not in fix


def test_double_v_inner_layer_and_view_model():
    vm = MainViewModel()
    vm.new_from_template("double_v")
    vm.set_text("rotor.Dr_mm", "138.6")                           # Dsi 150 kept: the rotor alone shrinks
    req = vm.geometry()
    assert req.up_to_date and req.design is not None
    assert req.note.startswith("Rotor not drawn")
    part, msg, fields = req.blockers[0]
    assert part == "rotor" and fields[0][0] == "rotor.wm2_mm"
    assert ("rotor.dm2_mm", "dm2", "rotor") in fields and ("winding.poles", "2p", "rotor") in fields
    assert vm.field("rotor.alpha2_deg").blocking == "related"
    assert vm.tab_hint("rotor") and not vm.tab_hint("materials")
    vm.set_text("rotor.Dr_mm", "148.6")                           # back to the template: drawable again
    assert vm.geometry().blockers == () and vm.geometry().note == ""
    assert all(vm.field(p).blocking == "" for p in vm.tabs()["rotor"].paths())


def test_bars_that_do_not_fit_name_the_slot_depth():
    doc = DesignDocument.from_template("double_v")
    doc.set_text("stator.Dsi_mm", "180")                          # slot 1.5 mm deep: no room for 12 bars
    blk = [b for b in doc.drawing_blockers() if b.part == "winding"]
    assert blk and blk[0].field == "stator.hy_mm" and "deep below the wedge" in blk[0].message
    fix = doc.fix_fields(blk[0])
    assert "stator.Dso_mm" in fix and "winding.hairpin_layers" in fix
    assert doc.field_state("winding.hairpin_layers").blocking == "related" and doc.tab_hint("winding")
    issues = doc.issue_list()
    assert issues[0][1] == "stator.hy_mm" and "Also adjustable: Dso" in issues[0][3]


def test_derived_field_error_says_override():
    doc = DesignDocument.from_template("traction")
    doc.set_auto("stator.hy_mm", True)                            # default yoke (S3 rule) on a thin stator
    doc.set_text("stator.Dso_mm", "180")
    st = doc.field_state("stator.hy_mm")
    assert st.auto and st.blocking == "primary" and st.error.endswith("tick Override to enter your own.)")
    assert doc.field_state("stator.Dso_mm").blocking == "related"
    assert "tick Override" not in doc.field_state("stator.Dso_mm").error


def test_blockers_put_entry_errors_first_and_geometry_after():
    doc = DesignDocument.from_template("traction")
    doc.set_text("rotor.dm_mm", "40")
    doc.set_text("stator.L_mm", "x")
    b = doc.drawing_blockers()
    assert b[0].field == "stator.L_mm" and b[0].part == ""
    assert doc.field_state("stator.L_mm").blocking == "primary"


def test_fuzz_related_inputs_are_real_fields():
    """Every rotor geometry error names inputs that exist on the forms, for every topology."""
    rng = random.Random(128)
    docs = {k: DesignDocument.from_template(k) for k in ("traction", "industrial", "double_v", "spm_servo")}
    seen = 0
    for _ in range(300):
        doc = docs[rng.choice(list(docs))]
        d = doc.preview
        r = d.rotor.model_copy(update={k: getattr(d.rotor, k) * rng.uniform(0.3, 2.5)
                                       for k in ("lm_mm", "dm_mm") if getattr(d.rotor, k, None)})
        dd = d.model_copy(update={"rotor": r})
        der = derived(dd)
        specs = all_specs(dd.rotor.topology)
        for i in check_rotor(rotor_geometry_inputs(dd, der.Dr_mm, der.Dsh_mm)):
            if i.level == "error":
                seen += 1
                assert i.part == "rotor" and i.field in specs
                assert all(p in specs or p in all_specs("V") or p in all_specs("VV") for p in i.related), i
    assert seen > 30


# ---- window (stand-in Qt where PySide6 is missing) -------------------------------------------------------------------
@pytest.fixture
def qt_geometry(monkeypatch):
    try:
        import PySide6  # noqa: F401
        yield importlib.import_module("fluxpathsim_gui.qt_geometry")
    except ImportError:
        from tests import _fake_qt
        _fake_qt.install(monkeypatch)
        sys.modules.pop("fluxpathsim_gui.qt_geometry", None)
        yield importlib.import_module("fluxpathsim_gui.qt_geometry")
        sys.modules.pop("fluxpathsim_gui.qt_geometry", None)


def test_blocker_list_links_every_input(qt_geometry):
    vm = MainViewModel()
    vm.new_from_template("double_v")
    vm.set_text("rotor.Dr_mm", "138.6")
    html = qt_geometry.blockers_html(vm.geometry().blockers)
    assert html.startswith('<span style="color:#c62828"><b>Rotor not drawn:</b>')
    assert '<b><a href="rotor.wm2_mm">wm2</a> (Rotor)</b>' in html and '<a href="rotor.dm2_mm">dm2</a>' in html
    assert qt_geometry.blockers_html(()) == ""
    many = [("rotor", "m", (("rotor.dm_mm", "dm", "rotor"),))] * 6
    assert "and 2 more" in qt_geometry.blockers_html(many)
