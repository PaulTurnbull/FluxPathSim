"""Point lists for the FEMM stages (WP07), on the MEC's own rotor positions and currents so that each FEMM solve
has an exact MEC counterpart.

* ``noload`` — id = iq = 0 at ``n`` rotor positions over one electrical period from the d-axis
  (``machine.electrical_period_positions``): phase flux-linkage waveforms, psi_1, and the convention check.
* ``mtpa`` — the spec §7.2 acceptance points: on the MEC's MTPA trajectory at 25 / 50 / 75 / 100 % of Imax, plus
  (0, iq) at the same iq (for the apparent Ld, D59) and (0, 0); each at the averaging positions (dq ripple
  period, n_theta).
* ``envelope`` — spot checks of the flux-weakening envelope (WP25, D87): the MEC's maximum-torque operating points
  at ``n`` speeds evenly spread above its base speed up to the maximum speed, at the averaging positions. FEMM at the
  MEC's own currents gives the flux-linkage error where the envelope is decided, at a fraction of a full map's cost.
* ``map`` — an n x n grid, id in [-k Imax, 0] by iq in [0, k Imax] (k = 1.2, as the MEC maps), at the averaging
  positions.
"""

from __future__ import annotations

import numpy as np

MTPA_FRACTIONS = (0.25, 0.5, 0.75, 1.0)


def parts(design):
    """Saturable MEC stator and rotor parts (the same as a run)."""
    from fluxpathsim.mec import machine
    return machine.machine_parts(design, saturable=True)


def averaging_positions(design, n_theta: int = 5, sp=None) -> np.ndarray:
    from fluxpathsim.fluxmap import averaging_positions as ap
    sp = sp if sp is not None else parts(design)[0]
    return ap(sp, n_theta)


def noload_points(design, n: int = 24, sp=None) -> list:
    from fluxpathsim.mec.machine import electrical_period_positions
    sp = sp if sp is not None else parts(design)[0]
    return [{"point": "noload", "position": k, "theta_r": float(th), "id": 0.0, "iq": 0.0}
            for k, th in enumerate(electrical_period_positions(sp, n))]


def mtpa_points(design, n_theta: int = 5, fractions=MTPA_FRACTIONS, machine=None, sp=None) -> list:
    """MTPA points from the MEC (flux maps at the default settings unless ``machine`` is given)."""
    from fluxpathsim import performance
    m = machine if machine is not None else performance.machine_model(design)
    pos = averaging_positions(design, n_theta, sp)
    pts = []
    base = [("zero", 0.0, 0.0)]
    for f in fractions:
        _, i_d, i_q, _ = m.mtpa(f * m.Imax)
        base += [(f"mtpa_{f:g}", float(i_d), float(i_q)), (f"q_{f:g}", 0.0, float(i_q))]
    for name, i_d, i_q in base:
        for k, th in enumerate(pos):
            pts.append({"point": name, "position": k, "theta_r": float(th), "id": i_d, "iq": i_q})
    return pts


def map_points(design, n: int = 11, n_theta: int = 3, k: float = 1.2, sp=None) -> list:
    Imax = float(design.operating.Imax_A)
    pos = averaging_positions(design, n_theta, sp)
    ids = np.linspace(-k * Imax, 0.0, n)
    iqs = np.linspace(0.0, k * Imax, n)
    pts = []
    for a, i_d in enumerate(ids):
        for b, i_q in enumerate(iqs):
            for j, th in enumerate(pos):
                pts.append({"point": f"g{a:02d}_{b:02d}", "position": j, "theta_r": float(th), "id": float(i_d),
                            "iq": float(i_q)})
    return pts


ENVELOPE_SPEEDS = 8


def envelope_speeds(machine, design, n: int = ENVELOPE_SPEEDS) -> np.ndarray:
    """n speeds above the MEC's base speed up to the maximum speed (empty if there is no range above base)."""
    nb = float(machine.base_speed())
    nmax = float(design.operating.speed_max_rpm)
    if not nmax > nb * 1.01:
        return np.array([])
    return nb + (nmax - nb) * np.arange(1, n + 1) / n


def envelope_points(design, n: int = ENVELOPE_SPEEDS, n_theta: int = 3, machine=None, sp=None) -> list:
    """The MEC's envelope operating points (maximum torque under the current and voltage limits) at
    :func:`envelope_speeds`, at the averaging positions. Point names ``env_<rpm>``; the speed is kept in the name
    so the comparison can rebuild it."""
    from fluxpathsim import performance
    m = machine if machine is not None else performance.machine_model(design)
    pos = averaging_positions(design, n_theta, sp)
    pts = []
    for rpm in envelope_speeds(m, design, n):
        op = m.max_torque(float(rpm))
        if op is None:
            continue
        for k, th in enumerate(pos):
            pts.append({"point": f"env_{rpm:.0f}", "position": k, "theta_r": float(th), "id": float(op.i_d),
                        "iq": float(op.i_q)})
    return pts
