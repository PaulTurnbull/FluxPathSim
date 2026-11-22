"""Machine-level MEC analyses on the assembled network (WP14, D50).

* :func:`machine_parts` — stator and rotor parts of a design, linear or saturable.
* :func:`coenergy` — magnetic co-energy of a solved network (passive parts; magnets and coils
  are constant MMF sources).
* :func:`torque_dq` / :func:`torque_coenergy` — torque from the flux linkages,
  T = 3/2 p (lambda_d i_q - lambda_q i_d), and from virtual work, T = dW'/dtheta at constant
  phase currents (central difference). The second includes cogging; over a full electrical
  period both have the same average (energy balance), which is the WP14 cross-check.
* :func:`no_load` — the no-load solution over one electrical period: phase flux linkage
  waveform, fundamental psi_1, back-EMF at a speed, peak B per region, bridge B, solve
  statistics.

Torque and co-energy are for the whole machine (sector values times Q / Ns).
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

import numpy as np

from fluxpathsim.mec import builder
from fluxpathsim.mec.network import Solution

REGION_GROUPS = {                       # report groups: key prefix -> label
    "stator.tooth_tip": "stator tooth tip",
    "stator.tooth_body": "stator tooth body",
    "stator.yoke": "stator yoke",
    "rotor.pole_cap": "rotor pole cap",
    "rotor.bridge": "rotor bridge",
    "rotor.center_post": "rotor center post",
    "rotor.channel": "rotor channel (double V)",
    "rotor.q_rib": "rotor q-axis rib",
    "rotor.rotor_yoke": "rotor yoke",
    "rotor.magnet": "magnet",
}


def machine_parts(design, saturable: bool = True, bh=None, **rotor_kw):
    """(stator part, rotor part) of a design; saturable iron by default (WP14)."""
    from fluxpathsim.mec.rotor_networks import rotor_part

    sp = builder.build_stator_part(design, saturable=saturable, bh=bh)
    rp = rotor_part(design, sp, saturable=saturable, bh=bh, **rotor_kw)
    return sp, rp


def coenergy(sol: Solution) -> float:
    """Co-energy (J) of the passive parts of a solved network, with every MMF source (coil, magnet) held
    constant: linear branch 1/2 R phi^2; saturable branch l H phi - l A w(B). Flux-source branches are not
    energy-consistent (their flux is imposed), so a network with a carrying flux source is refused."""
    W = 0.0
    for k, br in enumerate(sol.network.branches):
        ph = float(sol.phi[k])
        if br.kind == "flux_source":
            if ph != 0.0:
                raise ValueError(f"Co-energy is undefined with flux-source branches ({br.name}); use the "
                                 "'saturable' or 'linear' bridge model.")
            continue
        if br.bh is None:
            W += 0.5 * br.R * ph * ph
        else:
            B = ph / br.area_m2
            W += br.length_m * float(br.bh.H(B)) * ph - br.length_m * br.area_m2 * float(br.bh.w(B))
    return W


def torque_dq(fl: builder.FluxLinkage, p: int) -> float:
    """T = 3/2 p (lambda_d i_q - lambda_q i_d) (N m)."""
    i_d, i_q = fl.i_dq
    return 1.5 * p * (fl.lambda_d * i_q - fl.lambda_q * i_d)


def torque_coenergy(sp, rp, theta_r: float, i_abc, dtheta: float | None = None, **solve_kw) -> float:
    """Instantaneous torque (N m) = dW'/dtheta at constant phase currents, central difference."""
    h = dtheta if dtheta is not None else sp.tau / 400
    W = []
    for th in (theta_r - h, theta_r + h):
        W.append(coenergy(builder.assemble(sp, rp, th, i_abc).solve(**solve_kw)))
    return sp.multiplier * (W[1] - W[0]) / (2 * h)


def electrical_period_positions(sp, n: int) -> np.ndarray:
    """n rotor angles evenly spread over one electrical period, starting at the d-axis (theta_e = 0)."""
    return sp.phi_A + np.arange(n) * (2 * math.pi / sp.p) / n


@dataclass
class TorqueCheck:
    T_dq_avg: float
    T_coenergy_avg: float
    T_dq: np.ndarray
    T_coenergy: np.ndarray
    positions: np.ndarray

    @property
    def rel_diff(self) -> float:
        return abs(self.T_coenergy_avg - self.T_dq_avg) / max(abs(self.T_dq_avg), 1e-30)

    @property
    def cogging_pk_pk(self) -> float:
        return float(np.ptp(self.T_coenergy))


def torque_check(sp, rp, i_d: float, i_q: float, n: int = 61, **solve_kw) -> TorqueCheck:
    """Average torque over one electrical period from the flux linkages and from virtual work.

    The MEC air-gap permeances are piecewise linear in rotor angle, so the virtual-work torque has
    corners at the slot-harmonic positions; a sample count that is a multiple of the slot-harmonic
    order (e.g. 24 or 48 for 12 slots per pole pair) lands on them and aliases the ripple into the
    average. Use a prime n (default 61)."""
    pos = electrical_period_positions(sp, n)
    tdq, tco = [], []
    for th in pos:
        fl = builder.flux_linkage(sp, rp, th, i_d, i_q, **solve_kw)
        tdq.append(torque_dq(fl, sp.p))
        tco.append(torque_coenergy(sp, rp, th, fl.i_abc, **solve_kw))
    tdq, tco = np.array(tdq), np.array(tco)
    return TorqueCheck(float(tdq.mean()), float(tco.mean()), tdq, tco, pos)


