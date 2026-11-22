"""WP32 (D112): hairpin electrical model - end turns, Rs, end leakage, AC copper loss (Dowell), FEMM slot check.

Plan v1.1 §5 WP32 tests (T0): AC factor vs the Dowell closed form for 1-8 layers; limits (xi -> 0 gives 1, large xi
the skin-effect asymptote); the loss model includes it only for bars; Rs and end length vs a hand calculation for a
48-slot / 8-bar case; T1 + golden guard (round-wire designs do not move: tests/test_golden_v1.py).
"""

from __future__ import annotations

import json
import math

import numpy as np
import pytest

from fluxpathsim import api
from fluxpathsim.losses import EXCLUDED, EXCLUDED_BAR, LossModel
from fluxpathsim.model import check, derived
from fluxpathsim.winding import (HAIRPIN_EXIT_MM, HAIRPIN_LEG_GAP_MM, LAMBDA_END, LAMBDA_END_BAR, MU0, BarACModel,
                             BarStack, build_layout, dowell_phi, dowell_psi)

PRIUS = "benchmarks/ref_v_prius2004.ipm.json"
REF_I = "benchmarks/ref_i_oilpump.ipm.json"


@pytest.fixture(scope="module")
def prius():
    return api.load(PRIUS)


def bar_design(base, L=4, pitch=None, a=None, **kw):
    """A bar (hairpin) version of a design: full pitch by default, Nph from the hairpin rule."""
    e = base.model_copy(deep=True)
    e.stator.slot_type, e.stator.wt_mm = "bar", None
    e.winding.hairpin_layers = L
    e.winding.coil_pitch_slots = pitch or e.stator.Q // e.winding.poles
    if a is not None:
        e.winding.a = a
    for k, v in kw.items():
        grp, name = k.split("__")
        setattr(getattr(e, grp), name, v)
    e.winding.Nph = 2 * e.stator.Q * L // (6 * e.winding.a)
    return e


# ---- Dowell ---------------------------------------------------------------------------------------------------------

def _phi(x):
    return x * (math.sinh(2 * x) + math.sin(2 * x)) / (math.cosh(2 * x) - math.cos(2 * x))


def _psi(x):
    return 2 * x * (math.sinh(x) - math.sin(x)) / (math.cosh(x) + math.cos(x))


def _model(n, h=3.0, w=4.0, bs=5.0, rho=2.2e-8, I=None):
    I = np.ones((1, n), complex) if I is None else np.asarray(I, complex)[None, :]
    return BarACModel(h, w, bs, rho, I, np.array([1.0]))


@pytest.mark.parametrize("n", range(1, 9))
def test_ac_factor_matches_dowell_closed_form(n):
    m = _model(n)
    for f in (50.0, 400.0, 1500.0, 5000.0):
        x = float(m.xi(f))
        assert x == pytest.approx(3.0 / (math.sqrt(2.2e-8 / (math.pi * f * MU0)) * 1e3) * math.sqrt(4 / 5), rel=1e-12)
        want = [_phi(x) + k * (k - 1) * _psi(x) for k in range(1, n + 1)]          # k = 1 at the slot bottom
        assert m.layer_factors(f) == pytest.approx(want, rel=1e-10)
        assert float(m.factor(f)) == pytest.approx(_phi(x) + (n * n - 1) / 3 * _psi(x), rel=1e-10)


def test_ac_factor_limits():
    m = _model(6)
    assert m.layer_factors(1e-6) == pytest.approx(np.ones(6), abs=1e-12)          # xi -> 0: DC
    assert float(m.factor(0.0)) == pytest.approx(1.0, abs=1e-12)
    # series branch and closed form agree where they meet
    for x in (0.049, 0.051):
        assert float(dowell_phi(x)) == pytest.approx(_phi(x) if x >= 0.05 else 1 + 4 * x ** 4 / 45, rel=1e-9)
        assert float(dowell_psi(x)) == pytest.approx(x ** 4 / 3, rel=1e-3)
    # large xi: phi -> xi, psi -> 2 xi, so bar k -> xi (1 + 2 k (k - 1)) (skin-effect asymptote)
    f = 1e8
    x = float(m.xi(f))
    assert x > 40
    k = np.arange(1, 7)
    assert m.layer_factors(f) == pytest.approx(x * (1 + 2 * k * (k - 1)), rel=1e-6)
    assert np.all(np.isfinite(m.layer_factors(1e12)))


