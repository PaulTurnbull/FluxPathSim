"""WP08: winding layout, winding factors, tooth turns, periodicity, wire selection (D26), Rs and end turns."""

import json
import math
import random
from pathlib import Path

import numpy as np
import pytest

from fluxpathsim import materials
from fluxpathsim.model import MotorDesign, check, derived, machine_sector
from fluxpathsim.winding import (AWG_TABLE, MAX_STRAND_AWG, MAX_STRANDS, MU0, ConductorType, RoundWireAWG, WireChoice,
                             awg_area_mm2, awg_diameter_mm, awg_heavy_od_mm, build_layout, heavy_build_increase_mm,
                             tooth_turns)

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"

# (Q, poles, layers, pitch, kw1 textbook) — distributed: kd x kp; concentrated: published tables
# (e.g. Meier 2008, Bianchi & Bolognani 2006 / Salminen); single-layer FSCW 12/10: 0.966.
KW_TABLE = [
    (9, 6, 2, 1, 0.8660),     # FSCW
    (12, 8, 2, 1, 0.8660),    # FSCW
    (12, 10, 2, 1, 0.9330),   # FSCW
    (12, 14, 2, 1, 0.9330),   # FSCW
    (9, 8, 2, 1, 0.9452),     # FSCW
    (9, 10, 2, 1, 0.9452),    # FSCW
    (18, 16, 2, 1, 0.9452),   # FSCW
    (12, 10, 1, 1, 0.9659),   # FSCW single layer
    (24, 4, 2, 5, 0.9330),    # q = 2, 5/6 pitch: 0.9659 x 0.9659
    (48, 8, 2, 5, 0.9330),
    (36, 4, 2, 7, 0.9019),    # q = 3, 7/9 pitch: 0.9598 x 0.9397
    (48, 8, 1, 6, 0.9659),    # Prius: q = 2 single layer full pitch
    (36, 6, 1, 6, 0.9659),
    (12, 4, 2, 3, 1.0000),    # q = 1 full pitch
]


@pytest.fixture(scope="module")
def ref_i():
    return MotorDesign.load(BENCH / "ref_i_oilpump.ipm.json")


@pytest.fixture(scope="module")
def ref_v():
    return MotorDesign.load(BENCH / "ref_v_prius2004.ipm.json")


def _mod(d, group, **kw):
    data = json.loads(d.to_json())
    data[group].update(kw)
    return MotorDesign.model_validate(data)


# ---- layout and winding factors ----------------------------------------------------------------

@pytest.mark.parametrize("Q, poles, layers, y, kw", KW_TABLE)
def test_winding_factor_textbook(Q, poles, layers, y, kw):
    assert build_layout(Q, poles, layers, y).winding_factor() == pytest.approx(kw, abs=5e-5)


def test_pitch_and_distribution_factors_split():
    lay = build_layout(36, 4, 2, 7)
    assert lay.pitch_factor() == pytest.approx(math.sin(math.radians(70)))
    assert lay.distribution_factor() == pytest.approx(0.5 / (3 * math.sin(math.radians(10))))


@pytest.mark.parametrize("Q, poles, layers, y, kw", KW_TABLE)
def test_phase_balance(Q, poles, layers, y, kw):
    lay = build_layout(Q, poles, layers, y)
    counts = [int(np.abs(lay.C[m]).sum()) for m in range(3)]
    assert counts[0] == counts[1] == counts[2] and all(int(lay.C[m].sum()) == 0 for m in range(3))
    a, b, c = (lay.phasor(m) for m in range(3))
    assert b == pytest.approx(a * np.exp(2j * math.pi / 3)) and c == pytest.approx(a * np.exp(-2j * math.pi / 3))
    assert np.all(np.abs(lay.C).sum(axis=0) == 1)                # every coil-side position used exactly once


@pytest.mark.parametrize("Q, poles, layers, y, kw", KW_TABLE)
def test_periodicity_matches_sector_rule(Q, poles, layers, y, kw):
    lay, sec = build_layout(Q, poles, layers, y), machine_sector(Q, poles)
    assert lay.period() == (sec.slots, sec.antiperiodic)


