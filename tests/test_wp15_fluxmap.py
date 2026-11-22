"""WP15: flux maps — position averaging, (id, iq) sweep with symmetry and continuation, bicubic interpolants,
cache keyed by a design hash (D54)."""

import math
from pathlib import Path

import numpy as np
import pytest

from fluxpathsim import fluxmap as fmap
from fluxpathsim.fluxmap import FluxMap, FluxMapCache, FluxMapSettings
from fluxpathsim.mec import builder, machine
from fluxpathsim.model import MotorDesign

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"
REF_V, REF_I = "ref_v_prius2004.ipm.json", "ref_i_oilpump.ipm.json"
SMALL = FluxMapSettings(n_id=5, n_iq=5, n_theta=3)
SPEC15 = FluxMapSettings(n_id=15, n_iq=15, n_theta=3)       # spec Rev 1 size: the WP15 mechanics tests run on it


def load(f):
    return MotorDesign.load(BENCH / f)


@pytest.fixture(scope="module")
def parts():
    out = {}
    for f in (REF_V, REF_I):
        d = load(f)
        out[f] = (d, *machine.machine_parts(d))
    return out


@pytest.fixture(scope="module")
def full_maps():
    """15 x 15 x 3 maps of both reference designs (also the timing evidence at the spec Rev 1 size)."""
    return {f: fmap.flux_map(load(f), SPEC15, cache=False) for f in (REF_V, REF_I)}


@pytest.fixture(scope="module")
def small_maps():
    return {f: fmap.flux_map(load(f), SMALL, cache=False) for f in (REF_V, REF_I)}


def direct(sp, rp, positions, i_d, i_q, tol=1e-10):
    """Cold-start position average (no continuation) at one current."""
    ld, lq = [], []
    for th in positions:
        fl = builder.flux_linkage(sp, rp, float(th), i_d, i_q, tol=tol)
        ld.append(fl.lambda_d)
        lq.append(fl.lambda_q)
    return float(np.mean(ld)), float(np.mean(lq))


# --- settings and positions ---------------------------------------------------------------------------------

@pytest.mark.parametrize("kw", [dict(n_id=3), dict(n_iq=2), dict(n_theta=0), dict(n_theta=65),
                                dict(current_factor=0), dict(I_max_A=-1.0), dict(tol=0.0), dict(span="pole")])
def test_settings_rejected(kw):
    with pytest.raises(ValueError):
        FluxMapSettings(**kw).validate()


def test_defaults_d58():
    s = FluxMapSettings()
    assert (s.n_id, s.n_iq, s.n_theta, s.span, s.current_factor) == (21, 21, 5, "ripple_period", 1.2)


def test_grid_current_from_design_or_override():
    d = load(REF_V)
    assert FluxMapSettings().grid_current(d) == pytest.approx(1.2 * d.operating.Imax_A)
    assert FluxMapSettings(I_max_A=100, current_factor=1.5).grid_current(d) == pytest.approx(150)


def test_ripple_period(parts):
    _, sp, _ = parts[REF_V]                      # 48 slots, 4 pole pairs, q = 2: two slot pitches (60 deg elec)
    assert fmap.ripple_period(sp) == pytest.approx(2 * sp.tau)
    assert math.degrees(fmap.ripple_period(sp) * sp.p) == pytest.approx(60.0)
    _, sp, _ = parts[REF_I]                      # 9 slots, 3 pole pairs: one slot pitch (120 deg elec)
    assert fmap.ripple_period(sp) == pytest.approx(sp.tau)


@pytest.mark.parametrize("n", [1, 2, 3, 4, 7])
@pytest.mark.parametrize("span", ["slot_pitch", "ripple_period"])
def test_positions_symmetric_about_d_axis(parts, n, span):
    _, sp, _ = parts[REF_V]
    pos = fmap.averaging_positions(sp, n, span)
    S = fmap.averaging_span(sp, span)
    assert len(pos) == n
    assert np.allclose(np.sort(pos - sp.phi_A), np.sort(-(pos - sp.phi_A)), atol=1e-15)
    assert np.allclose(np.diff(pos), S / n)
    assert pos[-1] - pos[0] == pytest.approx(S * (n - 1) / n)