def test_general_phase_form_matches_field_formula():
    """Mixed phases in a slot: R_ac/R_dc = xi [(|H1|^2 + |H2|^2) F - 4 Re(H1 H2*) G] / |I|^2, H1 = currents below."""
    rng = np.random.default_rng(3)
    I = np.exp(1j * rng.uniform(0, 2 * np.pi, 6)) * rng.uniform(0.5, 1.5, 6)
    m = _model(6, I=I)
    f = 700.0
    x = float(m.xi(f))
    F = (math.sinh(2 * x) + math.sin(2 * x)) / (math.cosh(2 * x) - math.cos(2 * x))
    G = (math.sinh(x) * math.cos(x) + math.cosh(x) * math.sin(x)) / (math.cosh(2 * x) - math.cos(2 * x))
    S = np.concatenate([[0], np.cumsum(I)[:-1]])
    want = x * ((abs(S) ** 2 + abs(S + I) ** 2) * F - 4 * np.real(S * np.conj(S + I)) * G) / abs(I) ** 2
    assert m.layer_factors(f) == pytest.approx(want, rel=1e-9)


def test_slot_patterns_from_layout():
    st = BarStack(8, 4.0, 2.0, 0.1, 0.25, "input", "input")
    full = BarACModel.from_layout(build_layout(48, 8, 4, 6, bar=True), st, 5.0, 2.2e-8)
    assert full.weights.tolist() == [48.0] and np.allclose(full.currents, 1.0)    # one phase per slot (D110)
    short = BarACModel.from_layout(build_layout(48, 8, 4, 5, bar=True), st, 5.0, 2.2e-8)
    assert sorted(short.weights.tolist()) == [24.0, 24.0]                          # half the slots hold two phases
    # two phases 60 degrees apart in alternate bars lose less than in-phase bars (field partly cancels)
    assert float(short.factor(800.0)) < float(full.factor(800.0))


# ---- end turns, Rs, end leakage -------------------------------------------------------------------------------------

def test_hairpin_end_turns_and_rs_by_hand(prius):
    """48 slots / 8 poles / 8 bars (4 hairpin layers), full pitch 6, a = 2 (a traction-motor hairpin stator)."""
    e = bar_design(prius, L=4, a=2)
    assert not [i for i in check(e) if i.level == "error"]
    der = derived(e)
    w, b = der.winding, der.winding.bars
    sp = der.stator.slot
    r_bottom = sp.y_bottom
    assert w.inputs.r_mid_mm + w.inputs.winding_depth_mm / 2 == pytest.approx(r_bottom, abs=1e-9)
    w_ins = b.width_mm + 2 * b.enamel_mm
    l_ext = 2 * w_ins + 2.0
    y, Q = 6, 48
    crowns, welds = [], []
    for k in range(4):
        d0 = b.liner_mm + (8 - 1 - 2 * k + 0.5) * b.pitch_mm             # centre heights above the slot bottom
        d1 = b.liner_mm + (8 - 1 - (2 * k + 1) + 0.5) * b.pitch_mm
        r = r_bottom - (d0 + d1) / 2
        tau = 2 * math.pi * r / Q
        sa = (w_ins + 1.0) / tau
        leg = y * tau / 2 / math.sqrt(1 - sa * sa)
        crowns.append(2 * l_ext + 2 * leg + math.pi / 2 * b.pitch_mm)
        welds.append(2 * l_ext + 2 * leg + 10.0)
    l_end = (np.mean(crowns) + np.mean(welds)) / 2
    assert w.ends.l_ext_mm == pytest.approx(l_ext) and w.ends.l_ext_source == "default"
    assert w.ends.crown_mm == pytest.approx(crowns, rel=1e-12) and w.ends.weld_mm == pytest.approx(welds, rel=1e-12)
    assert w.l_end_mm == pytest.approx(l_end, rel=1e-12) and w.l_end_source == "hairpin rule"
    mlt = 2 * (e.stator.L_mm + l_end)
    rho = w.inputs.resistivity_ohm_m
    Rs = rho * 32 * mlt * 1e-3 / (2 * b.width_mm * b.height_mm * 1e-6)
    assert w.mlt_mm == pytest.approx(mlt) and w.Rs_ohm == pytest.approx(Rs, rel=1e-12)
    assert w.lambda_end == LAMBDA_END_BAR == 0.12 and w.lambda_end_source == "default"
    assert w.L_end_H == pytest.approx(2 / 4 * MU0 * 32 ** 2 * 2 * l_end * 1e-3 * 0.12, rel=1e-12)
    # plausible numbers: legs twisted 20-35 deg, ends about the core length
    assert all(20 < a < 35 for a in w.ends.alpha_deg)
    assert 0.8 * e.stator.L_mm < l_end < 1.8 * e.stator.L_mm


