"""WP20: results object, design checks (each flag triggered), API (validate / run / sweep / load / save) and reports
(JSON, CSV, PDF) (D64)."""

import csv
import json
import math
from pathlib import Path

import numpy as np
import pytest

from fluxpathsim import api, report
from fluxpathsim.fluxmap import FluxMapSettings
from fluxpathsim.results import BRIDGE_MIN_T, SATURATION_LIMIT_T, Results

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
REF_V, REF_I = "ref_v_prius2004.ipm.json", "ref_i_oilpump.ipm.json"
FAST = api.RunOptions(map_settings=FluxMapSettings(n_id=9, n_iq=9, n_theta=3), noload_positions=24, cache=False)


def load(f):
    return api.load(BENCH / f)


def codes(res):
    return {f.code for f in res.flags}


@pytest.fixture(scope="module")
def ref_i():
    return api.run(load(REF_I), FAST)


@pytest.fixture(scope="module")
def ref_v():
    return api.run(load(REF_V), FAST)


# --- run and results ----------------------------------------------------------------------------------------------

def test_validate_and_design_error():
    d = load(REF_I)
    assert all(i.level != "error" for i in api.validate(d))
    bad = d.model_copy(deep=True)
    bad.stator.Q = 10
    assert any(i.level == "error" for i in api.validate(bad))
    with pytest.raises(api.DesignError) as e:
        api.run(bad, FAST)
    assert e.value.issues and "stator.Q" in str(e.value)


def test_results_core_and_machine_block(ref_i):
    r = ref_i
    assert isinstance(r, Results) and r.machine_type == "pm" and r.mode == "envelope"
    d = load(REF_I)
    assert len(r.points) == d.operating.speed_points
    assert r.rated.region == "MTPA" and r.rated.I == pytest.approx(d.operating.Imax_A)
    assert r.rated.rpm == pytest.approx(r.base_speed_rpm)
    assert r.rated.V == pytest.approx(r.info["Vmax_V"], rel=1e-6)                 # corner: on the voltage limit
    s = r.summary()
    for k in ("rated_T_shaft_Nm", "rated_P_W", "rated_efficiency", "base_speed_rpm", "max_power_W",
              "back_emf_E1_LL_rms_V", "pm_psi_m_Wb", "pm_Ld_app_H", "pm_Lq_app_H", "pm_saliency",
              "pm_characteristic_current_A", "rated_loss_copper_W", "rated_loss_total_W"):
        assert k in s and np.isfinite(s[k])
    assert r.machine.psi_m_Wb == pytest.approx(r.flux_map.psi_m)
    assert r.machine.Lq_app_H > r.machine.Ld_app_H
    assert r.efficiency_map is None


def test_back_emf_and_fields(ref_v):
    r = ref_v
    # Prius: CP5 no-load back-EMF about 91 V LL rms at 1000 rpm (ORNL 85.7 V measured)
    assert r.back_emf.E_LL_rms_V == pytest.approx(91.0, rel=0.03)
    assert r.back_emf.E_LL_peak_V > math.sqrt(2) * r.back_emf.E1_LL_rms_V * 0.95
    assert any(k.startswith("stator.tooth_body[47]") for k in r.field_B_noload)     # mapped onto the full machine
    assert max(r.field_B_rated.values()) > max(r.field_B_noload.values())


def test_flag_saturation(ref_v):
    f = [x for x in ref_v.flags if x.code == "saturation"]
    assert f and all(x.value > SATURATION_LIMIT_T and x.level == "warning" for x in f)


def test_flag_saturation_absent(ref_i):
    assert "saturation" not in codes(ref_i)


@pytest.mark.slow
def test_flag_bridge():
    d = load(REF_I)
    # Bridges saturate easily (a short path across the full magnet MMF): even 3.8 mm bridges with NdFeB stay near
    # 2 T. A ferrite magnet with deep, thick bridges does not saturate them (about 0.6 T).
    d.materials.magnet = "Y30BH"
    d.rotor.dm_mm, d.rotor.tb_mm = 4.0, 3.8
    r = api.run(d, FAST)
    f = [x for x in r.flags if x.code == "bridge"]
    assert f and all(x.value < BRIDGE_MIN_T for x in f)
    assert "bridge" not in codes(api.run(load(REF_I), FAST))


def test_flag_demagnetization():
    d = load(REF_I)
    d.operating.Imax_A = 400.0                      # very strong d-axis current
    d.materials.Tm_C = 150.0
    r = api.run(d, FAST)
    f = [x for x in r.flags if x.code == "demagnetization"]
    assert f and f[0].level == "warning" and f[0].value < f[0].limit
    assert min(r.info["demag_B_T"].values()) == pytest.approx(f[0].value)


def test_flag_characteristic_current_both_ways(ref_i):
    f = [x for x in ref_i.flags if x.code == "characteristic_current"][0]
    assert f.level == "info" and f.value < f.limit and "MTPV" in f.message
    d = load(REF_I)
    d.operating.Imax_A = 10.0
    f = [x for x in api.run(d, FAST).flags if x.code == "characteristic_current"][0]
    assert f.value > f.limit and "limited" in f.message