# --- the map ---------------------------------------------------------------------------------------------------

def test_grid_layout(full_maps):
    for f, fm in full_maps.items():
        d = load(f)
        Ig = 1.2 * d.operating.Imax_A
        assert fm.shape == (15, 29)
        assert fm.id_A[0] == pytest.approx(-Ig) and fm.id_A[-1] == 0.0
        assert fm.iq_A[0] == pytest.approx(-Ig) and fm.iq_A[-1] == pytest.approx(Ig) and fm.iq_A[14] == 0.0
        assert np.all(np.diff(fm.id_A) > 0) and np.all(np.diff(fm.iq_A) > 0)
        assert fm.lambda_d_pos.shape == (3, 15, 29)
        assert fm.iterations.shape == (3, 15, 15)
        assert np.all(np.isfinite(fm.lambda_d)) and np.all(np.isfinite(fm.lambda_q))
        assert np.allclose(fm.lambda_d, fm.lambda_d_pos.mean(axis=0))
        assert np.allclose(fm.lambda_q, fm.lambda_q_pos.mean(axis=0), rtol=0, atol=1e-14)


def test_mirror_symmetry_is_exact(parts, small_maps):
    """lambda_d even, lambda_q odd in iq; the mirrored half equals direct solves at negative iq."""
    for f, fm in small_maps.items():
        d, sp, rp = parts[f]
        assert np.array_equal(fm.lambda_d, fm.lambda_d[:, ::-1])
        assert np.array_equal(fm.lambda_q, -fm.lambda_q[:, ::-1])
        # per position: position t at -iq is position n-1-t at +iq
        # (on iq = 0 the positions theta and -theta are separate solves: equal to solver tolerance)
        scale = np.abs(fm.lambda_q).max()
        assert np.allclose(fm.lambda_d_pos, fm.lambda_d_pos[::-1, :, ::-1], rtol=0, atol=1e-8 * scale)
        assert np.array_equal(fm.lambda_q_pos[:, :, :4], -fm.lambda_q_pos[::-1, :, :4:-1])
        for a, b in [(0, 0), (2, 1), (4, 3)]:                  # columns 0..3 are iq < 0
            ld, lq = direct(sp, rp, fm.positions, fm.id_A[a], fm.iq_A[b])
            assert ld == pytest.approx(fm.lambda_d[a, b], abs=1e-8 * scale)
            assert lq == pytest.approx(fm.lambda_q[a, b], abs=1e-8 * scale)


def test_continuation_matches_cold_solves(parts, small_maps):
    for f, fm in small_maps.items():
        d, sp, rp = parts[f]
        scale = np.abs(fm.lambda_q).max()
        for a, b in [(0, 8), (1, 6), (3, 7), (4, 4)]:
            ld, lq = direct(sp, rp, fm.positions, fm.id_A[a], fm.iq_A[b])
            assert ld == pytest.approx(fm.lambda_d[a, b], abs=1e-8 * scale)
            assert lq == pytest.approx(fm.lambda_q[a, b], abs=1e-8 * scale)


def test_no_load_point_and_axes(full_maps):
    """lambda_q = 0 on iq = 0; lambda_d(0, 0) close to the WP14 no-load fundamental (Prius 174.2 mWb)."""
    for fm in full_maps.values():
        assert np.all(fm.lambda_q[:, 14] == 0.0)
    assert full_maps[REF_V].lambda_d[-1, 14] == pytest.approx(0.1798, rel=0.02)             # D89