def test_end_turn_inputs(prius):
    base = derived(bar_design(prius, L=4, a=2)).winding
    w = derived(bar_design(prius, L=4, a=2, winding__hairpin_leg_ext_mm=base.ends.l_ext_mm + 3.0)).winding
    assert w.ends.l_ext_source == "input"
    assert w.l_end_mm == pytest.approx(base.l_end_mm + 2 * 3.0)                    # 2 legs per end
    w = derived(bar_design(prius, L=4, a=2, winding__hairpin_weld_mm=16.0)).winding
    assert w.ends.weld_mean_mm == pytest.approx(base.ends.weld_mean_mm + 6.0)
    assert w.l_end_mm == pytest.approx(base.l_end_mm + 3.0)                        # mean of crown and weld ends
    w = derived(bar_design(prius, L=4, a=2, overrides__end_turn_length_mm=80.0)).winding
    assert w.l_end_mm == 80.0 and w.l_end_source == "override" and w.ends is not None
    assert w.active_fraction == pytest.approx(prius.stator.L_mm / (prius.stator.L_mm + 80.0))


def test_end_leakage_coefficient_override_every_winding(prius):
    w0 = derived(prius).winding
    assert w0.lambda_end == LAMBDA_END == 0.3 and w0.lambda_end_source == "default"
    e = prius.model_copy(deep=True)
    e.overrides.end_leakage_coeff = 0.15
    w = derived(e).winding
    assert w.lambda_end_source == "override" and w.L_end_H == pytest.approx(w0.L_end_H / 2, rel=1e-12)
    assert w.Rs_ohm == w0.Rs_ohm
    wb = derived(bar_design(prius, L=4, a=2, overrides__end_leakage_coeff=0.24)).winding
    wb0 = derived(bar_design(prius, L=4, a=2)).winding
    assert wb.L_end_H == pytest.approx(2 * wb0.L_end_H, rel=1e-12)


# ---- loss model and performance -------------------------------------------------------------------------------------

def test_round_wire_copper_loss_unchanged(prius):
    w = derived(prius).winding
    assert w.ac is None and w.ends is None and w.Rs_at(1000.0) == w.Rs_ohm
    assert np.all(w.ac_factor([0.0, 100.0, 1000.0]) == 1.0)


@pytest.fixture(scope="module")
def bar_machine(prius):
    from fluxpathsim.performance import PMMachine
    return PMMachine.from_design(bar_design(prius, L=4, a=2))


@pytest.fixture(scope="module")
def ref_i_losses():
    from fluxpathsim.fluxmap import FluxMapSettings, flux_map
    d = api.load(REF_I)
    return LossModel(d, flux_map(d, FluxMapSettings(n_id=5, n_iq=5, n_theta=1)))


def test_loss_model_ac_only_for_bars(bar_machine, ref_i_losses):
    lm = ref_i_losses
    assert not lm.ac_copper and lm.excluded == EXCLUDED
    c = lm.copper(-10.0, 20.0, np.array([0.0, 3000.0, 9000.0]))
    assert np.all(c == 1.5 * lm.Rs * 500.0)
    assert any("AC copper" in x for x in lm.evaluate(-10.0, 20.0, 3000.0).excluded)
    bl = bar_machine.loss_model
    assert bl.ac_copper and bl.excluded == EXCLUDED_BAR
    assert not any("AC copper" in x for x in bl.evaluate(-50.0, 100.0, 3000.0).excluded)
    rpm = np.array([0.0, 1000.0, 3000.0, 6000.0])
    cu = bl.copper(-50.0, 100.0, rpm)
    assert cu[0] == pytest.approx(1.5 * bl.Rs * 12500.0) and np.all(np.diff(cu) > 0)
    w = bl._winding
    f = 4 * rpm / 60
    assert cu == pytest.approx(1.5 * w.Rs_ohm * (1 + w.active_fraction * (w.ac_factor(f) - 1)) * 12500.0)


