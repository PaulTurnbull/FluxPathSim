"""WP31 (D108): bar (hairpin) stator - parallel slot, tapered teeth, hairpin layers, bars, MEC, drawing, window.

Terms (Paul, D108): a hairpin layer is one row of hairpins = 2 bars per slot; L layers give z = 2 L conductors per
slot, Nph = Q z / (6 a)."""
import dataclasses
import math
import os
from pathlib import Path

import numpy as np
import pytest

from fluxpathsim import api
from fluxpathsim.geometry.stator import (BODY_SEGMENTS, ParallelSlot, build_stator, check_stator, polygon_area,
                                     stator_inputs)
from fluxpathsim.mec import builder as B
from fluxpathsim.mec import machine as M
from fluxpathsim.model import check, derived
from fluxpathsim.winding import build_layout

PRIUS = "benchmarks/ref_v_prius2004.ipm.json"
T30 = math.tan(math.radians(30))


@pytest.fixture(scope="module")
def prius():
    return api.load(PRIUS)


def bar_design(base, L=2, pitch=5, **kw):
    e = base.model_copy(deep=True)
    e.stator.slot_type, e.stator.wt_mm = "bar", None
    e.winding.hairpin_layers, e.winding.coil_pitch_slots = L, pitch
    for k, v in kw.items():
        grp, name = k.split("__")
        setattr(getattr(e, grp), name, v)
    e.winding.Nph = 2 * e.stator.Q * L // (6 * e.winding.a)
    return e


SI = stator_inputs(269, 161.9, 83.56, 48, 0.0, 11.21, 1.88, 1.0, bs=5.0)


# ---- geometry ------------------------------------------------------------------------------------------------------

def test_parallel_slot_by_hand():
    s = SI
    g = build_stator(s)
    sp = g.slot
    y_t = s.Ri + s.hto
    y_w = y_t + (s.bs / 2 - s.bso / 2) * T30
    y_b = s.Ro - s.hy
    assert sp.wedge_corner == pytest.approx((2.5, y_w), abs=1e-12)
    assert sp.bottom_corner == pytest.approx((2.5, y_b), abs=1e-12)
    assert sp.area_winding == pytest.approx(s.bs * (y_b - y_w), rel=1e-12)
    assert sp.area_wedge == pytest.approx((s.bso + s.bs) / 2 * (y_w - y_t), rel=1e-12)
    a = s.tau / 2
    assert g.wt_min_mm == pytest.approx(2 * y_w * math.sin(a) - s.bs * math.cos(a), rel=1e-9)
    assert g.wt_min_mm == pytest.approx(ParallelSlot().wt_min(s), rel=1e-12)
    # the stator still tiles the annulus exactly
    tot = s.Q * (g.tooth_tip.area_mm2 + g.tooth_body.area_mm2 + g.yoke.area_mm2 + sp.area_total)
    assert tot == pytest.approx(math.pi * (s.Ro ** 2 - s.Ri ** 2), rel=1e-12)


def test_tapered_body_equivalent_width():
    g = build_stator(SI)
    side = g.tooth_side_local
    s_tip, s_c = SI.Ri + g.tooth_tip.length_mm, float(side[3, 1])
    w0, w1 = g.wt_min_mm, 2 * float(side[3, 0])                 # linear taper along the tooth centreline
    l = s_c - s_tip
    exact = l * (w1 - w0) / l / math.log(w1 / w0)                # l / integral(ds / w), w linear in s
    assert g.tooth_body.width_mm == pytest.approx(exact, rel=1e-5)
    assert len(g.body_segments) == BODY_SEGMENTS
    assert sum(r.length_mm for r in g.body_segments) == pytest.approx(l, rel=1e-12)
    assert sum(r.area_mm2 for r in g.body_segments) == pytest.approx(g.tooth_body.area_mm2, rel=1e-9)
    widths = [r.width_mm for r in g.body_segments]
    assert widths == sorted(widths) and w0 < widths[0] and widths[-1] < w1     # narrow at the tip end
    series = l / sum(r.length_mm / r.width_mm for r in g.body_segments)
    assert series == pytest.approx(g.tooth_body.width_mm, rel=1e-5)