def test_physical_trends(full_maps):
    """Own-axis flux linkage rises with own current; torque positive for iq > 0, id <= 0; saturation lowers
    the q-axis incremental inductance; cross-saturation: |iq| lowers lambda_d at id = 0."""
    for fm in full_maps.values():
        assert np.all(np.diff(fm.lambda_d, axis=0) > 0)
        assert np.all(np.diff(fm.lambda_q[:, 14:], axis=1) > 0)
        T = fm.torque_grid()
        assert np.all(T[:, 15:] > 0) and np.all(T[:, :14] < 0)
        dlq = np.diff(fm.lambda_q[-1, 14:])
        assert dlq[-1] < 0.8 * dlq[0]
        assert fm.lambda_d[-1, -1] < fm.lambda_d[-1, 14]


def test_peak_B_recorded(full_maps):
    for fm in full_maps.values():
        for g in ("stator tooth body", "stator yoke", "rotor bridge", "rotor pole cap"):
            assert g in fm.peak_B and fm.peak_B[g].shape == fm.shape
            assert np.all(fm.peak_B[g] > 0) and np.array_equal(fm.peak_B[g], fm.peak_B[g][:, ::-1])
        # bridges saturated at no load (CP5: 2.15-2.25 T)
        assert 2.0 < fm.peak_B["rotor bridge"][-1, 14] < 2.4


def test_timing_15x15x3(full_maps):
    """Spec §2.5 / plan: 15 x 15 x 3 map in under 15 s (about 2-3 s as built), no solver fallbacks."""
    for fm in full_maps.values():
        assert fm.info["n_solves"] == 675
        assert fm.info["total_s"] < 15.0
        assert fm.info["fallbacks"] == 0
        assert fm.info["max_iterations"] <= 20


# --- interpolants ------------------------------------------------------------------------------------------------

def test_interpolant_reproduces_grid(full_maps):
    for fm in full_maps.values():
        I_d, I_q = np.meshgrid(fm.id_A, fm.iq_A, indexing="ij")
        ld, lq = fm.lambda_dq(I_d, I_q)
        scale = np.abs(fm.lambda_q).max()
        assert np.max(np.abs(ld - fm.lambda_d)) < 1e-12 * scale
        assert np.max(np.abs(lq - fm.lambda_q)) < 1e-12 * scale
        assert isinstance(fm.lambda_dq(fm.id_A[3], fm.iq_A[5])[0], float)


def test_interpolant_between_nodes(parts, full_maps):
    """Cell-centre values against direct solves: bicubic error below the 1 % level at the Rev 1 15 x 15 grid
    (0.54 % worst with the segmented rotor, D83; 0.11 % at the 21 x 21 default, D58)."""
    for f, fm in full_maps.items():
        d, sp, rp = parts[f]
        scale = np.abs(fm.lambda_q).max()
        for a, b in [(2, 20), (7, 17), (11, 25), (12, 15)]:
            i_d = 0.5 * (fm.id_A[a] + fm.id_A[a + 1])
            i_q = 0.5 * (fm.iq_A[b] + fm.iq_A[b + 1])
            ld, lq = direct(sp, rp, fm.positions, i_d, i_q)
            ild, ilq = fm.lambda_dq(i_d, i_q)
            assert abs(ild - ld) < 6e-3 * scale and abs(ilq - lq) < 6e-3 * scale


def test_interpolant_derivatives(full_maps):
    fm = full_maps[REF_V]
    i_d, i_q, h = -150.0, 120.0, 1e-3
    dd = fm.lambda_dq(i_d, i_q, d_id=1)
    fd = [(p - m) / (2 * h) for p, m in zip(fm.lambda_dq(i_d + h, i_q), fm.lambda_dq(i_d - h, i_q))]
    assert np.allclose(dd, fd, rtol=1e-5)
    dq = fm.lambda_dq(i_d, i_q, d_iq=1)
    fq = [(p - m) / (2 * h) for p, m in zip(fm.lambda_dq(i_d, i_q + h), fm.lambda_dq(i_d, i_q - h))]
    assert np.allclose(dq, fq, rtol=1e-5)
    assert fm.lambda_dq(i_d, 0.0, d_iq=1)[0] == pytest.approx(0.0, abs=1e-12)   # lambda_d even in iq