def test_machine_energy_balance_and_base_speed(bar_machine):
    from fluxpathsim.performance import PMMachine
    m = bar_machine
    for rpm in (1500.0, 6000.0):
        op = m.max_torque(rpm)
        assert op.P_in == pytest.approx(op.losses["copper"] + op.T_em * op.omega_m, rel=1e-9)
        assert m.R(rpm) > m.Rs
    dc = PMMachine(m.fm, m.Rs, m.Vmax, m.Imax, None)
    nb = m.base_speed()
    assert nb < dc.base_speed()
    # base speed is self-consistent: the MTPA point at Imax just meets the voltage limit at R(nb)
    _, i_d, i_q, _ = m.mtpa(m.Imax)
    assert float(m.voltage(i_d, i_q, nb)) == pytest.approx(m.Vmax, rel=1e-8)


@pytest.mark.slow
def test_bar_run_flags_ac_copper(prius):
    r = api.run(bar_design(prius, L=4, a=2))
    f = [x for x in r.flags if x.code == "ac_copper"]
    assert len(f) == 1 and f[0].level == "info" and f[0].value > 1


# ---- FEMM single-slot model (T3 tool) -------------------------------------------------------------------------------

def test_slot_ac_model_and_dry_run(prius, tmp_path):
    from benchmarks.femm import slot_ac as S
    from fluxpathsim.femm.slot_ac import slot_ac_model

    with pytest.raises(ValueError):
        slot_ac_model(prius)                                               # round wire
    e = bar_design(prius, L=4, a=2)
    m = slot_ac_model(e)
    assert m.n_bars == 8 and m.pattern_share == 1.0 and all(c == m.currents[0] for c in m.currents)
    xs = [p[0] for p in m.slot_outline]
    ys = [p[1] for p in m.slot_outline]
    for (x0, y0, x1, y1) in m.bars:                                        # bars inside the slot body, stacked
        assert min(xs) < x0 < x1 < max(xs) and 0 < y0 < y1 < max(ys)
    assert [b[1] for b in m.bars] == sorted(b[1] for b in m.bars)          # bar 1 nearest the opening
    assert m.analytic(800.0)[0] > m.analytic(800.0)[-1]                    # opening side loses most
    fake = S.FakeSlotFemm(m)
    res = S.run(e, femm=fake, out=tmp_path, log=lambda *a: None)
    assert res["passed"] and res["worst_error"] < 1e-9
    assert len(fake.labels) == 4 + 8 and set(fake.circuits) == {f"Bar{i}" for i in range(1, 9)}
    assert res["md"].exists() and res["csv"].exists() and "PASSED" in res["md"].read_text()
    assert fake.analyses == len(m.frequencies())
    # command line: a round-wire design checked as a bar winding (stand-in)
    assert S.main([PRIUS, "--hairpin-layers", "4", "--parallel-paths", "2", "--dry-run", "--out", str(tmp_path)]) == 0
    assert any(p.name.endswith("_slot_ac.md") and "4_hairpin" in p.name for p in tmp_path.iterdir())


# ---- window ---------------------------------------------------------------------------------------------------------

def test_window_fields_and_rows(prius):
    from fluxpathsim_gui.document import DesignDocument

    doc = DesignDocument(json.loads(bar_design(prius, L=4, a=2).to_json()))
    assert doc.enabled("winding.hairpin_leg_ext_mm") and doc.enabled("winding.hairpin_weld_mm")
    assert doc.is_auto("winding.hairpin_leg_ext_mm") and doc.is_auto("overrides.end_leakage_coeff")
    w = derived(doc.preview).winding
    assert doc.auto_value("winding.hairpin_leg_ext_mm") == pytest.approx(w.ends.l_ext_mm)
    assert doc.auto_value("overrides.end_leakage_coeff") == LAMBDA_END_BAR
    labels = [r.label for r in doc.derived_rows("winding")]
    assert "AC factor in slot at max speed" in labels and "End turn per hairpin, crown / weld end" in labels
    rd = DesignDocument(json.loads(prius.to_json()))
    assert not rd.enabled("winding.hairpin_leg_ext_mm")
    assert rd.auto_value("overrides.end_leakage_coeff") == LAMBDA_END
    assert "AC factor in slot at max speed" not in [r.label for r in rd.derived_rows("winding")]
