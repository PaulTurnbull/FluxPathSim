"""WP02: data model, derived quantities, checks, JSON persistence, reference designs."""

import json
import math
from fractions import Fraction
from pathlib import Path

import pytest
from pydantic import ValidationError

from fluxpathsim import api
from fluxpathsim.model import (BarRotor, Materials, MotorDesign, OperatingSpec, Stator, VRotor,
                           Winding, carter_coefficient, check, default_coil_pitch, derived,
                           field_info, machine_sector, summary, INPUT_GROUPS, ROTOR_CLASSES)

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"
REF_FILES = ["ref_v_prius2004.ipm.json", "ref_i_oilpump.ipm.json"]


@pytest.fixture
def prius():
    return MotorDesign.load(BENCH / "ref_v_prius2004.ipm.json")


@pytest.fixture
def oilpump():
    return MotorDesign.load(BENCH / "ref_i_oilpump.ipm.json")


def errors(d):
    return {i.field for i in check(d) if i.level == "error"}


# ---- persistence ----------------------------------------------------------

@pytest.mark.parametrize("fname", REF_FILES)
def test_json_round_trip_identity(fname, tmp_path):
    d = MotorDesign.load(BENCH / fname)
    p = api.save(d, tmp_path / "copy")
    assert p.name == "copy.ipm.json"
    d2 = api.load(p)
    assert d2 == d
    assert json.loads(d2.to_json()) == json.loads(d.to_json())


def test_reference_files_match_builder_script():
    import importlib.util
    spec = importlib.util.spec_from_file_location("mk", BENCH / "make_reference_designs.py")
    mk = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mk)
    for stem, make in mk.DESIGNS.items():
        assert MotorDesign.load(BENCH / f"{stem}.ipm.json") == make()


def test_newer_format_version_rejected(prius, tmp_path):
    data = json.loads(prius.to_json())
    data["format_version"] = 99
    p = tmp_path / "x.ipm.json"
    p.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="newer"):
        MotorDesign.load(p)


# ---- field-level validation -----------------------------------------------

def test_missing_required_field_raises():
    with pytest.raises(ValidationError, match="Dso_mm"):
        Stator(Dsi_mm=50, L_mm=40, Q=12, g_mm=0.5)


@pytest.mark.parametrize("kw", [dict(g_mm=0), dict(g_mm=-0.5), dict(Q=2), dict(L_mm=-1)])
def test_nonpositive_values_raise(kw):
    base = dict(Dso_mm=100, Dsi_mm=50, L_mm=40, Q=12, g_mm=0.5)
    with pytest.raises(ValidationError):
        Stator(**{**base, **kw})


def test_unknown_field_rejected():
    with pytest.raises(ValidationError):
        Stator(Dso_mm=100, Dsi_mm=50, L_mm=40, Q=12, g_mm=0.5, typo_mm=1)


def test_rotor_topology_discriminates(prius):
    data = json.loads(prius.to_json())
    assert isinstance(prius.rotor, VRotor)
    data["rotor"]["topology"] = "I"          # bar rotor has no alpha / tc -> rejected
    with pytest.raises(ValidationError):
        MotorDesign.model_validate(data)
    with pytest.raises(ValidationError):
        VRotor(lm_mm=5, wm_mm=10, alpha_deg=200, dm_mm=2, tb_mm=1)


def test_assignment_is_validated(prius):
    with pytest.raises(ValidationError):
        prius.stator.g_mm = -1


# ---- design-level checks --------------------------------------------------

def test_reference_designs_have_no_issues(prius, oilpump):
    assert check(prius) == []
    # Ref-I's 0.7 mm bridge is under 3 x the 0.36 mm lamination: the D121 stamping warning, and nothing else
    assert [(i.level, i.field) for i in check(oilpump)] == [("warning", "rotor.tb_mm")]


def _mod(d, group, **kw):
    data = json.loads(d.to_json())
    data[group].update(kw)
    return MotorDesign.model_validate(data)