def test_round_wire_stator_unchanged():
    s = dataclasses.replace(SI, wt=5.69, bs=None)
    g = build_stator(s)
    assert g.body_segments == () and g.tooth_body.width_mm == 5.69 and g.wt_min_mm == 5.69


def test_open_bar_slot_and_errors():
    g = build_stator(dataclasses.replace(SI, bso=6.0))           # opening wider than the slot: open slot
    assert g.slot.opening_width == pytest.approx(5.0) and g.slot.area_wedge == pytest.approx(0, abs=1e-9)
    assert any(i.field == "stator.bso_mm" and i.level == "warning" for i in check_stator(dataclasses.replace(SI, bso=6.0)))
    bad = check_stator(dataclasses.replace(SI, bs=10.6))         # slot pitch at the bore 10.596 mm
    assert bad and bad[0].field == "stator.bs_mm" and "slot pitch" in bad[0].message
    assert ParallelSlot().wt_min(dataclasses.replace(SI, bs=10.5)) > 0.3   # the wedge keeps the tooth top open


# ---- layout -------------------------------------------------------------------------------------------------------

def test_one_hairpin_layer_is_the_double_layer_winding():
    for args in [(48, 8, 5), (48, 8, 6), (72, 8, 8), (36, 4, 7), (12, 10, 1)]:
        Q, poles, y = args
        assert np.array_equal(build_layout(Q, poles, 1, y, bar=True).C, build_layout(Q, poles, 2, y).C)


@pytest.mark.parametrize("Q,poles,L,pitch,kw", [
    (48, 8, 2, 5, math.sin(5 / 6 * math.pi / 2) * 0.5 / (2 * math.sin(math.pi / 12))),       # 4 bars, 5/6
    (48, 8, 2, 6, 0.5 / (2 * math.sin(math.pi / 12))),                                      # full pitch
    (72, 8, 3, 8, math.sin(8 / 9 * math.pi / 2) * 0.5 / (3 * math.sin(math.pi / 18))),      # 6 bars, 8/9
    (72, 8, 4, 7, math.sin(7 / 9 * math.pi / 2) * 0.5 / (3 * math.sin(math.pi / 18))),      # 8 bars, 7/9
])
def test_hairpin_winding_factors_textbook(Q, poles, L, pitch, kw):
    lay = build_layout(Q, poles, L, pitch, bar=True)
    assert lay.positions == 2 * L and lay.coils_per_phase == Q * L // 3
    assert lay.winding_factor() == pytest.approx(kw, abs=1e-12)


def test_crown_connections_cover_every_bar():
    lay = build_layout(48, 8, 3, 5, bar=True)
    for m in range(3):
        ends = [(g, pg) for g, pg, r, pr, e in lay.connections[m]] + [(r, pr) for g, pg, r, pr, e in lay.connections[m]]
        assert len(set(ends)) == len(ends) == int(abs(lay.C[m]).sum())
        for g, pg, r, pr, e in lay.connections[m]:
            assert e == "crown" and pr == pg + 1 and (r - g) % 48 == 5 and lay.C[m, g, pg] == -lay.C[m, r, pr] != 0


# ---- design: bars, turns, checks ------------------------------------------------------------------------------------

def test_bar_defaults_fill_the_slot(prius):
    e = bar_design(prius, L=2)
    der = derived(e)
    w, b = der.winding, der.winding.bars
    depth = w.inputs.winding_depth_mm
    assert der.bs_source == "default" and der.wt_source == "from slot width" and der.wt_mm == der.stator.wt_min_mm
    assert b.n_bars == 4 == w.conductors_per_slot and w.turns_per_coil == 1
    assert b.width_mm == pytest.approx(der.bs_mm - 2 * 0.25 - 2 * 0.12, abs=1e-12)
    assert b.build_mm == pytest.approx(depth, rel=1e-12)
    assert w.fill_achieved == pytest.approx(4 * b.width_mm * b.height_mm / der.slot_area_mm2, rel=1e-12)
    assert w.J_rms_A_mm2 == pytest.approx(e.operating.Imax_A / math.sqrt(2) / (b.width_mm * b.height_mm))
    assert not [i for i in check(e) if i.level == "error"]


