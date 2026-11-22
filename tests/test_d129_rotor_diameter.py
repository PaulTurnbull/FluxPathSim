"""D129 (Paul, 2026-11-21): the rotor outer diameter Dr is entered on the Rotor tab and the stator bore Dsi on the
Stator tab; the air gap g = (Dsi - Dr) / 2 is calculated and shown read-only on both tabs.

Window-only: the design file, the API and the engine keep Dsi and g (no format change), so results are unchanged.
"""

from __future__ import annotations

import json

import pytest

from fluxpathsim_gui.document import DesignDocument
from fluxpathsim_gui.forms import DR_PATH, GAP_PATH, all_specs, build_tabs
from fluxpathsim_gui.sweep import sweep_parameters
from fluxpathsim_gui.viewmodel import MainViewModel


@pytest.fixture
def prius():
    return DesignDocument.from_template("traction")


def test_rotor_diameter_from_the_file_without_change(prius):
    assert prius.value(DR_PATH) == pytest.approx(161.93 - 2 * 0.75) and prius.text(DR_PATH) == "160.43"
    assert prius.value(GAP_PATH) == 0.75 and not prius.dirty
    assert "Dr_mm" not in prius.data()["rotor"]                    # never written to the file
    assert prius.field_state(GAP_PATH).text == "0.75"


@pytest.mark.parametrize("topology", ["I", "V", "VV", "SPM"])
def test_dr_on_rotor_tab_gap_read_only_on_both(topology):
    tabs, specs = build_tabs(topology), all_specs(topology)
    assert tabs["rotor"].inputs()[2].path == DR_PATH and tabs["rotor"].inputs()[3].path == GAP_PATH
    assert GAP_PATH in tabs["stator"].paths() and "stator.Dsi_mm" not in tabs["rotor"].paths()
    assert specs[GAP_PATH].computed and specs[DR_PATH].unit == "mm" and specs[DR_PATH].bounds == {"gt": 0}
    assert ("over the magnets" in specs[DR_PATH].tooltip) == (topology == "SPM")


def test_editing_dr_sets_the_gap(prius):
    prius.set_text(DR_PATH, "160.0")
    assert prius.value(GAP_PATH) == pytest.approx(0.965) and prius.value("stator.Dsi_mm") == 161.93
    assert prius.derived.Dr_mm == pytest.approx(160.0) and prius.design is not None


def test_editing_the_bore_keeps_the_rotor(prius):
    prius.set_text("stator.Dsi_mm", "163")
    assert prius.value(DR_PATH) == pytest.approx(160.43) and prius.value(GAP_PATH) == pytest.approx(1.285)
    assert prius.derived.Dr_mm == pytest.approx(160.43)
    prius.set_text("stator.Dsi_mm", "161.93")
    assert prius.value(GAP_PATH) == 0.75 and not prius.dirty    # back exactly, no rounding noise


def test_inch_display(prius):
    prius.set_text(DR_PATH, "6.3", "in")
    assert prius.value(DR_PATH) == pytest.approx(160.02)
    assert prius.value(GAP_PATH) == pytest.approx((161.93 - 160.02) / 2)


def test_rotor_bigger_than_bore_is_an_entry_error(prius):
    prius.set_text(DR_PATH, "162")
    st = prius.field_state(DR_PATH)
    assert "smaller than the stator bore" in st.error and st.blocking == "primary"
    assert "Dsi (Stator)" in st.hint
    assert prius.field_state("stator.Dsi_mm").blocking == "related"
    assert prius.design is None and not prius.can_run
    assert prius.value(GAP_PATH) == 0.75                          # last good gap kept; last valid geometry drawn
    prius.set_text("stator.Dsi_mm", "165")                        # fixed from the Stator tab
    assert prius.field_state(DR_PATH).error == "" and prius.value(GAP_PATH) == pytest.approx(1.5)


def test_blank_design_asks_for_dr_not_the_gap():
    doc = DesignDocument.new_blank()
    assert doc.field_state(DR_PATH).error and not doc.field_state(GAP_PATH).error
    doc.set_text("stator.Dsi_mm", "100")
    doc.set_text(DR_PATH, "99")
    assert doc.value(GAP_PATH) == pytest.approx(0.5)


def test_gap_set_directly_keeps_the_bore(prius):
    """Scripts, older tests and the parameter sweep set g: the bore stays and the rotor follows."""
    prius.set_text(GAP_PATH, "1.0")
    assert prius.value("stator.Dsi_mm") == 161.93 and prius.value(DR_PATH) == pytest.approx(159.93)


def test_rotor_issue_points_at_dr_not_bore_or_gap(prius):
    prius.set_text("rotor.Dsh_mm", "170")                         # shaft larger than the rotor
    blk = [b for b in prius.drawing_blockers() if b.part == "rotor"]
    fix = prius.fix_fields(blk[0])
    assert fix[0] == "rotor.Dsh_mm" and DR_PATH in fix
    assert GAP_PATH not in fix and "stator.Dsi_mm" not in fix


def test_save_and_reopen_round_trip(prius, tmp_path):
    prius.set_text(DR_PATH, "160.1")
    path = prius.save(tmp_path / "p.ipm.json")
    data = json.loads(path.read_text())
    assert data["stator"]["g_mm"] == pytest.approx(0.915) and "Dr_mm" not in data["rotor"]
    again = DesignDocument.open(path)
    assert again.value(DR_PATH) == pytest.approx(160.1) and not again.dirty


def test_topology_switch_keeps_dr(prius):
    prius.set_text(DR_PATH, "160.0")
    prius.set_topology("SPM")
    assert prius.value(DR_PATH) == pytest.approx(160.0) and prius.value(GAP_PATH) == pytest.approx(0.965)


def test_sweep_does_not_offer_dr(prius):
    paths = [p.path for p in sweep_parameters(prius)]
    assert DR_PATH not in paths and GAP_PATH in paths


def test_view_model_tooltip_and_region_info():
    vm = MainViewModel()
    assert "g = (Dsi - Dr) / 2" in vm.tooltip(GAP_PATH) and "g = (Dsi - Dr) / 2" in vm.tooltip(DR_PATH)
    vm.set_text(DR_PATH, "160")
    assert vm.field(GAP_PATH).text == "0.965"