@pytest.mark.parametrize("group, kw, field", [
    ("stator", dict(Dsi_mm=300), "stator.Dsi_mm"),
    ("stator", dict(Q=47), "stator.Q"),
    ("winding", dict(poles=7), "winding.poles"),
    ("stator", dict(hy_mm=60), "stator.hy_mm"),          # negative slot depth
    ("stator", dict(wt_mm=11), "stator.wt_mm"),          # wider than slot pitch
    ("rotor", dict(Dsh_mm=170), "rotor.Dsh_mm"),
    ("rotor", dict(tb_mm=0.2), "rotor.tb_mm"),
    ("rotor", dict(dm_mm=20), "rotor.dm_mm"),
    ("winding", dict(coil_pitch_slots=30), "winding.coil_pitch_slots"),
])
def test_check_flags_errors(prius, group, kw, field):
    assert field in errors(_mod(prius, group, **kw))


def test_unbalanced_slot_pole_combination(oilpump):
    assert "winding.poles" in errors(_mod(oilpump, "winding", poles=18))    # 9 slots / 18 poles: t = 9


def test_single_layer_needs_q_multiple_of_6(oilpump):
    assert "winding.layers" in errors(_mod(oilpump, "winding", layers=1))


def test_fixed_mode_needs_current_and_angle(prius):
    assert "operating.control" in errors(_mod(prius, "operating", control="fixed"))


# ---- derived quantities vs hand calculation -------------------------------

def test_prius_derived_hand_calc(prius):
    d = derived(prius)
    assert d.Dr_mm == pytest.approx(161.93 - 1.5)
    assert d.slot_pitch_mm == pytest.approx(math.pi * 161.93 / 48)
    assert d.q == 2 and d.winding_type == "distributed"
    assert d.coil_pitch_slots == 6
    assert (d.sector.slots, d.sector.poles, d.sector.antiperiodic) == (6, 1, True)
    assert d.slot_depth_total_mm == pytest.approx((269.24 - 161.93) / 2 - 20.1)
    assert d.slot_body_depth_mm == pytest.approx(d.slot_depth_total_mm - 1.02)
    # WP04 slot profile (D5): winding region between the parallel tooth sides, above the 30 deg wedge.
    yw, xw, yb, xb = _slot_hand_calc(161.93 / 2, 269.24 / 2, 48, 7.62, 20.1, 1.93, 1.02)
    assert d.slot_width_top_mm == pytest.approx(2 * xw)
    assert d.slot_width_bottom_mm == pytest.approx(2 * xb)
    assert d.slot_area_mm2 == pytest.approx((xw + xb) * (yb - yw))
    assert d.slot_area_mm2 == pytest.approx(169.48, abs=0.01)   # WP02 approximation gave 170.5
    assert d.copper_area_per_slot_mm2 == pytest.approx(0.45 * d.slot_area_mm2)


def test_oilpump_derived_hand_calc(oilpump):
    d = derived(oilpump)
    assert d.Dr_mm == pytest.approx(43.2)
    assert d.q == Fraction(1, 2) and d.winding_type == "concentrated"
    assert (d.sector.slots, d.sector.poles, d.sector.antiperiodic) == (3, 2, False)
    # WP04 slot profile: x(y) = y tan 20 - 4.5 / cos 20; wedge corner y_w = 24.888, bottom y_b = 40 - 6 = 34
    yw, xw, yb, xb = _slot_hand_calc(22.0, 40.0, 9, 9.0, 6.0, 2.0, 1.0)
    assert yw == pytest.approx(24.888, abs=1e-3) and xb == pytest.approx(7.586, abs=1e-3)
    assert d.slot_area_mm2 == pytest.approx((xw + xb) * (yb - yw))
    assert d.slot_area_mm2 == pytest.approx(108.03, abs=0.01)   # hy 6.0 mm (D25)
    assert d.slot_width_bottom_mm == pytest.approx(2 * xb)


def _slot_hand_calc(Ri, Ro, Q, wt, hy, bso, hto):
    """Closed-form D5 slot: parallel tooth sides, 30 deg wedge from the opening, flat bottom."""
    a = math.pi / Q
    x = lambda y: y * math.tan(a) - wt / (2 * math.cos(a))
    yt, k = Ri + hto, math.tan(math.radians(30))
    yw = (bso / 2 - yt / k + wt / (2 * math.cos(a))) / (math.tan(a) - 1 / k)
    yb = Ro - hy
    return yw, x(yw), yb, x(yb)


