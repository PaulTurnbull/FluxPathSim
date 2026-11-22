"""WP16: derived parameters (psi_m, apparent / incremental inductances, torque map) and the refinement study
(D56, D57)."""

from pathlib import Path

import numpy as np
import pytest

from fluxpathsim import fluxmap as fmap
from fluxpathsim.fluxmap import FluxMapSettings
from fluxpathsim.mec import builder, machine
from fluxpathsim.model import MotorDesign

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
REF_V, REF_I = "ref_v_prius2004.ipm.json", "ref_i_oilpump.ipm.json"
RECOMMENDED = dict(n_id=21, n_iq=21, n_theta=5)           # D57, adopted at CP6 (D58)


def load(f):
    return MotorDesign.load(BENCH / f)


@pytest.fixture(scope="module")
def maps():
    return {f: fmap.flux_map(load(f), cache=False) for f in (REF_V, REF_I)}       # defaults 21 x 21 x 5 (D58)


# --- derived parameters -------------------------------------------------------------------------------------

def test_psi_m_is_grid_value(maps):
    for fm in maps.values():
        assert fm.shape == (21, 41)
        assert fm.psi_m == fm.lambda_d[-1, 20]
        assert fm.psi_m == pytest.approx(fm.psi_d0(0.0), rel=1e-12)
    assert maps[REF_V].psi_m == pytest.approx(0.1798, rel=0.02)             # no-load psi_1 (D89)


def test_torque_interpolant(maps):
    for fm in maps.values():
        I_d, I_q = np.meshgrid(fm.id_A, fm.iq_A, indexing="ij")
        assert np.allclose(fm.torque(I_d, I_q), fm.torque_grid(), rtol=0, atol=1e-10 * np.abs(fm.torque_grid()).max())
        assert fm.torque(-10.0, 0.0) == pytest.approx(0.0, abs=1e-12)        # lambda_q(id, 0) = 0
        assert isinstance(fm.torque(-10.0, 5.0), float) or np.ndim(fm.torque(-10.0, 5.0)) == 0


def test_apparent_inductances_reconstruct_torque(maps):
    """lambda_d = psi_d0(iq) + Ld id, lambda_q = Lq iq and T = 3/2 p (psi_d0 iq + (Ld - Lq) id iq)."""
    for f, fm in maps.items():
        I = load(f).operating.Imax_A
        i_d, i_q = fmap.sample_points(I, 100)
        Ld, Lq = fm.apparent_inductances(i_d, i_q)
        ld, lq = fm.lambda_dq(i_d, i_q)
        psi0 = fm.psi_d0(i_q)
        assert np.allclose(psi0 + Ld * i_d, ld, rtol=0, atol=1e-12)
        assert np.allclose(Lq * i_q, lq, rtol=0, atol=1e-12)
        T = 1.5 * fm.p * (psi0 * i_q + (Ld - Lq) * i_d * i_q)
        assert np.allclose(T, fm.torque(i_d, i_q), rtol=0, atol=1e-9 * np.abs(T).max())


def test_apparent_limits_on_axes(maps):
    """At id = 0 the apparent Ld is the incremental Ldd; at iq = 0 Lq is Lqq; continuous towards the axes."""
    fm = maps[REF_V]
    for i_q in (0.0, 50.0, 200.0):
        Ld0, _ = fm.apparent_inductances(0.0, i_q)
        assert Ld0 == pytest.approx(fm.incremental_inductances(0.0, i_q)["Ldd"])
        assert fm.apparent_inductances(-1e-3, i_q)[0] == pytest.approx(Ld0, rel=1e-4)
    _, Lq0 = fm.apparent_inductances(-100.0, 0.0)
    assert Lq0 == pytest.approx(fm.incremental_inductances(-100.0, 0.0)["Lqq"])
    assert fm.apparent_inductances(-100.0, 1e-3)[1] == pytest.approx(Lq0, rel=1e-4)


def test_saliency_and_saturation_trends(maps):
    """Lq > Ld everywhere in the motoring quadrant; Lq falls as iq rises (q-axis saturation); the characteristic
    current psi_m / Ld at small current is comparable to the CP4 linear values (Prius 94 A, Ref-I 23 A)."""
    for f, fm in maps.items():
        I = load(f).operating.Imax_A
        i_d, i_q = fmap.sample_points(I, 200)
        Ld, Lq = fm.apparent_inductances(i_d, i_q)
        assert np.all(Lq > Ld)
        lq_small = fm.apparent_inductances(-0.1 * I, 0.1 * I)[1]
        lq_big = fm.apparent_inductances(-0.1 * I, 1.0 * I)[1]
        assert lq_big < 0.7 * lq_small
    Ld = maps[REF_V].apparent_inductances(-30.0, 0.0)[0]
    assert 60 < maps[REF_V].psi_m / Ld < 130
    Ld = maps[REF_I].apparent_inductances(-5.0, 0.0)[0]
    assert 15 < maps[REF_I].psi_m / Ld < 35


def test_symmetry_of_derived_quantities(maps):
    """Across iq -> -iq: torque, lambda_q, Ldq, Lqd odd; Ld, Lq, Ldd, Lqq even."""
    for f, fm in maps.items():
        I = load(f).operating.Imax_A
        i_d, i_q = fmap.sample_points(I, 60, seed=3)
        assert np.allclose(fm.torque(i_d, -i_q), -fm.torque(i_d, i_q), rtol=1e-9, atol=1e-12)
        a, b = fm.apparent_inductances(i_d, i_q), fm.apparent_inductances(i_d, -i_q)
        assert np.allclose(a, b, rtol=1e-9)
        p, m = fm.incremental_inductances(i_d, i_q), fm.incremental_inductances(i_d, -i_q)
        for k in ("Ldd", "Lqq"):
            assert np.allclose(p[k], m[k], rtol=1e-8, atol=1e-15)
        for k in ("Ldq", "Lqd"):
            assert np.allclose(p[k], -m[k], rtol=1e-8, atol=1e-15)


