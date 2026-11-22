"""WP36 review artifacts: Ref-S surface-magnet rotor network overlay (no load and Imax on MTPA, saturable MEC), the
analytic checks (slotless psi_m against the closed form, saliency at small current) and the Ref-S run summary.

    python examples/spm_network_report.py  [output folder]
"""

import math
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from fluxpathsim import api
from fluxpathsim.mec.builder import build_stator_part, flux_linkage, linear_parameters
from fluxpathsim.mec.machine import machine_parts
from fluxpathsim.mec.plot import default_draw_angle, draw_network
from fluxpathsim.mec.rotor_networks import rotor_part
from fluxpathsim.model import MotorDesign, _magnet_state, derived

ROOT = Path(__file__).resolve().parents[1]


def closed_form_psi_m(d) -> float:
    """Slotless, no leakage: radial magnet in series with the gap; rectangular field of the pole arc; fundamental."""
    der = derived(d)
    sm, mag, s = der.rotor.spm, _magnet_state(d), d.stator
    g_air = s.g_mm + d.rotor.sleeve_mm
    r_g = (s.Dsi_mm / 2 - g_air / 2) * 1e-3
    phi = mag.Br_T * sm.hm * 1e-3 / mag.mu_r / (math.log(sm.Rm / sm.Rbi) / mag.mu_r + g_air * 1e-3 / r_g)
    B1 = 4 / math.pi * phi / r_g * math.sin(d.rotor.pole_arc * math.pi / 2)
    return der.winding.kw1 * d.winding.Nph * 2 * B1 * r_g * s.L_mm * 1e-3 / (d.winding.poles // 2)


def variant(d, **rotor):
    return d.model_copy(update={"rotor": d.rotor.model_copy(update=rotor)})


def main(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    d = MotorDesign.load(ROOT / "benchmarks" / "ref_s_servo.ipm.json")
    sp, rp = machine_parts(d)
    th = default_draw_angle(sp)
    Im = d.operating.Imax_A
    res = api.run(d)
    r = res.rated
    fig, axs = plt.subplots(1, 2, figsize=(20, 9))
    draw_network(d, sp, rp, th, ax=axs[0], solution=flux_linkage(sp, rp, th, 0, 0).solution,
                 title="Ref-S surface magnets, modelled sector (5 poles, 6 teeth, anti-periodic): saturable MEC, "
                       "no load")
    draw_network(d, sp, rp, th, ax=axs[1], solution=flux_linkage(sp, rp, th, r.i_d, r.i_q).solution,
                 title=f"Same network on MTPA at Imax (id = {r.i_d:.2f} A, iq = {r.i_q:.2f} A)")
    fig.tight_layout()
    fig.savefig(out / "network_overlay_ref_s.png", dpi=110)
    plt.close(fig)

    lines = ["# Ref-S surface-magnet network (WP36, D125)", "", "![network](network_overlay_ref_s.png)", "",
             "## Slotless limit against the closed form", "",
             "Carter coefficient 1, no slot leakage, iron mu_r 1e7, linear; radial magnets; Ref-S otherwise. The closed",
             "form has no leakage between the poles, so the MEC reads a little lower.", "",
             "| Pole arc | Sleeve (mm) | MEC psi_m (mWb) | Closed form (mWb) | Difference | Lq / Ld |", "|---|---|---|---|---|---|"]
    for arc in (1.0, 0.8, 0.6):
        for sl in (0.0, 0.8):
            dv = variant(d, pole_arc=arc, sleeve_mm=sl)
            dv = dv.model_copy(update={"overrides": dv.overrides.model_copy(update={"carter": 1.0})})
            s0 = build_stator_part(dv, mu_r_iron=1e7, slot_leakage=False)
            p = linear_parameters(s0, rotor_part(dv, s0, mu_r_iron=1e7), n_theta=6)
            cf = closed_form_psi_m(dv)
            lines.append(f"| {arc:g} | {sl:g} | {p.psi_m * 1e3:.3f} | {cf * 1e3:.3f} | {100 * (p.psi_m / cf - 1):+.2f} % "
                         f"| {p.saliency:.3f} |")
    lines += ["", "## Saliency at small current (linear MEC, slotted, Ref-S stator)", "",
              "| Pole arc | Magnetization | psi_m (mWb) | Ld (mH) | Lq (mH) | Lq / Ld |", "|---|---|---|---|---|---|"]
    for arc, mag in ((1.0, "radial"), (0.8, "radial"), (0.6, "radial"), (0.8, "parallel")):
        dv = variant(d, pole_arc=arc, magnetization=mag)
        s0 = build_stator_part(dv)
        p = linear_parameters(s0, rotor_part(dv, s0), n_theta=6)
        lines.append(f"| {arc:g} | {mag} | {p.psi_m * 1e3:.3f} | {p.Ld * 1e3:.4f} | {p.Lq * 1e3:.4f} | {p.saliency:.3f} |")
    s = res.summary()
    lines += ["", "## Ref-S run (saturable, 21 x 21 x 5 map to id = +0.1 Imax)", "",
              f"psi_m {s['pm_psi_m_Wb'] * 1e3:.2f} mWb; on MTPA at Imax ({Im:g} A peak): Ld {s['pm_Ld_app_H'] * 1e3:.3f} mH, "
              f"Lq {s['pm_Lq_app_H'] * 1e3:.3f} mH, torque {r.T_em:.2f} N m at {s['rated_gamma_deg']:.1f} deg; base speed "
              f"{s['base_speed_rpm']:.0f} rpm, max power {s['max_power_W'] / 1e3:.2f} kW, rated efficiency "
              f"{100 * s['rated_efficiency']:.1f} %; flux map {res.timings['flux_map_s']:.1f} s, "
              f"{res.flux_map.info['n_solves']} solves. FEMM comparison at CP-F.", ""]
    lines += ["Design checks: " + "; ".join(f"{f.code} ({f.level})" for f in res.flags)]
    (out / "spm_network_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs")