def test_default_shaft_is_30_percent_of_rotor(oilpump):
    d = _mod(oilpump, "rotor", Dsh_mm=None)
    assert derived(d).Dsh_mm == pytest.approx(0.3 * 43.2)


def test_missing_wt_hy_use_s3_defaults(oilpump):
    # WP02 left slot geometry undefined here; WP03 fills wt / hy from the S3 rule (D9, D13).
    d = derived(_mod(oilpump, "stator", wt_mm=None, hy_mm=None))
    assert d.wt_source == d.hy_source == "default"
    assert d.wt_mm == d.noload.wt_mm and d.hy_mm == d.noload.hy_mm
    assert d.slot_area_mm2 > 0


def test_missing_wt_hy_with_unknown_magnet_leave_slot_geometry_undefined(oilpump):
    d = _mod(oilpump, "stator", wt_mm=None, hy_mm=None)
    d = _mod(d, "materials", magnet="NoSuchGrade")
    der = derived(d)
    assert math.isnan(der.slot_area_mm2) and der.wt_mm is None and der.wt_source == "unavailable"


@pytest.mark.parametrize("Q, poles, expected", [
    (48, 8, (6, 1, True)),      # integral slot: one pole, anti-periodic
    (36, 4, (9, 1, True)),
    (9, 6, (3, 2, False)),      # 9/6: periodic over 2 poles
    (12, 10, (6, 5, True)),     # 12/10: half machine, anti-periodic
    (12, 8, (3, 2, False)),
    (18, 16, (9, 8, False)),   # t = 2, Q/t = 9 odd -> periodic
])
def test_machine_sector(Q, poles, expected):
    s = machine_sector(Q, poles)
    assert (s.slots, s.poles, s.antiperiodic) == expected


@pytest.mark.parametrize("Q, poles, layers, y", [
    (48, 8, 1, 6), (48, 8, 2, 5), (36, 4, 2, 8), (72, 6, 2, 10), (9, 6, 2, 1), (36, 8, 2, 4), (18, 6, 2, 3),
])
def test_default_coil_pitch(Q, poles, layers, y):
    assert default_coil_pitch(Q, poles, layers) == y


def test_carter_coefficient_closed_form():
    # bso/g = 4: gamma = 16/9; tau 10, g 0.5 -> kc = 10 / (10 - 0.8889)
    assert carter_coefficient(10.0, 2.0, 0.5) == pytest.approx(10 / (10 - 16 / 9 * 0.5))
    assert carter_coefficient(10.0, 1e-9, 0.5) == pytest.approx(1.0)


# ---- metadata and summary -------------------------------------------------

@pytest.mark.parametrize("cls", list(INPUT_GROUPS.values()) + list(ROTOR_CLASSES.values()))
def test_every_input_has_gui_metadata(cls):
    info = field_info(cls)
    names = {n for n in cls.model_fields if n != "topology"}
    assert set(info) == names
    for m in info.values():
        assert m["label"] and m["symbol"] and m["unit"]


def test_primary_input_count_matches_spec():
    """Spec §3.1 lists 31 primary inputs (9 stator, 8 rotor, 5 winding, 4 material, 5 operating);
    D30 adds the magnet fill fraction (9 rotor, 32 in all). D108 (WP31) adds the bar-slot inputs: slot type, slot
    width, liner (stator) and hairpin layers, bar width, height, enamel (winding), all optional with v1 defaults.
    D112 (WP32) adds the hairpin straight leg and weld-end allowance (winding), optional."""
    stator = len(field_info(Stator))
    rotor = len(field_info(VRotor)) + 1            # + topology
    winding = len(field_info(Winding))             # poles, Nph, layers, pitch, a, kfill
    assert (stator, rotor, winding) == (9 + 3, 9, 6 + 4 + 2)   # layers & pitch are one spec row


def test_summary_runs(prius, oilpump):
    for d in (prius, oilpump):
        text = summary(d)
        assert "Modelled sector" in text and ("Checks: none" in text or "stamping" in text)   # Ref-I: D121