def test_unbalanced_combination_rejected():
    with pytest.raises(ValueError, match="balanced"):
        build_layout(12, 6, 2, 1)                                 # q = 2/3, Q/t = 4: no balanced winding


def test_prius_slot_sequence():
    """q = 2: belts of two slots in the order +A -C +B -A +C -B (cyclic; the +A belt holds slots 47 and 0)."""
    t = [r[0] for r in build_layout(48, 8, 1, 6).slot_phase_table()]
    k0 = next(k for k in range(48) if t[k] == "+A" and t[k - 1] != "+A")
    seq = (t[k0:] + t[:k0])[:12]
    assert seq == ["+A", "+A", "-C", "-C", "+B", "+B", "-A", "-A", "+C", "+C", "-B", "-B"]


def test_double_layer_arrangement():
    assert build_layout(9, 6, 2, 1).arrangement == "side" and build_layout(24, 4, 2, 5).arrangement == "radial"
    assert build_layout(48, 8, 1, 6).arrangement == "single"


def test_single_layer_coils_pair_at_pitch():
    lay = build_layout(48, 8, 1, 6)
    assert lay.coils_per_phase == 8
    assert all((ret - go) % 48 == 6 for go, ret in lay.coil_slots[0])


def test_subharmonic_of_fscw():
    """12s/10p double layer: strong 1st mechanical harmonic is absent, 5th (working) and 7th present."""
    lay = build_layout(12, 10, 2, 1)
    assert lay.winding_factor(order=5) == pytest.approx(0.933, abs=1e-3)
    assert lay.winding_factor(order=7) == pytest.approx(0.933, abs=1e-3)
    assert lay.winding_factor(order=1) == pytest.approx(0.067, abs=1e-3)


# ---- tooth turns (winding function) -------------------------------------------------------------

def test_tooth_turns_fscw_hand():
    """9s/6p, 15 turns per coil: each phase links its 3 wound teeth with 15 - 5 = 10 turns, others -5."""
    lay = build_layout(9, 6, 2, 1)
    N = tooth_turns(lay, 15, 1)
    for m in range(3):
        assert sorted(np.round(N[m], 9)) == [-5.0] * 6 + [10.0] * 3
    wound = [j for j in range(9) if N[0, j] > 0]
    assert all(lay.C[0, j, 0] == 1 or lay.C[0, (j - 1) % 9].sum() == 1 for j in wound)


@pytest.mark.parametrize("Q, poles, layers, y, kw", KW_TABLE)
def test_tooth_turns_properties(Q, poles, layers, y, kw):
    lay = build_layout(Q, poles, layers, y)
    Nc, a = 7, 1
    N = tooth_turns(lay, Nc, a)
    assert np.allclose(N.sum(axis=1), 0)                        # zero mean over the teeth
    n = lay.C.sum(axis=2) * Nc
    assert np.allclose(np.diff(N, axis=1), n[:, :-1])           # step across slot k = its conductors
    assert np.allclose(tooth_turns(lay, Nc, 2), N / 2)


def test_tooth_turns_fundamental_matches_kw():
    """Fundamental of the tooth winding function: |sum_j N_j e^{j p theta_j}| = Q Nph kw / (pi ... )
    discrete form: = Nph_total kw / (2 sin(p pi / Q)) for teeth at angles j tau."""
    lay = build_layout(48, 8, 1, 6)
    Nc = 9
    N = tooth_turns(lay, Nc, 1)
    th = 2 * math.pi * np.arange(48) / 48
    F = abs(np.sum(N[0] * np.exp(1j * 4 * th)))
    conductors = np.abs(lay.C[0]).sum() * Nc                     # = 2 Nph
    assert F == pytest.approx(conductors * lay.winding_factor() / (2 * math.sin(4 * math.pi / 48)), rel=1e-12)


# ---- AWG wire ------------------------------------------------------------------------------------