def test_bar_turns_rule_and_fit_errors(prius):
    e = bar_design(prius, L=2)
    e.winding.Nph = 30
    err = [i for i in check(e) if i.level == "error"]
    assert len(err) == 1 and err[0].field == "winding.Nph" and "= 32 for 2 hairpin layers" in err[0].message
    e = bar_design(prius, L=2, winding__bar_height_mm=8.0)
    assert [i.field for i in check(e) if i.level == "error"] == ["winding.bar_height_mm"]
    e = bar_design(prius, L=2, winding__bar_width_mm=5.0)
    assert [i.field for i in check(e) if i.level == "error"] == ["winding.bar_width_mm"]
    e = bar_design(prius, L=4, winding__a=2)
    assert e.winding.Nph == 32 and not [i for i in check(e) if i.level == "error"]
    assert derived(e).winding.bars.n_bars == 8


def test_slot_leakage_closed_forms():
    g = build_stator(SI)
    h = g.slot.y_bottom - g.slot.wedge_corner[1]
    full = B.slot_leakage_coefficients(g.slot, n=20001, stack=(0.0, h))
    assert full["winding"] == pytest.approx(h / (3 * SI.bs), rel=1e-6)
    part = B.slot_leakage_coefficients(g.slot, n=20001, stack=(0.5, 0.5 + 0.6 * h))
    assert part["winding"] == pytest.approx(0.6 * h / (3 * SI.bs) + (h - 0.5 - 0.6 * h) / SI.bs, rel=1e-5)
    assert B.slot_leakage_coefficients(g.slot) == B.slot_leakage_coefficients(g.slot, stack=None)


# ---- MEC ---------------------------------------------------------------------------------------------------------

def test_mec_tapered_body_and_noload_scaling(prius):
    e = bar_design(prius, L=2)
    sp = B.build_stator_part(e)
    names = {b.name for b in sp.net.branches}
    assert {"body0", "body0_1", "body0_2"} <= names and "body0_3" not in names
    sp, rp = M.machine_parts(e)
    nl = M.no_load(sp, rp, n=12)
    sol_fluxes = nl.psi_1
    e4 = bar_design(prius, L=4)
    sp4, rp4 = M.machine_parts(e4)
    assert M.no_load(sp4, rp4, n=12).psi_1 == pytest.approx(2 * sol_fluxes, rel=1e-9)   # twice the turns
    assert "s.B0_1" in sp.info["xy"]


@pytest.mark.slow
def test_bar_design_runs(prius):
    from fluxpathsim_gui.run import RunSettings
    e = bar_design(prius, L=2)
    e.operating.Imax_A = 353.55 * 72 / 32                   # same ampere-turns as the round-wire Prius
    r = api.run(e, RunSettings(grid_points=11, n_theta=3).options())
    assert 300 < r.rated.T_shaft < 420 and r.masses.winding_kg > 0
    assert r.machine.Rs_ohm == pytest.approx(derived(e).winding.Rs_ohm)


# ---- drawing, exports, window ------------------------------------------------------------------------------------