@dataclass
class NoLoad:
    positions: np.ndarray                 # rotor angles (mechanical, rad), one electrical period
    lambda_abc: np.ndarray                # (n, 3) phase flux linkage (Wb)
    psi_1: float                          # fundamental amplitude of the phase flux linkage (Wb)
    harmonics: dict                       # odd harmonic order -> amplitude / fundamental
    lambda_d_avg: float                   # mean lambda_d over the period (Wb)
    peak_B: dict                          # region group label -> max |B| over branches and positions (T)
    peak_B_key: dict                      # region key -> max |B| over positions (drawing hook, D32)
    B_at_d_axis: dict                     # region key -> |B| at theta_e = 0
    bridge_B: dict                        # bridge / post branch name -> |B| at theta_e = 0 (T)
    magnet_B: dict                        # magnet branch name -> B at theta_e = 0 (T, + = magnetized direction)
    iterations: list
    solve_ms: list
    p: int
    info: dict = field(default_factory=dict)

    def back_emf(self, rpm: float) -> dict:
        """Back-EMF at rpm: fundamental phase rms, phase and line-line rms of the full waveform (V)."""
        w_e = self.p * rpm * 2 * math.pi / 60
        n = len(self.positions)
        lam = self.lambda_abc - self.lambda_abc.mean(axis=0)
        k = np.fft.rfftfreq(n, 1.0 / n)                                   # harmonic order
        spec = np.fft.rfft(lam, axis=0)
        e = np.fft.irfft(1j * k[:, None] * w_e * spec, n=n, axis=0)        # d lambda / dt
        e_ll = e[:, 0] - e[:, 1]
        return {"E1_phase_rms_V": w_e * self.psi_1 / math.sqrt(2),
                "E_phase_rms_V": float(np.sqrt(np.mean(e[:, 0] ** 2))),
                "E_LL_rms_V": float(np.sqrt(np.mean(e_ll ** 2))),
                "E1_LL_rms_V": math.sqrt(3) * w_e * self.psi_1 / math.sqrt(2),
                "frequency_Hz": w_e / (2 * math.pi)}


def full_machine_keys(by_key: dict, sp, rp) -> dict:
    """Copy sector values {key: |B|} onto every periodic image of the full machine, so a drawing of any view
    is coloured (stator index j -> j + m Ns, rotor pole k -> k + m poles_in_sector; |B| is the same on
    anti-periodic images)."""
    import re

    n_st = sp.Q // sp.Ns
    poles_sec = rp.info.get("poles", 1)
    n_rot = (2 * sp.p) // poles_sec
    out = dict(by_key)
    for key, v in by_key.items():
        m_ = re.match(r"^(stator|rotor)(\.[a-z_]+)\[(\d+)\](.*)$", key)
        if not m_:
            continue
        part, reg, i0, rest = m_.group(1), m_.group(2), int(m_.group(3)), m_.group(4)
        step, count, mod = (sp.Ns, n_st, sp.Q) if part == "stator" else (poles_sec, n_rot, 2 * sp.p)
        for m in range(1, count):
            k2 = f"{part}{reg}[{(i0 + m * step) % mod}]{rest}"
            out[k2] = max(out.get(k2, 0.0), v)
    return out


def _group(key: str) -> str | None:
    for pre, label in REGION_GROUPS.items():
        if key.startswith(pre):
            return label
    return None


def no_load(sp, rp, n: int = 48, **solve_kw) -> NoLoad:
    """No-load solution at n rotor positions over one electrical period (warm start not possible across
    positions: the air-gap branches change)."""
    pos = electrical_period_positions(sp, n)
    lam, ld, its, ms = [], [], [], []
    peak_key: dict = {}
    first = None
    for th in pos:
        t0 = time.perf_counter()
        fl = builder.flux_linkage(sp, rp, th, 0.0, 0.0, **solve_kw)
        ms.append((time.perf_counter() - t0) * 1e3)
        its.append(fl.solution.info.get("iterations", 0))
        lam.append(fl.lambda_abc)
        ld.append(fl.lambda_d)
        bk = fl.solution.by_key()
        for k_, v in bk.items():
            peak_key[k_] = max(peak_key.get(k_, 0.0), v)
        if first is None:
            first = fl.solution
    lam = np.array(lam)
    spec = np.fft.rfft(lam[:, 0]) * 2 / n
    psi_1 = float(abs(spec[1]))
    harm = {h: float(abs(spec[h]) / psi_1) for h in range(3, n // 2, 2)}
    peak = {}
    for k_, v in peak_key.items():
        gname = _group(k_)
        if gname:
            peak[gname] = max(peak.get(gname, 0.0), v)
    net = first.network
    bridge_B, magnet_B = {}, {}
    for kb, br in enumerate(net.branches):
        if br.key.startswith(("rotor.bridge", "rotor.center_post")) and br.area_m2:
            bridge_B[br.name] = abs(float(first.phi[kb]) / br.area_m2)
        if br.key.startswith("rotor.magnet") and br.area_m2:
            sgn = 1.0 if br.Fs >= 0 else -1.0
            magnet_B[br.name] = sgn * float(first.phi[kb]) / br.area_m2
    return NoLoad(pos, lam, psi_1, harm, float(np.mean(ld)), peak, peak_key, first.by_key(), bridge_B,
                  magnet_B, its, ms, sp.p,
                  info={"saturable": sp.info.get("saturable", False), "bridge_model": rp.info.get("bridge_model")})