@pytest.mark.parametrize("n", [10, 14, 18, 22, 26, 30, 34, 38])
def test_awg_bare_diameter_vs_table(n):
    assert awg_diameter_mm(n) == pytest.approx(AWG_TABLE[n][0], rel=0.005, abs=0.0013)   # table: 0.0001 in


def test_awg_definition_points():
    assert awg_diameter_mm(36) == pytest.approx(0.127) and awg_diameter_mm(-3) == pytest.approx(11.684, rel=1e-3)
    assert awg_diameter_mm(10.5) == pytest.approx(math.sqrt(awg_diameter_mm(10) * awg_diameter_mm(11)))


def test_heavy_build():
    assert awg_heavy_od_mm(18) == pytest.approx(1.095, rel=0.005)
    assert heavy_build_increase_mm(18.5) == pytest.approx(0.5 * (heavy_build_increase_mm(18) +
                                                                 heavy_build_increase_mm(19)))
    assert all(heavy_build_increase_mm(n) > 0 for n in range(10, 41))


@pytest.mark.parametrize("target, label", [(8.474, "4 x AWG 14"), (1.44, "AWG 16"), (0.5, "AWG 20.5"),
                                           (1.6, "AWG 15.5"), (2.0, "AWG 14.5"), (4.2, "2 x AWG 14"),
                                           (2.1, "AWG 14")])
def test_wire_selection_examples(target, label):
    assert RoundWireAWG().select(target).label == label


def test_wire_never_exceeds_target_fuzz():
    rng = random.Random(8)
    sel = RoundWireAWG()
    for _ in range(400):
        t = math.exp(rng.uniform(math.log(0.004), math.log(40)))
        w = sel.select(t)
        if t < awg_area_mm2(40):
            assert w is None
            continue
        assert w.area_cu_mm2 <= t * (1 + 1e-12)
        assert 1 <= w.strands <= MAX_STRANDS and w.gauge >= MAX_STRAND_AWG
        assert w.area_cu_mm2 == pytest.approx(w.strands * awg_area_mm2(w.gauge))
        if any(c[0] >= 0.9 * t for c in sel.candidates(t)):
            assert w.area_cu_mm2 >= 0.9 * t - 1e-12
        else:                                                   # nothing reaches 90 %: largest area
            assert w.area_cu_mm2 == pytest.approx(max(c[0] for c in sel.candidates(t)))
        fewer = [c for c in sel.candidates(t) if c[1] < w.strands and c[0] >= 0.9 * t]
        assert not fewer                                        # fewest strands rule


def test_conductor_type_is_pluggable_and_ac_hook(ref_i):
    class Bar(ConductorType):
        name = "rectangular bar (test)"

        def select(self, target):
            return WireChoice("bar", "2x3 mm", 0, 1, 0, 0, 0.8 * target, 0.9 * target)

    from fluxpathsim.model import winding_inputs
    from fluxpathsim.winding import analyse
    der = derived(ref_i)
    r = analyse(winding_inputs(ref_i, der.stator, der.wt_mm), conductor=Bar())
    assert r.wire.kind == "bar" and r.fill_achieved == pytest.approx(0.8 * 0.4)
    assert RoundWireAWG().ac_factor(r.wire, 1000.0) == 1.0


# ---- reference motors: turns, wire, end turns, Rs ------------------------------------------------

def test_ref_turns(ref_i, ref_v):
    wi, wv = derived(ref_i).winding, derived(ref_v).winding
    assert (wi.turns_per_coil, wi.conductors_per_slot, wi.layout.coils_per_phase) == (15, 30, 3)
    assert (wv.turns_per_coil, wv.conductors_per_slot, wv.layout.coils_per_phase) == (9, 9, 8)
    assert wv.kw1 == pytest.approx(0.9659, abs=1e-4) and wi.kw1 == pytest.approx(0.8660, abs=1e-4)


