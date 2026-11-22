"""WP12 review artifacts: Ref-V (Prius 2004) V-rotor network overlay and linear parameters.

    python examples/v_rotor_report.py  [output folder]
"""

import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from fluxpathsim.mec.builder import build_stator_part, flux_linkage, linear_parameters
from fluxpathsim.mec.plot import default_draw_angle, draw_network
from fluxpathsim.mec.rotor_networks import rotor_part
from fluxpathsim.model import MotorDesign, check, derived

ROOT = Path(__file__).resolve().parents[1]


def variant(d, **rotor):
    data = d.model_dump()
    data["rotor"].update(rotor)
    return MotorDesign.model_validate(data)


def main(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    d = MotorDesign.load(ROOT / "benchmarks" / "ref_v_prius2004.ipm.json")
    sp = build_stator_part(d)
    rp = rotor_part(d, sp)
    fig, ax = plt.subplots(figsize=(11, 8))
    th = default_draw_angle(sp)
    draw_network(d, sp, rp, th, ax=ax, solution=flux_linkage(sp, rp, th, 0, 0).solution,
                 title="Ref-V (Prius 2004) modelled sector (1 pole, 6 teeth, anti-periodic): linear MEC at no load")
    fig.tight_layout()
    fig.savefig(out / "network_overlay_ref_v.png", dpi=140)
    plt.close(fig)

    rows = {m: linear_parameters(sp, rotor_part(d, sp, bridge_model=m), 3)
            for m in ("flux_source", "magnet_reduction", "linear")}
    psi_meas = derived(d).winding.kw1 * 72 * 2.40e-3
    s = flux_linkage(sp, rp, sp.phi_A, 0, 0).solution
    mag = s.flux("r.magnet0_L") + s.flux("r.magnet0_R")
    has_post = any(b.name == "r.post0" for b in s.network.branches)
    br, ba = s.flux("r.bridge0_L"), s.flux("r.barrier0_L")
    post = s.flux("r.post0") if has_post else 0.0
    Bk = s.by_key()
    lines = ["# WP12 V rotor (Ref-V, Prius 2004): linear MEC parameters", "",
             f"Linear model: iron mu_r of M19-29G at 1.0 T ({rp.info['mu_r_iron']:.0f}); bridges and center post "
             f"saturated at 2.0 T (D40-D42); {d.materials.magnet} at 25 degC (Br {rp.info['Br_T']:.3f} T).", "",
             "| Bridge / post treatment | psi_m (mWb) | Ld (mH) | Lq (mH) | Lq/Ld | psi_m/Ld (A) |",
             "|---|---|---|---|---|---|"]
    for m, p in rows.items():
        lines.append(f"| {m} | {p.psi_m * 1e3:.1f} | {p.Ld * 1e3:.3f} | {p.Lq * 1e3:.3f} | {p.saliency:.2f} | "
                     f"{p.characteristic_current_A:.0f} |")
    fs = rows["flux_source"]
    lines += ["", "## Against published Prius data (provisional; the check is nonlinear, CP5 / CP8)", "",
              "| Quantity | Linear MEC | Published | Difference |", "|---|---|---|---|",
              f"| psi_m (mWb), from measured back-EMF 85.7 V LL rms at 1000 rpm, 25 degC | {fs.psi_m * 1e3:.1f} | "
              f"{psi_meas * 1e3:.1f} | {fs.psi_m / psi_meas - 1:+.0%} |",
              f"| Ld (mH), ORNL static (conditions not stated) | {fs.Ld * 1e3:.2f} | 1.92 | {fs.Ld / 1.92e-3 - 1:+.0%} |",
              f"| Lq (mH), ORNL static (conditions not stated) | {fs.Lq * 1e3:.2f} | about 5 | "
              f"{fs.Lq / 5e-3 - 1:+.0%} |", "",
              "The linear model has no iron saturation: at no load it already shows "
              f"{Bk['rotor.pole_cap[0]']:.2f} T in the pole cap, {Bk['rotor.rotor_yoke[0]']:.2f} T in the rotor yoke "
              f"and {max(v for k, v in Bk.items() if k.startswith('stator.tooth_body')):.2f} T in the teeth, so psi_m "
              "and Lq are expected to fall in the nonlinear model (WP14). Ref-V rotor measured from ORNL/TM-2005/33 "
              f"Fig. 21 (D45): rotor yoke {derived(d).rotor.yoke_min_mm:.1f} mm under the pole centre.", "",
              "## Flux per pole at no load", "", "| Path | mWb | share of magnet flux |", "|---|---|---|",
              f"| Two magnets | {mag * 1e3:.3f} | 100 % |",
              f"| Two saturated bridges | {2 * br * 1e3:.3f} | {2 * br / mag:.0%} |",
              *([f"| Saturated center post | {post * 1e3:.3f} | {post / mag:.0%} |"] if has_post else
                ["| Center post | none (one V pocket per pole, D45) | |"]),
              f"| Two end barriers (air) | {2 * ba * 1e3:.3f} | {2 * ba / mag:.0%} |",
              f"| Into the air gap | {(mag - 2 * br - post - 2 * ba) * 1e3:.3f} | "
              f"{(mag - 2 * br - post - 2 * ba) / mag:.0%} |", "",
              "## V angle sweep (same magnets, post and depth)", "",
              "| alpha (deg) | psi_m (mWb) | Ld (mH) | Lq (mH) | Lq/Ld |", "|---|---|---|---|---|"]
    for a in (130, 140, 145, 150, 160, 170):
        v = variant(d, alpha_deg=float(a))
        if any(i.level == "error" for i in check(v)):
            lines.append(f"| {a} | invalid geometry | | | |")
            continue
        p = linear_parameters(build_stator_part(v), rotor_part(v, build_stator_part(v)), 3)
        lines.append(f"| {a} | {p.psi_m * 1e3:.1f} | {p.Ld * 1e3:.3f} | {p.Lq * 1e3:.3f} | {p.saliency:.2f} |")
    (out / "v_rotor_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs")
