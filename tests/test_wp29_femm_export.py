"""WP29 FEMM export: .fem writer and reader, comparison with a file FEMM saved itself, export_femm, side note."""
import math
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from fluxpathsim import api
from fluxpathsim.femm import fem_writer as W
from fluxpathsim.femm import mesh as MESH
from fluxpathsim.femm.export import ExportError, export_femm, operating_point
from fluxpathsim.femm.model import NO_MESH, build_model, check_model

ROOT = Path(__file__).resolve().parents[1]
REF_V = ROOT / "benchmarks" / "ref_v_prius2004.ipm.json"
REF_I = ROOT / "benchmarks" / "ref_i_oilpump.ipm.json"
V10 = ROOT / "benchmarks" / "set" / "bench_v10_fscw.ipm.json"
FEMM_SAVED = ROOT / "tests" / "data" / "femm" / "ref_v_prius2004_femm_saved.fem"   # Paul's FEMM 4.2, WP07 run


@pytest.fixture(scope="module")
def prius():
    return api.load(REF_V)


@pytest.fixture(scope="module")
def prius_model(prius):
    return build_model(prius)          # the WP07 validation mesh ("fine" = "baseline"), as the saved file


@pytest.fixture(scope="module")
def saved():
    return W.read_fem(FEMM_SAVED)


@pytest.fixture(scope="module")
def coarse_machine():
    from fluxpathsim.fluxmap import FluxMapSettings
    from fluxpathsim.performance import machine_model
    return machine_model(api.load(REF_I), map_settings=FluxMapSettings(n_id=11, n_iq=11, n_theta=1))


# --- writer and reader -------------------------------------------------------------------------------------------

def test_reader_reads_the_femm_saved_file(saved):
    assert saved.header["Format"] == 4.0 and saved.header["LengthUnits"] == "millimeters"
    assert len(saved.points) == 589 and len(saved.segments) == 649 and len(saved.arcs) == 68
    assert len(saved.labels) == 141 and saved.holes == [(0.0, -80.59, 1)]
    assert [b["name"] for b in saved.blocks] == ["M19-29G", "N28EH at 25 C", "Air", "Copper"]
    assert saved.boundaries[1]["type"] == W.BDRY_PERIODIC_AGE and saved.boundaries[1]["innerangle"] == pytest.approx(-27.5)
    assert len(saved.blocks[0]["bh"]) == 36 and saved.blocks[0]["bh"][0] == (0.0, 0.0)


def test_round_trip_writer_parser_model_writer(prius_model):
    th, amps = math.radians(12.5), (10.0, -4.0, -6.0)
    text = W.to_fem_text(prius_model, th, amps, comment="rt")
    f = W.parse_fem(text)
    assert W.to_fem_text(W.to_model(f), th, amps, comment="rt") == text
    assert [c["amps"] for c in f.circuits] == list(amps)
    assert f.boundaries[1]["innerangle"] == pytest.approx(-12.5)


def test_our_file_matches_the_one_femm_saved(prius_model, saved):
    """Same drawing, materials (B-H points), circuits, boundaries, air-gap hole and block labels in the same regions,
    within 1 um; FEMM on Paul's machine kept different intermediate points on two gently curved pocket edges
    (D82), which the comparison merges."""
    ours = W.parse_fem(W.to_fem_text(prius_model, math.radians(27.5), [c["amps"] for c in saved.circuits]))
    assert W.compare_geometry(ours, saved) == []
    assert W.label_region_differences(ours, saved) == []
    assert ours.boundaries[1]["innerangle"] == pytest.approx(saved.boundaries[1]["innerangle"], abs=1e-12)
    for k in ("Format", "Frequency", "Precision", "MinAngle", "Depth", "ProblemType", "Coordinates", "DoSmartMesh"):
        assert ours.header[k] == pytest.approx(saved.header[k]) if isinstance(saved.header[k], float) \
            else ours.header[k] == saved.header[k], k
    assert len(ours.points) == 590 and len(saved.points) == 589         # the D82 platform difference, merged above