def test_target_area_and_fill(ref_i, ref_v):
    for d in (ref_i, ref_v):
        der = derived(d)
        r = der.winding
        assert r.target_area_mm2 == pytest.approx(d.winding.kfill * der.slot_area_mm2 / r.conductors_per_slot)
        assert r.fill_achieved <= d.winding.kfill + 1e-12
        assert r.fill_achieved == pytest.approx(r.wire.area_cu_mm2 * r.conductors_per_slot / der.slot_area_mm2)


def test_end_turn_rules_hand(ref_i, ref_v):
    dv = derived(ref_v)
    sp, r = dv.stator.slot, dv.winding
    y_m = (sp.wedge_corner[1] + sp.y_bottom) / 2
    depth = sp.y_bottom - sp.wedge_corner[1]
    assert r.l_end_mm == pytest.approx(2 * 0.25 * depth + math.pi / 2 * 6 * 2 * math.pi * y_m / 48)
    di = derived(ref_i)
    spi = di.stator.slot
    y_mi = (spi.wedge_corner[1] + spi.y_bottom) / 2
    w_c = di.stator.inputs.half_width(y_mi)                      # half the slot width: side-by-side coil sides
    assert di.winding.l_end_mm == pytest.approx(9.0 + math.pi * w_c / 2)
    assert r.mlt_mm == pytest.approx(2 * (83.56 + r.l_end_mm))


def test_rs_hand(ref_v):
    r = derived(ref_v).winding
    rho = materials.library().conductor("copper").resistivity(100.0)
    assert r.Rs_ohm == pytest.approx(rho * 72 * r.mlt_mm * 1e-3 / (r.wire.area_cu_mm2 * 1e-6))
    assert 0.06 < r.Rs_ohm < 0.12                                 # Prius-class phase resistance


def test_l_end_and_current_density_hand(ref_v):
    r = derived(ref_v).winding
    assert r.L_end_H == pytest.approx((2 / 4) * MU0 * 72 ** 2 * 2 * r.l_end_mm * 1e-3 * 0.3)
    assert r.J_rms_A_mm2 == pytest.approx(ref_v.operating.Imax_A / math.sqrt(2) / r.wire.area_cu_mm2)


def test_overrides(ref_v):
    d = _mod(ref_v, "overrides", end_turn_length_mm=100.0, Rs_ohm=0.05)
    r = derived(d).winding
    assert (r.l_end_mm, r.l_end_source, r.Rs_ohm, r.Rs_source) == (100.0, "override", 0.05, "override")
    assert r.mlt_mm == pytest.approx(2 * (83.56 + 100.0))


def test_parallel_paths_and_aluminium(ref_v):
    r1 = derived(ref_v).winding
    r2 = derived(_mod(ref_v, "winding", a=2, Nph=36)).winding        # same conductors per slot
    assert r2.turns_per_coil == r1.turns_per_coil and r2.Rs_ohm == pytest.approx(r1.Rs_ohm / 4)
    r3 = derived(_mod(ref_v, "materials", conductor="aluminium")).winding
    lib = materials.library()
    assert r3.Rs_ohm / r1.Rs_ohm == pytest.approx(lib.conductor("aluminium").resistivity(100) /
                                                  lib.conductor("copper").resistivity(100))


# ---- validation ------------------------------------------------------------------------------------

def _errs(d):
    return {(i.level, i.field) for i in check(d)}


def test_turns_not_divisible(ref_i):
    assert ("error", "winding.Nph") in _errs(_mod(ref_i, "winding", Nph=46))
    assert derived(_mod(ref_i, "winding", Nph=46)).winding is None


def test_parallel_paths_not_dividing(ref_i):
    assert ("error", "winding.a") in _errs(_mod(ref_i, "winding", a=2))


def test_gross_fill_warning(ref_i):
    assert ("warning", "winding.kfill") in _errs(_mod(ref_i, "winding", kfill=0.85))


def test_reference_designs_clean(ref_i, ref_v):
    assert [i for i in check(ref_i) if "stamping" not in i.message] == [] and check(ref_v) == []   # D121
