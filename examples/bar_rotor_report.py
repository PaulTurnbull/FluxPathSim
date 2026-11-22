"""WP11 review artifacts: Ref-I bar-rotor network overlay and linear parameters.

    python examples/bar_rotor_report.py  [output folder]

Writes ``network_overlay_ref_i.png`` (no-load network, line width ~ |flux|) and
``bar_rotor_report.md`` (psi_m, Ld, Lq, leakage split, position dependence, an
independent hand estimate, and a magnet-fill sweep from SynRM to full IPM).
"""

import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from fluxpathsim.mec.builder import build_stator_part, flux_linkage, linear_parameters
from fluxpathsim.mec.plot import default_draw_angle, draw_network
from fluxpathsim.mec.rotor_networks import rotor_part
from fluxpathsim.model import MotorDesign, derived

ROOT = Path(__file__).resolve().parents[1]
MU0 = 4e-7 * math.pi


def hand_estimate(d) -> float:
    """Magnet + Carter gap per pole, saturated bridges as fixed leakage (B_sat 2.0 T), barrier leakage
    ignored; rectangular gap field over the pole-cap arc; psi_m = kw1 Nph Phi_1."""
    der = derived(d)
    g, s, w = der.rotor, d.stator, d.winding
    from fluxpathsim.model import _magnet_state
    m = _magnet_state(d)
    L = s.L_mm * 1e-3
    r = (s.Dsi_mm - s.g_mm) / 2e3
    p = w.poles // 2
    Am = g.magnet_face_mm * 1e-3 * L
    Phi_b = 2 * 2.0 * g.regions["bridge"].width_mm * 1e-3 * L * d.materials.kst
    Ag = 2 * g.phi_OT * r * L
    ge = s.g_mm * 1e-3 * der.carter
    Phi_g = (m.Br_T * Am - Phi_b) / (1 + m.mu_r * Am * ge / (g.inputs.lm * 1e-3 * Ag))
    alpha = g.phi_OT / g.inputs.psi
    B1 = 4 / math.pi * Phi_g / Ag * math.sin(alpha * math.pi / 2)
    return der.winding.kw1 * w.Nph * 2 * B1 * r * L / p


def with_rotor(d, **kw):
    data = d.model_dump()
    data["rotor"].update(kw)
    return MotorDesign.model_validate(data)


def main(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    d = MotorDesign.load(ROOT / "benchmarks" / "ref_i_oilpump.ipm.json")
    sp = build_stator_part(d)
    rp = rotor_part(d, sp)
    f0 = flux_linkage(sp, rp, sp.phi_A, 0.0, 0.0)
    th = default_draw_angle(sp)                          # rotor poles fill the stator sector window
    fdraw = flux_linkage(sp, rp, th, 0.0, 0.0)
    fig, ax = plt.subplots(figsize=(11, 8))
    draw_network(d, sp, rp, th, ax=ax, solution=fdraw.solution,
                 title="Ref-I modelled sector (2 poles, 3 teeth): linear MEC at no load, line width ~ |flux|")
    fig.tight_layout()
    fig.savefig(out / "network_overlay_ref_i.png", dpi=140)
    plt.close(fig)

    lp1 = linear_parameters(sp, rp, n_theta=1)
    lp3 = linear_parameters(sp, rp, n_theta=3)
    s = f0.solution
    mag, br, ba = s.flux("r.magnet0"), s.flux("r.bridge0_L"), s.flux("r.barrier0_L")
    pos = [flux_linkage(sp, rp, sp.phi_A + k * (2 * math.pi / sp.p) / 36, 0, 0).lambda_d for k in range(36)]
    est = hand_estimate(d)
    lines = ["# WP11 bar rotor (Ref-I): linear MEC parameters", "",
             "Linear model: iron mu_r of M270-35A at 1.0 T (%.0f); bridges saturated, as flux sources at 2.0 T (D40); "
             "magnet N42SH at 120 degC (Br %.3f T, mu_r %.2f)." % (rp.info["mu_r_iron"], rp.info["Br_T"],
                                                                    rp.info["mu_r_magnet"]), "",
             "| Quantity | d-axis aligned (1 position) | Average of 3 positions over a slot pitch |", "|---|---|---|",
             f"| psi_m (mWb) | {lp1.psi_m * 1e3:.2f} | {lp3.psi_m * 1e3:.2f} |",
             f"| Ld (mH) | {lp1.Ld * 1e3:.3f} | {lp3.Ld * 1e3:.3f} |",
             f"| Lq (mH) | {lp1.Lq * 1e3:.3f} | {lp3.Lq * 1e3:.3f} |",
             f"| Saliency Lq/Ld | {lp1.saliency:.2f} | {lp3.saliency:.2f} |",
             f"| Characteristic current psi_m/Ld (A) vs Imax {d.operating.Imax_A:g} A pk | "
             f"{lp1.characteristic_current_A:.0f} | {lp3.characteristic_current_A:.0f} |", "",
             f"psi_m over one electrical period (36 positions): mean {np.mean(pos) * 1e3:.2f}, "
             f"min {min(pos) * 1e3:.2f}, max {max(pos) * 1e3:.2f} mWb.", "",
             "## Flux per pole at no load", "",
             "| Path | mWb | share of magnet flux |", "|---|---|---|",
             f"| Magnet | {mag * 1e3:.3f} | 100 % |",
             f"| Two saturated bridges | {2 * br * 1e3:.3f} | {2 * br / mag:.0%} |",
             f"| Two end barriers (air) | {2 * ba * 1e3:.3f} | {2 * ba / mag:.0%} |",
             f"| Into the air gap | {(mag - 2 * br - 2 * ba) * 1e3:.3f} | {(mag - 2 * br - 2 * ba) / mag:.0%} |", "",
             f"S3 default rule assumes 85 % reaches the gap; the network gives "
             f"{(mag - 2 * br - 2 * ba) / mag:.0%} (note for the S3 revisit at CP5).", "",
             "## Independent hand estimate", "",
             f"Magnet + Carter gap, saturated bridges as fixed leakage, barrier leakage ignored, rectangular field "
             f"over the pole-cap arc: psi_m = {est * 1e3:.2f} mWb. Network (3-position average) is "
             f"{lp3.psi_m / est - 1:+.1%} (barrier leakage is the main difference).", "",
             "## Magnet fill fraction sweep (D30): SynRM to IPM", "",
             "| Fill | psi_m (mWb) | Ld (mH) | Lq (mH) | Lq/Ld | psi_m/Ld (A) |", "|---|---|---|---|---|---|"]
    for fill in (0.0, 0.25, 0.5, 0.75, 1.0):
        dd = with_rotor(d, magnet_fill=fill)
        spf = build_stator_part(dd)
        lp = linear_parameters(spf, rotor_part(dd, spf), n_theta=3)
        lines.append(f"| {fill:.2f} | {lp.psi_m * 1e3:.2f} | {lp.Ld * 1e3:.3f} | {lp.Lq * 1e3:.3f} | "
                     f"{lp.saliency:.2f} | {lp.characteristic_current_A:.0f} |")
    lines += ["", "Linear-stage approximation (D40): the saturated-bridge flux is scaled with the fill fraction, so "
                  "psi_m falls to zero at fill 0 (SynRM). Ld barely changes with fill because the magnet's recoil "
                  "permeability (1.05) is close to air. The nonlinear model (WP14) treats bridge saturation properly; "
                  "a SynRM's unsaturated bridges will then raise Ld."]
    (out / "bar_rotor_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs")