def test_flag_back_emf(ref_i):
    assert "back_emf" in codes(ref_i)                # 48 V bus, about 67 V at 6000 rpm
    d = load(REF_I)
    d.operating.Vdc_V = 200.0
    assert "back_emf" not in codes(api.run(d, FAST))


def test_flag_loss_model_note(ref_v):
    assert "loss_model" in codes(ref_v)


def test_input_warnings_carried():
    d = load(REF_I)
    d.operating.fixed_I_A = 60.0                    # above Imax: a check() warning, not an error
    r = api.run(d, FAST)
    assert any(i.field == "operating.fixed_I_A" for i in r.issues)


def test_fixed_mode():
    d = load(REF_I)
    d.operating.control = "fixed"
    d.operating.fixed_I_A = 30.0
    d.operating.fixed_gamma_deg = 40.0
    d.operating.speeds_rpm = [500.0, 1500.0, 4000.0]
    r = api.run(d, FAST)
    assert r.mode == "fixed" and r.envelope is None and len(r.points) == 3
    assert all(p.region == "fixed" and p.I == pytest.approx(30.0) for p in r.points)
    assert not r.points[-1].voltage_ok and r.points[0].voltage_ok
    assert math.isnan(r.base_speed_rpm)


@pytest.mark.slow
def test_efficiency_map_option():
    o = api.RunOptions(map_settings=FAST.map_settings, noload_positions=24, cache=False, efficiency_map=True,
                       n_eff_speed=4, n_eff_torque=4)
    r = api.run(load(REF_I), o)
    assert r.efficiency_map is not None and "peak_efficiency" in r.summary()


def test_progress_callback():
    seen = []
    api.run(load(REF_I), FAST, progress=lambda k, n: seen.append(n))
    assert seen and seen[-1] == 9 * 9 * 3


# --- sweep -----------------------------------------------------------------------------------------------------------

def test_sweep():
    o = api.RunOptions(map_settings=FluxMapSettings(n_id=5, n_iq=5, n_theta=1), noload_positions=12, cache=False)
    s = api.sweep(load(REF_I), "stator.L_mm", [20.0, 30.0, -1.0], o)
    assert s.results[0] is not None and s.results[1] is not None and s.results[2] is None
    assert s.errors[2]
    T = [r.summary()["rated_T_em_Nm"] for r in s.results[:2]]
    assert T[1] > T[0] * 1.3                         # torque scales with stack length
    rows = s.table()
    assert rows[0]["stator.L_mm"] == 20.0 and "rated_T_em_Nm" in rows[0] and rows[2]["error"]
    with pytest.raises(ValueError, match="Unknown input"):
        api.sweep(load(REF_I), "stator.nonsense", [1.0], o)


# --- reports -----------------------------------------------------------------------------------------------------------

def test_json_report(ref_i, tmp_path):
    p = report.to_json(ref_i, tmp_path / "r.json")
    d = json.loads(p.read_text())
    assert d["report_format_version"] == 1
    assert d["summary"]["rated_T_shaft_Nm"] == pytest.approx(ref_i.summary()["rated_T_shaft_Nm"])
    assert len(d["points"]) == len(ref_i.points)
    assert {f["code"] for f in d["flags"]} == codes(ref_i)
    assert d["envelope"]["base_speed_rpm"] == pytest.approx(ref_i.base_speed_rpm)
    assert "NaN" not in p.read_text()


def test_csv_report(ref_i, tmp_path):
    files = report.to_csv(ref_i, tmp_path / "sub" / "motor")
    assert [f.name for f in files] == ["motor_points.csv", "motor_summary.csv"]
    rows = list(csv.DictReader(files[0].open()))
    assert len(rows) == len(ref_i.points) and "T_shaft_Nm" in rows[0] and "loss_copper_W" in rows[0]
    names = [r["name"] for r in csv.DictReader(files[1].open())]
    assert "max_power_W" in names


def test_pdf_report(ref_i, tmp_path):
    p = report.to_pdf(ref_i, tmp_path / "r.pdf")
    data = p.read_bytes()
    assert data[:4] == b"%PDF" and len(data) > 10_000


@pytest.mark.slow
def test_reports_with_efficiency_map(tmp_path):
    o = api.RunOptions(map_settings=FAST.map_settings, noload_positions=24, cache=False, efficiency_map=True,
                       n_eff_speed=4, n_eff_torque=4)
    r = api.run(load(REF_I), o)
    files = report.to_csv(r, tmp_path / "m")
    assert files[-1].name == "m_efficiency.csv"
    rows = list(csv.DictReader(files[-1].open()))
    assert rows and all(0 <= float(x["efficiency"]) < 1 for x in rows)
    assert any(0.5 < float(x["efficiency"]) < 1 for x in rows)
    d = json.loads(report.to_json(r, tmp_path / "m.json").read_text())
    assert len(d["efficiency_map"]["rpm"]) == 5                  # standstill + 4 speeds (D135)
    assert report.to_pdf(r, tmp_path / "m.pdf").stat().st_size > 10_000


def test_api_save_load_round_trip(tmp_path):
    d = load(REF_I)
    p = api.save(d, tmp_path / "x")
    assert api.load(p) == d
