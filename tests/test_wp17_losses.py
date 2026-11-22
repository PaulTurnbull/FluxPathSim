"""WP17: losses — copper, stator iron per region, rotor iron (ripple), mechanical; flags (D60)."""

import math
from pathlib import Path

import numpy as np
import pytest

from fluxpathsim import fluxmap as fmap
from fluxpathsim import losses as L
from fluxpathsim import materials
from fluxpathsim.model import MotorDesign, derived

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
REF_V, REF_I = "ref_v_prius2004.ipm.json", "ref_i_oilpump.ipm.json"
S = fmap.FluxMapSettings(n_id=7, n_iq=7, n_theta=3)


def load(f):
    return MotorDesign.load(BENCH / f)


@pytest.fixture(scope="module")
def models():
    out = {}
    for f in (REF_V, REF_I):
        d = load(f)
        fm = fmap.flux_map(d, S, cache=False)
        out[f] = (d, fm, L.LossModel(d, fm))
    return out


def test_settings_validation():
    with pytest.raises(ValueError):
        L.LossSettings(harmonic_factor=0.9).validate()
    with pytest.raises(ValueError):
        L.LossSettings(k_mech_W_per_krpm2=-1).validate()


def test_copper_hand_calc(models):
    for d, fm, lm in models.values():
        Rs = derived(d).winding.Rs_ohm
        assert lm.copper(-30.0, 40.0) == pytest.approx(1.5 * Rs * 2500.0, rel=1e-12)
        assert lm.copper(0.0, 0.0) == 0.0


def test_copper_uses_rs_override():
    d = load(REF_I)
    d2 = d.model_copy(deep=True)
    d2.overrides.Rs_ohm = 0.2
    fm = fmap.flux_map(d, S, cache=False)
    assert L.LossModel(d2, fm).copper(0.0, 10.0) == pytest.approx(1.5 * 0.2 * 100.0)


def test_mechanical_default_hand_calc():
    """k = C Dr (L + 0.6 tau_p) v_1000^2; fitted so the Prius gives about 470 W at 6000 rpm (ORNL Fig. 15)."""
    d = load(REF_V)
    Dr = derived(d).Dr_mm * 1e-3
    L_ = d.stator.L_mm * 1e-3
    tau = math.pi * Dr / 8
    v = math.pi * Dr * 1000 / 60
    k = L.C_FW * Dr * (L_ + 0.6 * tau) * v ** 2
    assert L.mech_coefficient(d) == pytest.approx(k, rel=1e-12)
    assert 36 * k == pytest.approx(470.0, rel=0.02)
    assert 0.05 < L.mech_coefficient(load(REF_I)) < 0.3              # small rotor: a few W at 6000 rpm


def test_mechanical_override_and_law(models):
    d, fm, _ = models[REF_I]
    lm = L.LossModel(d, fm, L.LossSettings(k_mech_W_per_krpm2=2.0))
    assert lm.mechanical(3000.0) == pytest.approx(18.0)
    assert lm.mechanical(0.0) == 0.0