def test_interpolant_range_check(full_maps):
    fm = full_maps[REF_I]
    with pytest.raises(ValueError, match="outside the flux map"):
        fm.lambda_dq(1.0, 0.0)
    with pytest.raises(ValueError):
        fm.lambda_dq(-10.0, 1.3 * fm.i_grid_A)
    fm.lambda_dq(fm.id_A[0], -fm.i_grid_A)          # edges are inside


# --- averaging convergence ---------------------------------------------------------------------------------------

def _avg_err(sp, rp, pts, n, span, ref):
    out = []
    for (i_d, i_q), (rd, rq) in zip(pts, ref):
        ld, lq = direct(sp, rp, fmap.averaging_positions(sp, n, span), i_d, i_q, tol=1e-11)
        s = max(abs(rd), abs(rq))
        out.append(max(abs(ld - rd), abs(lq - rq)) / s)
    return max(out)


@pytest.mark.parametrize("f", [REF_V, REF_I])
@pytest.mark.parametrize("span", ["slot_pitch", "ripple_period"])
def test_averaging_converges_with_ntheta(parts, f, span):
    d, sp, rp = parts[f]
    I = d.operating.Imax_A
    pts = [(-0.3 * I, 0.6 * I), (-0.7 * I, 0.7 * I)]
    ref = [direct(sp, rp, fmap.averaging_positions(sp, 48, span), a, b, tol=1e-11) for a, b in pts]
    e5 = _avg_err(sp, rp, pts, 5, span, ref)
    e12 = _avg_err(sp, rp, pts, 12, span, ref)
    # default Ntheta = 5 (D58) within 1 % of the converged average (segmented rotor, D83: Ref-I 0.36 %; Ntheta = 3
    # was 1.2 % on Ref-I)
    assert e5 < 0.01
    # D89: the surface over the bridge spans has no gap window, so the gap permeance varies more with position;
    # 12 positions reach 0.23 % (Ref-I) where they reached 0.2 %
    assert e12 < 0.003 and (e12 < e5 or e5 < 1e-3)


def test_ripple_period_average_equals_full_period(parts):
    """D54: averaging over one slot pitch leaves the Prius 6th-harmonic ripple in the average; over the ripple
    period it does not. Ref-I: the two spans coincide."""
    d, sp, rp = parts[REF_V]
    I = d.operating.Imax_A
    i_d, i_q = -0.3 * I, 0.6 * I
    period = 2 * math.pi / sp.p
    full = direct(sp, rp, sp.phi_A + (np.arange(96) + 0.5 - 48) * period / 96, i_d, i_q)
    ripple = direct(sp, rp, fmap.averaging_positions(sp, 48, "ripple_period"), i_d, i_q)
    slot = direct(sp, rp, fmap.averaging_positions(sp, 48, "slot_pitch"), i_d, i_q)
    s = abs(full[1])
    assert max(abs(ripple[0] - full[0]), abs(ripple[1] - full[1])) < 5e-4 * s
    assert abs(slot[0] - full[0]) > 2e-3 * s                       # about 0.9 % of lambda_q here
    T = [1.5 * sp.p * (x[0] * i_q - x[1] * i_d) for x in (full, ripple, slot)]
    assert T[1] == pytest.approx(T[0], rel=2e-3)
    assert abs(T[2] / T[0] - 1) > 0.01                               # about -3 % at this point


