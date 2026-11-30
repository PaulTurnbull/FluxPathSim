"""WP40 (D135, reviewer issues 2 and 3): efficiency and loss maps that fill the region under the torque-speed curve
and solve in under a second (coarse 20 x 20) by treating each speed's cells together: the control-law table where
the voltage allows, crossings of the voltage-limit boundary with Newton on torque and voltage (or along the
current-limit arc) elsewhere. The v1 one-search-per-cell algorithm stays as ``method="exact"`` and is the reference."""

import time
from pathlib import Path

import numpy as np
import pytest

from fluxpathsim import api
from fluxpathsim import performance as perf
from fluxpathsim.fluxmap import FluxMapSettings
from fluxpathsim_gui.prefs import Preferences
from fluxpathsim_gui.run import RunSettings

ROOT = Path(__file__).resolve().parents[1] / "benchmarks"
PUBLIC = ("ref_v_prius2004", "ref_i_oilpump", "ref_h_hairpin", "ref_w_doublev", "ref_s_servo")


def machine(name):
    d = api.load(ROOT / f"{name}.ipm.json")
    return d, perf.machine_model(d)


@pytest.fixture(scope="module")
def prius():
    return machine("ref_v_prius2004")


def _compare(m, em, cells):
    """Largest |efficiency difference| (points) and |loss difference| (%) against the exact search."""
    de, dl = [], []
    for a, b in cells:
        r, T = float(em.rpm[b]), float(em.T_grid[a, b])
        op = m.torque_request(T, r)
        assert op is not None, (r, T)
        de.append(abs(100 * (em.efficiency[a, b] - op.efficiency)))
        dl.append(abs(em.losses["total"][a, b] / op.losses["total"] - 1) * 100)
        assert em.I[a, b] <= op.I * (1 + 1e-4)                         # no more current than the search
    return max(de), max(dl)


def test_map_fills_to_the_envelope(prius):
    d, m = prius
    em = perf.efficiency_map(m, rpm_max=d.operating.speed_max_rpm, n_speed=20, n_torque=20)
    assert em.efficiency.shape == (21, 21) and em.rpm[0] == 0 and em.fraction[0] == 0 and em.fraction[-1] == 1
    assert np.isfinite(em.efficiency).all() and em.info["unsolved_inside_envelope"] == 0
    assert np.allclose(em.T_grid[-1], em.T_max) and np.allclose(em.T_grid[0], 0)    # top row on the envelope
    assert np.all(em.efficiency[0] == 0) and np.all(em.efficiency[:, 0] == 0)       # no shaft power there
    assert set(em.region[1:, 1:].ravel()) <= {"MTPA", "FW", "MTPV"} and "FW" in em.region
    e, n, T = em.peak()
    assert 0.95 < e < 0.98 and 0 < n and 0 < T < em.T_max.max()


def test_fast_matches_exact_search_quick(prius):
    d, m = prius
    em = perf.efficiency_map(m, rpm_max=d.operating.speed_max_rpm, n_speed=10, n_torque=10)
    cells = [(a, b) for a in (1, 3, 6, 9) for b in (2, 5, 8, 10)]
    de, dl = _compare(m, em, cells)
    assert de < 0.05 and dl < 0.05


@pytest.mark.slow
@pytest.mark.parametrize("name", PUBLIC)
def test_accuracy_gate_against_exact_search(name):
    """Every inner cell of the coarse map within 0.2 points of efficiency and 1 % of loss of the exact search
    (measured Nov 30: at most 0.033 points and 0.023 %)."""
    d, m = machine(name)
    em = perf.efficiency_map(m, rpm_max=d.operating.speed_max_rpm, n_speed=20, n_torque=20)
    cells = [(a, b) for b in range(1, len(em.rpm)) for a in range(1, len(em.fraction) - 1)]
    de, dl = _compare(m, em, cells)
    assert de < 0.2 and dl < 1.0


@pytest.mark.slow
def test_speed_coarse_and_fine():
    """Coarse under 1 s, fine (50 x 50) under 4 s (D135; measured here 0.13-0.78 s and 0.3-1.9 s). Bounds doubled
    for slower test machines."""
    for name in PUBLIC:
        d, m = machine(name)
        m.mtpa_table()
        for grid, limit in ((perf.EFF_MAP_GRIDS["coarse"], 2.0), (perf.EFF_MAP_GRIDS["fine"], 8.0)):
            t = time.perf_counter()
            em = perf.efficiency_map(m, rpm_max=d.operating.speed_max_rpm, n_speed=grid[0], n_torque=grid[1])
            assert time.perf_counter() - t < limit, (name, grid)
            assert np.isfinite(em.efficiency).mean() > 0.995