def test_bars_drawn_and_exported(prius, tmp_path):
    from matplotlib.path import Path as MplPath
    from fluxpathsim.geometry.draw import motor_patches
    from fluxpathsim.geometry.dxf import export_dxf
    from fluxpathsim.femm.export import export_femm
    e = bar_design(prius, L=3)
    der = derived(e)
    bars = [p for p in motor_patches(der.stator, der.rotor, bars=der.winding.bars) if p.region == "winding"]
    assert len(bars) == 48 * 6 and bars[0].key == "stator.winding[0][0]"
    slot0 = MplPath(der.stator.slot_polygon(0))
    assert all(slot0.contains_point(pt) for p in bars[:6] for pt in p.polygon * 0.9999 + p.polygon.mean(0) * 1e-4)
    assert sum(abs(polygon_area(p.polygon)) for p in bars) == pytest.approx(
        48 * 6 * der.winding.bars.width_mm * der.winding.bars.height_mm, rel=1e-9)
    # nearest the opening first
    r = [np.hypot(*p.polygon.mean(0)) for p in bars[:6]]
    assert r == sorted(r)
    out = export_dxf(e, tmp_path / "bar.dxf", parts=("winding",))
    assert out is not None
    res = export_femm(e, tmp_path / "bar.fem", "noload")         # WP33: bar stators export
    assert res.fem_path.exists() and res.counts["block_labels"] > 48 * 6


def test_window_bar_inputs(tmp_path, monkeypatch):
    monkeypatch.setenv("FLUXPATHSIM_CONFIG_DIR", str(tmp_path / "cfg"))
    from fluxpathsim_gui.viewmodel import MainViewModel
    vm = MainViewModel()
    vm.new_from_template("traction")
    doc = vm.doc
    assert doc.enabled("stator.wt_mm") and not doc.enabled("stator.bs_mm")
    doc.set_value("stator.slot_type", "bar")
    assert not doc.enabled("stator.wt_mm") and not doc.enabled("winding.Nph") and not doc.enabled("winding.layers")
    assert doc.enabled("winding.hairpin_layers") and doc.enabled("stator.bs_mm")
    assert doc.value("winding.Nph") == 32                       # 48 slots, 2 hairpin layers, a = 1
    doc.set_value("winding.hairpin_layers", 3)
    assert doc.value("winding.Nph") == 48
    doc.set_value("winding.a", 2)
    assert doc.value("winding.Nph") == 24 and doc.can_run
    assert doc.auto_value("stator.bs_mm") == derived(doc.design).bs_mm
    labels = [r[0] for r in vm.derived_rows("winding")]
    assert "Hairpins per phase (one turn each)" in labels and "Radial build / depth below wedge" in labels
    assert vm.select_region("stator.winding[3][1]") == "winding.bar_width_mm"
    assert vm.select_region("stator.tooth_body[3]") == "stator.bs_mm"


# ---- fuzz ----------------------------------------------------------------------------------------------------------

def _fuzz(n, seed):
    rng = np.random.default_rng(seed)
    built = 0
    for _ in range(n):
        Q = int(rng.choice([24, 36, 48, 54, 72, 96]))
        Dsi = float(rng.uniform(60, 250))
        Dso = Dsi * float(rng.uniform(1.25, 1.8))
        pitch = math.pi * Dsi / Q
        s = stator_inputs(Dso, Dsi, 50, Q, 0.0, float(rng.uniform(3, 0.3 * (Dso - Dsi))),
                          float(rng.uniform(0.5, 1.2) * pitch * 0.5), float(rng.uniform(0.3, 2.5)),
                          bs=float(rng.uniform(0.2, 0.9) * pitch))
        if any(i.level == "error" for i in check_stator(s)):
            continue
        g = build_stator(s)
        built += 1
        assert g.wt_min_mm > 0.3 and all(r.width_mm > 0 and r.length_mm > 0 for r in g.body_segments)
        tot = s.Q * (g.tooth_tip.area_mm2 + g.tooth_body.area_mm2 + g.yoke.area_mm2 + g.slot.area_total)
        assert tot == pytest.approx(math.pi * (s.Ro ** 2 - s.Ri ** 2), rel=1e-9)
        assert g.yoke.width_mm > 0 and g.tooth_tip.width_mm > 0
    return built


def test_bar_stator_fuzz_quick():
    assert _fuzz(50, 1) > 10