def test_default_span_is_ripple_period_and_slot_option_runs(parts):
    """D55: the dq ripple period is the default span; one slot pitch stays available."""
    _, sp, _ = parts[REF_V]
    assert FluxMapSettings().span == "ripple_period"
    fm = fmap.flux_map(load(REF_V), FluxMapSettings(n_id=4, n_iq=4, n_theta=3), cache=False)
    assert fm.positions[-1] - fm.positions[0] == pytest.approx(2 * sp.tau * 2 / 3)
    fm = fmap.flux_map(load(REF_V), FluxMapSettings(n_id=4, n_iq=4, n_theta=3, span="slot_pitch"), cache=False)
    assert fm.positions[-1] - fm.positions[0] == pytest.approx(sp.tau * 2 / 3)


# --- linear steel ----------------------------------------------------------------------------------------------

def test_linear_steel_map_is_linear(parts):
    """With linear steel the map is affine: lambda_d = psi_m + Ld id, lambda_q = Lq iq (no cross terms)."""
    d = load(REF_I)
    fm = fmap.flux_map(d, FluxMapSettings(n_id=5, n_iq=5, saturable=False), cache=False)
    assert fm.info["saturable"] is False
    I_d, I_q = np.meshgrid(fm.id_A, fm.iq_A, indexing="ij")
    A = np.column_stack([np.ones(I_d.size), I_d.ravel(), I_q.ravel()])
    for z in (fm.lambda_d, fm.lambda_q):
        coef, res, *_ = np.linalg.lstsq(A, z.ravel(), rcond=None)
        assert np.max(np.abs(A @ coef - z.ravel())) < 1e-10 * np.abs(fm.lambda_q).max()
    sp, rp = machine.machine_parts(d, saturable=False)
    lp = builder.linear_parameters(sp, rp, n_theta=3)
    Ld = (fm.lambda_d[-1, 4] - fm.lambda_d[0, 4]) / (fm.id_A[-1] - fm.id_A[0])
    Lq = (fm.lambda_q[-1, -1] - fm.lambda_q[-1, 4]) / fm.iq_A[-1]
    # different (but equally valid) position sets: agree to the slotting-average level
    assert fm.lambda_d[-1, 4] == pytest.approx(lp.psi_m, rel=0.02)
    assert Ld == pytest.approx(lp.Ld, rel=0.03) and Lq == pytest.approx(lp.Lq, rel=0.03)


# --- cache -----------------------------------------------------------------------------------------------------------

def test_key_ignores_name_and_operating_but_not_physics():
    d = load(REF_I)
    k0 = fmap.map_key(d, SMALL)
    assert k0 == fmap.map_key(d.model_copy(deep=True), SMALL)
    assert len(k0) == 64
    same = d.model_copy(deep=True)
    same.name = "renamed"
    same.description = "x"
    same.operating.Vdc_V *= 2
    same.operating.speed_max_rpm *= 2
    assert fmap.map_key(same, SMALL) == k0
    changed = []
    for edit in (lambda x: setattr(x.stator, "g_mm", x.stator.g_mm * 1.1),
                 lambda x: setattr(x.materials, "Tm_C", x.materials.Tm_C + 20),
                 lambda x: setattr(x.rotor, "magnet_fill", 0.8),
                 lambda x: setattr(x.operating, "Imax_A", x.operating.Imax_A * 1.5)):
        x = d.model_copy(deep=True)
        edit(x)
        changed.append(fmap.map_key(x, SMALL))
    changed.append(fmap.map_key(d, FluxMapSettings(n_id=5, n_iq=5, n_theta=4)))
    changed.append(fmap.map_key(d, FluxMapSettings(n_id=5, n_iq=5, span="slot_pitch")))
    changed.append(fmap.map_key(d, SMALL, bridge_model="flux_source"))
    changed.append(fmap.map_key(d, FluxMapSettings(n_id=5, n_iq=5, I_max_A=d.operating.Imax_A)))  # same grid
    assert len(set(changed[:-1]) | {k0}) == len(changed[:-1]) + 1
    assert changed[-1] != k0              # settings differ (explicit I_max_A) even though the grid is the same