@pytest.mark.slow
@pytest.mark.parametrize("name", ("ref_w_doublev", "ref_i_oilpump"))
def test_every_cell_within_the_current_limit_and_search(name):
    """Every cell, including the thin sliver beside the corner of the current and voltage limits at high speed
    (Ref-W; the arc finish), is solved, within the current limit, and needs no more current than the search."""
    d, m = machine(name)
    em = perf.efficiency_map(m, rpm_max=d.operating.speed_max_rpm, n_speed=12, n_torque=20)
    assert np.isfinite(em.efficiency).all() and np.all(em.I <= m.Imax * (1 + 1e-9))
    TG = em.T_grid
    for b, r in enumerate(em.rpm[1:], start=1):
        for a in range(1, TG.shape[0] - 1):
            op = m.torque_request(float(TG[a, b]), float(r))
            if op is not None:
                assert em.I[a, b] <= op.I * (1 + 1e-4)


def test_rectangular_levels_still_work(prius):
    d, m = prius
    em = perf.efficiency_map(m, rpm=[1000.0, 4000.0], torque=[50.0, 200.0, 380.0])
    assert em.torque.shape == (3,) and em.fraction is None and em.T_grid.shape == (3, 2)
    assert np.isfinite(em.efficiency[:2, 0]).all() and np.isnan(em.efficiency[2, 1])   # above the envelope: nan


def test_exact_method_is_the_v1_algorithm(prius):
    d, m = prius
    em = perf.efficiency_map(m, rpm=[2000.0], torque=[100.0, 180.0], method="exact")
    assert em.info["method"] == "exact"
    for a, T in enumerate(em.torque):
        assert em.efficiency[a, 0] == pytest.approx(m.torque_request(T, 2000.0).efficiency, rel=1e-12)
    with pytest.raises(ValueError):
        perf.efficiency_map(m, rpm=[1.0], method="other")


def test_id0_control_and_surface_magnets():
    d, m = machine("ref_s_servo")
    d2 = d.model_copy(deep=True)
    d2.operating.control = "id0"
    m2 = perf.machine_model(d2)
    em = perf.efficiency_map(m2, rpm_max=d2.operating.speed_max_rpm, n_speed=8, n_torque=8)
    assert np.isfinite(em.efficiency).all()
    assert "id=0" in set(em.region.ravel())
    assert np.allclose(em.T_max, [m2.max_torque(float(r)).T_shaft for r in em.rpm])


def test_run_settings_defaults_and_resolution():
    s = RunSettings()
    assert s.efficiency_map is True and s.eff_map_fine is False                       # D135
    o = s.options()
    assert o.efficiency_map and (o.n_eff_speed, o.n_eff_torque) == perf.EFF_MAP_GRIDS["coarse"] == (20, 20)
    o = RunSettings(eff_map_fine=True).options()
    assert (o.n_eff_speed, o.n_eff_torque) == perf.EFF_MAP_GRIDS["fine"] == (50, 50)
    assert api.RunOptions().n_eff_speed == 20 and api.RunOptions().efficiency_map is False   # scripts: opt in


def test_preferences_turn_the_map_on_once_after_the_upgrade():
    old = {"run": {"grid_points": 21, "n_theta": 5, "efficiency_map": False, "back_emf_rpm": 1000.0}}
    assert Preferences.from_dict(old).run.efficiency_map is True                     # saved before 1.1.1
    new = {"run": {"efficiency_map": False, "eff_map_fine": True}}
    p = Preferences.from_dict(new)
    assert p.run.efficiency_map is False and p.run.eff_map_fine is True               # the user's choice since
    assert Preferences.from_dict(p.to_dict()).run == p.run


def test_loss_and_efficiency_plots_follow_the_envelope(prius):
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.figure import Figure

    from fluxpathsim_gui import result_plots as rp

    d, m = prius
    res = api.run(d, api.RunOptions(map_settings=FluxMapSettings(n_id=11, n_iq=11, n_theta=3), efficiency_map=True,
                                    n_eff_speed=8, n_eff_torque=8))
    fig = Figure()
    axes = rp.plot_losses(fig, res)
    assert len(axes) == 2
    top = max(c.get_paths()[0].vertices[:, 1].max() for c in axes[1].collections if c.get_paths()
              and len(c.get_paths()[0].vertices))
    assert top >= 0.99 * res.efficiency_map.T_max.max()                              # colour up to the curve