def test_comparison_catches_real_differences(prius_model, saved):
    ours = W.parse_fem(W.to_fem_text(prius_model, math.radians(27.5)))
    bad = W.parse_fem(W.to_fem_text(prius_model, math.radians(27.5)))
    bad.segments = bad.segments[1:]
    bad.labels[0] = dict(bad.labels[0], turns=-bad.labels[0]["turns"])
    msgs = W.compare_geometry(bad, saved)
    assert any(m.startswith("segments") for m in msgs) and any(m.startswith("block labels") for m in msgs)
    moved = W.parse_fem(W.to_fem_text(prius_model, math.radians(27.5)))
    a, b = moved.labels[0], moved.labels[1]                 # swap the positions of two winding labels
    moved.labels[0], moved.labels[1] = dict(a, x=b["x"], y=b["y"]), dict(b, x=a["x"], y=a["y"])
    if (a["circuit"], a["turns"]) != (b["circuit"], b["turns"]):
        assert W.label_region_differences(ours, moved)
    assert W.compare_geometry(ours, saved) == []


def test_file_format_details(prius_model):
    text = W.to_fem_text(prius_model)
    f = W.parse_fem(text)
    assert sum(lb.material == NO_MESH for lb in prius_model.labels) == len(f.holes) == 1
    assert len(f.labels) == len(prius_model.labels) - 1
    no_circ = [d for d in f.labels if d["circuit"] == 0]
    assert no_circ and all(d["turns"] == 1 for d in no_circ)            # as FEMM saves them
    assert all(c["type"] == 1 for c in f.circuits)                     # series circuits
    assert f.blocks[3]["name"] == "Copper" and f.blocks[3]["sigma"] == 58.0


def test_write_uses_crlf(tmp_path, prius_model):
    p = W.write_fem(prius_model, tmp_path / "m.fem")
    raw = p.read_bytes()
    assert b"\r\n" in raw and raw.count(b"\n") == raw.count(b"\r\n")
    assert W.read_fem(p).header["Depth"] == pytest.approx(prius_model.depth_mm)


@pytest.mark.parametrize("path", [REF_I, V10])
def test_other_designs_survive_the_round_trip_soundly(path, tmp_path):
    d = api.load(path)
    m = build_model(d, **MESH.get("normal").build_kwargs(d))
    f = W.read_fem(W.write_fem(m, tmp_path / "x.fem"))
    assert check_model(W.to_model(f)) == []


# --- mesh presets ------------------------------------------------------------------------------------------------

def test_mesh_presets(prius):
    assert MESH.get("fine") == MESH.MESH_SETTINGS["baseline"] and MESH.DEFAULT_PRESET == "normal"
    g = 0.75
    for name, gap, age in (("fine", 1 / 3, 0.25), ("normal", 0.5, 0.5), ("coarse", 1.0, 1.0)):
        m = build_model(prius, **MESH.get(name).build_kwargs(prius))
        gap_labels = [lb for lb in m.labels if lb.region.startswith("air_gap")]
        assert all(lb.meshsize == pytest.approx(gap * g) for lb in gap_labels) and len(gap_labels) == 2
        assert {a.maxseg_deg for a in m.arcs if a.boundary == "AGE"} == {age}
    with pytest.raises(KeyError):
        MESH.get("ultra")


# --- operating points ----------------------------------------------------------------------------------------------

def test_operating_points_from_rms_inputs():
    d = api.load(REF_I)
    Imax = d.operating.Imax_A
    p = operating_point(d, "current", id_A_rms=-10, iq_A_rms=20)
    assert (p.id_A, p.iq_A) == pytest.approx((-10 * 2 ** 0.5, 20 * 2 ** 0.5))
    p = operating_point(d, "current", I_A_rms=20, gamma_deg=30)
    assert p.I_A == pytest.approx(20 * 2 ** 0.5) and p.gamma_deg == pytest.approx(30)
    assert p.id_A < 0 < p.iq_A
    assert operating_point(d, "demag").id_A == -Imax and operating_point(d, "noload").I_A == 0
    for kw in ({}, {"id_A_rms": 1, "I_A_rms": 2}, {"I_A_rms": 1.3 * Imax / 2 ** 0.5}):
        with pytest.raises(ExportError):
            operating_point(d, "current", **kw)
    with pytest.raises(ExportError):
        operating_point(d, "corner")


def test_rated_and_typical_points(coarse_machine):
    d = api.load(REF_I)
    r = operating_point(d, "rated", machine=coarse_machine)
    g, i_d, i_q, T = coarse_machine.mtpa(coarse_machine.Imax)
    assert (r.id_A, r.iq_A, r.T_Nm) == pytest.approx((i_d, i_q, T)) and r.I_A == pytest.approx(d.operating.Imax_A)
    t = operating_point(d, "typical", machine=coarse_machine)
    assert t.rpm == pytest.approx(d.operating.speed_max_rpm / 3) and 0 < t.I_A < r.I_A
    res = SimpleNamespace(rated=SimpleNamespace(i_d=-1.0, i_q=2.0, rpm=100.0, T_em=3.0), typical=None)
    assert operating_point(d, "rated", results=res).id_A == -1.0
    with pytest.raises(ExportError):
        operating_point(d, "typical", results=res)