def test_memory_cache_hit_and_eviction():
    d = load(REF_I)
    c = FluxMapCache(max_items=1)
    fm1 = fmap.flux_map(d, SMALL, cache=c)
    assert (c.hits, c.misses) == (0, 1)
    assert fmap.flux_map(d, SMALL, cache=c) is fm1
    assert c.hits == 1
    s2 = FluxMapSettings(n_id=4, n_iq=4, n_theta=1)
    fmap.flux_map(d, s2, cache=c)
    assert fm1.key not in c and len(c) == 1                     # evicted
    assert fmap.flux_map(d, SMALL, cache=c) is not fm1


def test_default_cache_used(monkeypatch):
    d = load(REF_I)
    s = FluxMapSettings(n_id=4, n_iq=4, n_theta=1)
    fmap.default_cache().clear()
    a = fmap.flux_map(d, s)
    assert fmap.flux_map(d, s) is a
    assert fmap.flux_map(d, s, cache=False) is not a
    fmap.default_cache().clear()


def test_disk_cache_round_trip(tmp_path):
    d = load(REF_I)
    c = FluxMapCache(tmp_path)
    fm = fmap.flux_map(d, SMALL, cache=c)
    files = list(tmp_path.glob("*.ipm.cache"))
    assert [f.name for f in files] == [f"{fm.key}.ipm.cache"]
    c2 = FluxMapCache(tmp_path)                                 # new process, empty memory
    fm2 = fmap.flux_map(d, SMALL, cache=c2)
    assert c2.disk_hits == 1 and fm2 is not fm
    for name in ("id_A", "iq_A", "lambda_d", "lambda_q", "lambda_d_pos", "lambda_q_pos", "positions",
                 "iterations", "solve_ms"):
        assert np.array_equal(getattr(fm, name), getattr(fm2, name))
    assert fm2.settings == fm.settings and fm2.p == fm.p and fm2.key == fm.key
    assert fm2.peak_B.keys() == fm.peak_B.keys()
    assert all(np.array_equal(fm.peak_B[g], fm2.peak_B[g]) for g in fm.peak_B)
    assert fm2.lambda_dq(-20.0, 10.0) == fm.lambda_dq(-20.0, 10.0)
    c2.clear(disk=True)
    assert not list(tmp_path.glob("*.ipm.cache"))


def test_disk_cache_ignores_corrupt_or_foreign_files(tmp_path):
    d = load(REF_I)
    key = fmap.map_key(d, SMALL)
    (tmp_path / f"{key}.ipm.cache").write_bytes(b"not a flux map")
    c = FluxMapCache(tmp_path)
    fm = fmap.flux_map(d, SMALL, cache=c)
    assert c.disk_hits == 0 and c.misses == 1
    assert FluxMap.from_bytes((tmp_path / f"{key}.ipm.cache").read_bytes()).key == key     # replaced
    # a valid map stored under another key is not accepted
    other = tmp_path / ("0" * 64 + ".ipm.cache")
    other.write_bytes(fm.to_bytes())
    assert FluxMapCache(tmp_path).get("0" * 64) is None


def test_progress_and_cancel():
    d = load(REF_I)
    s = FluxMapSettings(n_id=4, n_iq=4, n_theta=2)
    seen = []
    fmap.flux_map(d, s, cache=False, progress=lambda k, n: seen.append((k, n)))
    assert seen[-1] == (32, 32) and len(seen) == 32
    with pytest.raises(fmap.FluxMapCancelled):
        fmap.flux_map(d, s, cache=False, progress=lambda k, n: k < 5)


def test_map_through_flux_source_bridges():
    """Other bridge models flow through rotor_kw (CP5 options)."""
    d = load(REF_I)
    fm = fmap.flux_map(d, FluxMapSettings(n_id=4, n_iq=4, n_theta=1), cache=False, bridge_model="flux_source")
    assert fm.info["bridge_model"] == "flux_source"