@pytest.mark.slow
def test_bar_stator_fuzz_500():
    assert _fuzz(500, 31) > 150


# ---- window: way back to round wire (Paul, 2026-11-19) ---------------------------------------------------------------
def test_slot_choice_on_winding_tab_and_round_trip_keeps_nph():
    from fluxpathsim_gui.document import DesignDocument
    from fluxpathsim_gui.forms import build_tabs, tab_of
    for topo in ("I", "V"):
        tabs = build_tabs(topo)
        assert tabs["winding"].fields[0].path == "stator.slot_type"
        assert "stator.slot_type" in [f.path for f in tabs["stator"].fields]
    assert tab_of("stator.slot_type") == "stator"
    doc = DesignDocument.open(Path(__file__).parents[1] / "fluxpathsim_gui/templates/ref_v_prius2004.ipm.json")
    nph = doc.value("winding.Nph")
    doc.set_value("stator.slot_type", "bar")
    assert doc.value("winding.Nph") == 32 and not doc.enabled("winding.layers")
    doc.set_value("stator.slot_type", "round_wire")
    assert doc.value("winding.Nph") == nph and doc.enabled("winding.layers") and doc.enabled("stator.slot_type")


def test_bar_default_full_pitch_and_two_phase_slot_warning(prius):
    """D110 (Paul): production hairpin stators keep one phase per slot; short pitch ('stagger') is warned."""
    e = bar_design(prius, L=2, pitch=None)
    C = derived(e).winding.layout.C
    assert ((abs(C).sum(axis=2) > 0).sum(axis=0) > 1).sum() == 0
    assert not [i for i in check(e) if i.field == "winding.coil_pitch_slots"]
    e = bar_design(prius, L=2, pitch=5)
    msgs = [i for i in check(e) if i.field == "winding.coil_pitch_slots"]
    assert len(msgs) == 1 and msgs[0].level == "warning" and "24 of 48" in msgs[0].message
    assert not [i for i in check(bar_design(prius, L=2, pitch=6)) if i.field == "winding.coil_pitch_slots"]


# ---- D114: up to 6 hairpin layers (12 bars per slot) -----------------------------------------------------------------

def test_up_to_six_hairpin_layers(prius):
    """D114 (Paul): large traction motors can have 10 conductors per slot, so hairpin layers now go to 6 (12 bars)."""
    import json

    from fluxpathsim.winding import MAX_HAIRPIN_LAYERS
    from fluxpathsim_gui.document import DesignDocument
    from fluxpathsim_gui.forms import CHOICE_LABELS

    assert MAX_HAIRPIN_LAYERS == 6
    for L in (5, 6):
        lay = build_layout(48, 8, L, 6, bar=True)
        assert lay.positions == 2 * L and lay.winding_factor() == pytest.approx(build_layout(48, 8, 2, 6).winding_factor())
        assert len(lay.connections[0]) == 48 * L // 3                                # hairpins per phase
    with pytest.raises(ValueError, match="1 to 6 hairpin layers"):
        build_layout(48, 8, 7, 6, bar=True)
    e = bar_design(prius, L=5, pitch=6, winding__a=2)
    assert e.winding.Nph == 40 and not [i for i in check(e) if i.level == "error"]
    w = derived(e).winding
    assert w.bars.n_bars == 10 == w.conductors_per_slot and w.bars.build_mm <= w.inputs.winding_depth_mm + 1e-9
    assert w.ac.n_bars == 10 and len(w.ends.crown_mm) == 5
    with pytest.raises(Exception):
        bar_design(prius, L=7, pitch=6)                                            # schema: Literal 1-6
    assert CHOICE_LABELS["winding.hairpin_layers"][5] == "5 (10 bars per slot)"
    doc = DesignDocument(json.loads(bar_design(prius, L=2, pitch=6).to_json()))
    doc.set_value("winding.hairpin_layers", 6)
    assert doc.value("winding.Nph") == 96 and doc.can_run
