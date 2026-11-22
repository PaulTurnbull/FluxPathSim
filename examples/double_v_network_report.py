"""WP35 review artifacts: Ref-W double-V rotor network overlay, no load and a load point (saturable MEC), and a
short comparison with Ref-H (same stator and winding, single V).

    python examples/double_v_network_report.py  [output folder]
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from fluxpathsim import api
from fluxpathsim.mec.builder import flux_linkage
from fluxpathsim.mec.machine import machine_parts
from fluxpathsim.mec.plot import default_draw_angle, draw_network
from fluxpathsim.model import MotorDesign

ROOT = Path(__file__).resolve().parents[1]


def main(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    d = MotorDesign.load(ROOT / "benchmarks" / "ref_w_doublev.ipm.json")
    sp, rp = machine_parts(d)
    th = default_draw_angle(sp)
    Im = d.operating.Imax_A
    fig, axs = plt.subplots(1, 2, figsize=(20, 9))
    draw_network(d, sp, rp, th, ax=axs[0], solution=flux_linkage(sp, rp, th, 0, 0).solution,
                 title="Ref-W double V, modelled sector (1 pole, 6 teeth, anti-periodic): saturable MEC at no load")
    draw_network(d, sp, rp, th, ax=axs[1], solution=flux_linkage(sp, rp, th, -0.45 * Im, 0.75 * Im).solution,
                 title="Same network at id = -0.45 Imax, iq = 0.75 Imax (near MTPA at Imax)")
    fig.tight_layout()
    fig.savefig(out / "network_overlay_ref_w.png", dpi=120)
    plt.close(fig)

    rows = []
    for key in ("ref_h_hairpin", "ref_w_doublev"):
        dd = MotorDesign.load(ROOT / "benchmarks" / f"{key}.ipm.json")
        r = api.run(dd)
        s = r.summary()
        rows.append((dd.name.split(":")[0], s["pm_psi_m_Wb"] * 1e3, s["pm_Ld_small_H"] * 1e3, s["pm_Lq_app_H"] * 1e3,
                     r.rated.T_em, s["base_speed_rpm"], s["max_power_W"] / 1e3, 100 * s["rated_efficiency"],
                     r.masses.magnets_kg))
    lines = ["# Ref-W double-V network (WP35, D122)", "",
             "![network](network_overlay_ref_w.png)", "",
             "Same stator and winding (48 slots, 8 poles, 6 hairpin layers, a = 4, 400 V); only the rotor differs.", "",
             "| Design | psi_m (mWb) | Ld small (mH) | Lq on MTPA at Imax (mH) | Torque at Imax (N m) | Base speed (rpm) "
             "| Max power (kW) | Rated efficiency (%) | Magnet mass (kg) |",
             "|---|---|---|---|---|---|---|---|---|"]
    for r_ in rows:
        lines.append("| " + " | ".join([r_[0]] + [f"{x:.4g}" for x in r_[1:]]) + " |")
    lines += ["", "MEC values (saturable, 21 x 21 x 5 flux map); FEMM comparison at CP-E."]
    (out / "double_v_network_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs")