# --- export_femm ---------------------------------------------------------------------------------------------------

def test_export_currents_angle_and_side_note(tmp_path):
    from fluxpathsim.mec.builder import park_currents
    from fluxpathsim.mec.machine import machine_parts
    d = api.load(REF_V)
    r = export_femm(d, tmp_path / "prius", "current", rotor_angle_deg=27.5, I_A_rms=150, gamma_deg=50)
    assert r.fem_path.name == "prius.fem" and r.note_path.name == "prius.export.txt"
    sp, _ = machine_parts(d)
    te = sp.p * (math.radians(27.5) - sp.phi_A)
    i_abc = park_currents(r.point.id_A, r.point.iq_A, te)
    f = W.read_fem(r.fem_path)
    a = d.winding.a
    assert [c["amps"] * a for c in f.circuits] == pytest.approx(list(i_abc), abs=1e-9)
    assert f.boundaries[1]["innerangle"] == pytest.approx(-27.5) and r.theta_e_deg == pytest.approx(math.degrees(te))
    assert check_model(W.to_model(f)) == []
    note = r.note_path.read_text(encoding="utf-8")
    for s in ("Given currents", "150 A rms", "27.5 deg mechanical", "AGE inner angle -27.5", 'mo_gapintegral("AGE", 0)',
              f"divide by {a}", "MEC values at the same angle", "Mesh           normal"):
        assert s in note, s
    # the MEC values in the note are a direct solve at this angle and these currents
    assert r.mec["torque_Nm"] > 0          # motoring (lambda_d is negative here: id = -162 A beyond psi_m / Ld)


def test_default_angle_puts_the_d_axis_on_phase_a(tmp_path):
    d = api.load(REF_I)
    r = export_femm(d, tmp_path / "a.fem", "demag", mec_check=False, note=False)
    assert r.theta_e_deg == pytest.approx(0.0, abs=1e-9) and r.note_path is None and r.mec == {}
    assert r.i_abc_A == pytest.approx((-d.operating.Imax_A, d.operating.Imax_A / 2, d.operating.Imax_A / 2))


def test_mec_values_match_a_direct_solve(tmp_path):
    from fluxpathsim.mec.builder import flux_linkage
    from fluxpathsim.mec.machine import machine_parts
    d = api.load(REF_I)
    r = export_femm(d, tmp_path / "b", "current", rotor_angle_deg=40.0, id_A_rms=-20, iq_A_rms=20, note=False)
    sp, rp = machine_parts(d)
    fl = flux_linkage(sp, rp, math.radians(40.0), r.point.id_A, r.point.iq_A)
    assert r.mec["torque_Nm"] == pytest.approx(1.5 * sp.p * (fl.lambda_d * r.point.iq_A - fl.lambda_q * r.point.id_A))
    assert r.mec["lambda_d_Wb"] == pytest.approx(fl.lambda_d - sp.L_end_H * r.point.id_A, rel=1e-9)


def test_export_refusals(tmp_path):
    d = api.load(REF_I)
    with pytest.raises(ExportError, match="Sector"):
        export_femm(d, tmp_path / "s", sector=True)
    with pytest.raises(ExportError, match="mesh setting"):
        export_femm(d, tmp_path / "s", mesh="ultra")
    bad = d.model_copy(deep=True)
    bad.stator.Dsi_mm = bad.stator.Dso_mm * 1.1
    with pytest.raises(ExportError):
        export_femm(bad, tmp_path / "s")


@pytest.mark.femm
def test_cp_b_checker_on_the_stand_in(tmp_path):
    """benchmarks.femm.check_export: the exported file and the pyfemm-drawn model solved at the same point; with the
    stand-in both answer with the MEC, so the comparison is exact (the plumbing: angle, currents, parallel paths)."""
    from benchmarks.femm.check_export import check
    from benchmarks.femm.fake import FakeFemm
    d = api.load(REF_I)
    r = check(d, "current", "coarse", 15.0, FakeFemm(d), out=tmp_path, log=lambda *_: None, I_A_rms=25, gamma_deg=35)
    assert r["pass"] and r["worst_pct"] < 1e-9 and r["report"].exists()
    T = [row for row in r["rows"] if row[0].startswith("torque, gap")][0]
    assert T[1] == pytest.approx(T[3], rel=1e-9) and T[1] > 0          # exported = MEC, motoring