def test_stator_iron_hand_calc_at_grid_node(models):
    """At a grid node the region B is the flux-map value; loss = k_h x mass x p(f, B)."""
    for d, fm, lm in models.values():
        a, b = 2, len(fm.iq_A) - 3
        i_d, i_q, rpm = fm.id_A[a], fm.iq_A[b], 2500.0
        st = materials.library().steel(d.materials.steel)
        m = derived(d).stator.iron_mass_kg(st.density_kg_m3, d.materials.kst)
        f = (d.winding.poles // 2) * rpm / 60
        Bt, By = fm.peak_B["stator tooth body"][a, b], fm.peak_B["stator yoke"][a, b]
        out = lm.iron(i_d, i_q, rpm)
        assert out["stator_teeth"] == pytest.approx(1.5 * m["teeth"] * st.loss_density(f, Bt), rel=1e-10)
        assert out["stator_yoke"] == pytest.approx(1.5 * m["yoke"] * st.loss_density(f, By), rel=1e-10)


def test_harmonic_factor_scales_stator_only(models):
    d, fm, lm = models[REF_V]
    lm2 = L.LossModel(d, fm, L.LossSettings(harmonic_factor=3.0))
    a, b = lm.iron(-100.0, 150.0, 3000.0), lm2.iron(-100.0, 150.0, 3000.0)
    assert b["stator_teeth"] == pytest.approx(2 * a["stator_teeth"])
    assert b["stator_yoke"] == pytest.approx(2 * a["stator_yoke"])
    assert b["rotor_iron"] == pytest.approx(a["rotor_iron"])


def test_rotor_iron_hand_calc_at_grid_node(models):
    d, fm, lm = models[REF_V]
    a, b_half = 1, 5
    i_d, i_q, rpm = fm.id_A[a], fm.iq_A[len(fm.iq_A) // 2 + b_half], 4000.0
    st = lm.steel
    f = 4 * rpm / 60
    fr = max(6 * f, 48 * rpm / 60)
    expect = 0.0
    for g, arr in fm.ripple_B.items():
        w = fm.ripple_w[g] / fm.ripple_w[g].sum()
        expect += lm.rotor_mass[g] * float(np.sum(w * st.loss_density(fr, arr[a, b_half])))
    assert lm.iron(i_d, i_q, rpm)["rotor_iron"] == pytest.approx(expect, rel=1e-10)
    assert expect > 0


def test_rotor_iron_negligible_at_no_load(models):
    """Documents the MEC limitation: Carter-averaged gap, no rotor ripple at no load."""
    for d, fm, lm in models.values():
        assert lm.iron(0.0, 0.0, 6000.0)["rotor_iron"] < 1e-3 * lm.iron(0.0, 0.0, 6000.0)["stator_teeth"] + 1e-9
    d, fm, lm = models[REF_V]
    assert L.LossModel(d, fm, L.LossSettings(rotor_iron=False)).iron(-200.0, 200.0, 3000.0)["rotor_iron"] == 0.0


def test_vectorised_and_mirror(models):
    for d, fm, lm in models.values():
        I = d.operating.Imax_A
        i_d = np.array([-0.5 * I, -0.2 * I, 0.0])
        i_q = np.array([0.3 * I, 0.6 * I, 0.1 * I])
        rpm = np.array([1000.0, 3000.0, 5000.0])
        v = lm.evaluate(i_d, i_q, rpm)
        assert v.total.shape == (3,)
        for k in range(3):
            s = lm.evaluate(i_d[k], i_q[k], rpm[k])
            assert float(s.total) == pytest.approx(v.total[k], rel=1e-12)
        m = lm.evaluate(i_d, -i_q, rpm)
        assert np.allclose(m.total, v.total, rtol=1e-12)
        grid = lm.evaluate(i_d[:, None], i_q[:, None], np.array([1000.0, 2000.0])[None, :])
        assert grid.total.shape == (3, 2)


def test_iron_grows_with_speed_and_load(models):
    for d, fm, lm in models.values():
        I = d.operating.Imax_A
        a = lm.iron(0.0, 0.0, 1000.0)
        b = lm.iron(0.0, 0.0, 4000.0)
        c = lm.iron(-0.2 * I, 0.8 * I, 4000.0)
        assert b["stator_teeth"] > 4 * a["stator_teeth"]          # f and f^2 terms
        assert c["stator_teeth"] > b["stator_teeth"]


def test_flags_and_excluded(models):
    d, fm, lm = models[REF_V]
    I = d.operating.Imax_A
    hi = lm.evaluate(-0.6 * I, 0.9 * I, 1000.0)
    assert hi.notes and "loss table" in hi.notes[0]
    assert lm.evaluate(0.0, 0.0, 1000.0).notes == ()
    assert "magnet eddy-current loss" in hi.excluded and any("AC copper" in x for x in hi.excluded)
    t = hi.as_dict()
    assert t["total_W"] == pytest.approx(sum(v for k, v in t.items() if k != "total_W"))


def test_flux_map_stores_rotor_ripple(models):
    for d, fm, lm in models.values():
        assert set(fm.ripple_B) >= {"rotor pole cap", "rotor yoke"}
        for g, arr in fm.ripple_B.items():
            assert arr.shape[:2] == (len(fm.id_A), len(fm.iq_A) // 2 + 1)
            assert arr.shape[2] == len(fm.ripple_w[g]) and np.all(fm.ripple_w[g] >= 0)
            assert np.all(arr >= 0)
        g = fmap.FluxMap.from_bytes(fm.to_bytes())
        assert all(np.array_equal(g.ripple_B[k], fm.ripple_B[k]) for k in fm.ripple_B)


# --- D63: loss inputs as optional design fields ---------------------------------------------------------------

def test_design_loss_fields_defaults_reproduce_d60(models):
    d, fm, lm = models[REF_V]
    assert d.materials.iron_harmonic_factor == 1.5 and d.overrides.mech_loss_W_per_krpm2 is None
    assert lm.harmonic_factor == 1.5 and lm.k_mech == pytest.approx(L.mech_coefficient(d)) and lm.k_mech_source == "default"


def test_design_loss_fields_used_and_setting_precedence(models):
    d, fm, lm = models[REF_V]
    d2 = d.model_copy(deep=True)
    d2.materials.iron_harmonic_factor = 2.0
    d2.overrides.mech_loss_W_per_krpm2 = 20.0
    lm2 = L.LossModel(d2, fm)
    assert lm2.k_mech == 20.0 and lm2.k_mech_source == "override"
    a, b = lm.iron(-100.0, 150.0, 3000.0), lm2.iron(-100.0, 150.0, 3000.0)
    assert b["stator_teeth"] == pytest.approx(a["stator_teeth"] * 2.0 / 1.5)
    assert lm2.mechanical(2000.0) == pytest.approx(80.0)
    lm3 = L.LossModel(d2, fm, L.LossSettings(harmonic_factor=1.5, k_mech_W_per_krpm2=1.0))
    assert lm3.harmonic_factor == 1.5 and lm3.k_mech == 1.0 and lm3.k_mech_source == "setting"


def test_design_loss_fields_validation_and_old_files():
    d = load(REF_I)
    with pytest.raises(Exception):
        d.materials.iron_harmonic_factor = 0.5
    with pytest.raises(Exception):
        d.overrides.mech_loss_W_per_krpm2 = -1.0
    raw = __import__("json").loads((BENCH / REF_I).read_text())
    assert "iron_harmonic_factor" not in raw["materials"]                 # files written before D63 load unchanged
    assert MotorDesign.from_json(d.to_json()).materials.iron_harmonic_factor == 1.5


def test_loss_fields_do_not_change_the_flux_map_key():
    d = load(REF_I)
    k0 = fmap.map_key(d, S)
    d2 = d.model_copy(deep=True)
    d2.materials.iron_harmonic_factor = 1.8
    d2.overrides.mech_loss_W_per_krpm2 = 0.5
    assert fmap.map_key(d2, S) == k0
    d2.materials.Tm_C += 10
    assert fmap.map_key(d2, S) != k0