@pytest.mark.parametrize("f", [REF_V, REF_I])
def test_reciprocity_direct(f):
    """The MEC is conservative (co-energy exists): d lambda_d / d iq = d lambda_q / d id at every rotor position,
    checked by central differences on direct nonlinear solves."""
    d = load(f)
    sp, rp = machine.machine_parts(d)
    I = d.operating.Imax_A
    h = 1e-3 * I
    for th_frac, (a, b) in [(0.0, (-0.4 * I, 0.6 * I)), (0.23, (-0.8 * I, 0.3 * I)), (0.61, (-0.1 * I, 1.1 * I))]:
        th = sp.phi_A + th_frac * sp.tau
        fl = lambda x, y: builder.flux_linkage(sp, rp, th, x, y, tol=1e-12)
        ldq = (fl(a, b + h).lambda_d - fl(a, b - h).lambda_d) / (2 * h)
        lqd = (fl(a + h, b).lambda_q - fl(a - h, b).lambda_q) / (2 * h)
        assert ldq == pytest.approx(lqd, rel=2e-3, abs=1e-3 * abs(ldq) + 1e-9)


def test_reciprocity_on_the_maps(maps):
    """Spline cross derivatives agree to the interpolation level (second-order quantity: looser)."""
    for f, fm in maps.items():
        I = load(f).operating.Imax_A
        i_d, i_q = fmap.sample_points(I, 200)
        L = fm.incremental_inductances(i_d, i_q)
        assert np.max(np.abs(L["Ldq"] - L["Lqd"])) < 0.2 * np.max(np.abs(L["Ldq"]))


def test_compare_maps_identity_and_scaling(maps):
    fm = maps[REF_I]
    I = load(REF_I).operating.Imax_A
    c = fmap.compare_maps(fm, fm, I)
    assert all(v == 0.0 for v in c.values())
    i_d, i_q = fmap.sample_points(I, 500)
    assert np.all(np.hypot(i_d, i_q) <= I) and np.all(i_d <= 0) and np.all(i_q >= 0)
    assert np.array_equal(fmap.sample_points(I, 10)[0], fmap.sample_points(I, 10)[0])


# --- refinement study (gate: < 1 % change when the refinement is doubled) ---------------------------------------

@pytest.mark.slow
@pytest.mark.parametrize("f", [REF_V, REF_I])
def test_grid_refinement_recommended_grid(f):
    """Halving the grid spacing (21 -> 41 points per axis, nested) changes lambda, torque and apparent Ld, Lq by
    < 1 % inside Imax. Run at the default N_theta = 5 for the Prius: with a single position the MEC's
    piecewise-linear gap permeances leave kinks in the maps that the spline does not follow (1.3 % at the CP8 Imax of
    354 A, D66), so a one-position run overstates the error of the averaged default maps (0.5 %)."""
    d = load(f)
    I = d.operating.Imax_A
    nt = 5 if f == REF_V else 1
    a = fmap.flux_map(d, FluxMapSettings(n_id=21, n_iq=21, n_theta=nt), cache=False)
    b = fmap.flux_map(d, FluxMapSettings(n_id=41, n_iq=41, n_theta=nt), cache=False)
    c = fmap.compare_maps(a, b, I)
    for k in ("lambda", "torque", "Ld_app", "Lq_app"):
        assert c[k] < 0.01, (k, c[k])


@pytest.mark.slow
def test_grid_15_is_not_converged_on_the_prius():
    """Records the D57 finding: the spec's 15 x 15 grid misses the Prius lambda_q knee by more than 1 %."""
    d = load(REF_V)
    a = fmap.flux_map(d, FluxMapSettings(n_id=15, n_iq=15, n_theta=1), cache=False)
    b = fmap.flux_map(d, FluxMapSettings(n_id=29, n_iq=29, n_theta=1), cache=False)
    c = fmap.compare_maps(a, b, d.operating.Imax_A)
    assert c["torque"] > 0.01 or c["Lq_app"] > 0.01


@pytest.mark.slow
@pytest.mark.parametrize("f", [REF_V, REF_I])
def test_position_refinement_recommended_ntheta(f):
    """Tripling the position count (5 -> 15, nested: odd counts keep every position) changes lambda, torque and
    apparent Ld, Lq by < 1 % inside Imax. (Even counts alias the MEC's slot-harmonic ripple; see the report.)"""
    d = load(f)
    I = d.operating.Imax_A
    s = dict(n_id=11, n_iq=11)
    a = fmap.flux_map(d, FluxMapSettings(n_theta=5, **s), cache=False)
    b = fmap.flux_map(d, FluxMapSettings(n_theta=15, **s), cache=False)
    assert np.allclose(a.positions, b.positions[1::3])                    # nested
    c = fmap.compare_maps(a, b, I)
    for k in ("lambda", "torque", "Ld_app", "Lq_app"):
        assert c[k] < 0.01, (k, c[k])


def test_default_settings_time(maps):
    """Default 21 x 21 x 5 = 2205 solves stays inside the 15 s budget (6-7.5 s as built), no fallbacks."""
    assert FluxMapSettings() == FluxMapSettings(**RECOMMENDED)
    for fm in maps.values():
        assert fm.info["n_solves"] == 2205
        assert fm.info["total_s"] < 15.0
        assert fm.info["fallbacks"] == 0
