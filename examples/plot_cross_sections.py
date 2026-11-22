"""CP2 review artifact (WP06): cross-sections of both reference motors, to scale.

For each motor: full motor (material colours), one pole coloured by MEC region,
and the modelled sector (D4) with a demonstration flux-density colouring
(made-up B values, only to show the WP14 hook).

    python examples/plot_cross_sections.py  [output folder]
"""

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt

from fluxpathsim.geometry.draw import draw_cross_section
from fluxpathsim.model import MotorDesign

ROOT = Path(__file__).resolve().parents[1]
DESIGNS = {"ref_i": "ref_i_oilpump.ipm.json", "ref_v": "ref_v_prius2004.ipm.json"}
DEMO_B = {"stator.tooth_body": 1.55, "stator.tooth_tip": 1.2, "stator.yoke": 1.3, "rotor.pole_cap": 0.9,
          "rotor.bridge": 2.05, "rotor.q_rib": 0.5, "rotor.rotor_yoke": 0.7, "rotor.center_post": 1.95,
          "stator.tooth_body[1]": 1.8}


def main(out: Path) -> list[Path]:
    out.mkdir(parents=True, exist_ok=True)
    written = []
    for stem, fname in DESIGNS.items():
        d = MotorDesign.load(ROOT / "benchmarks" / fname)
        fig, axs = plt.subplots(1, 3, figsize=(21, 7))
        draw_cross_section(d, "full", axs[0], title="Full motor (material)")
        draw_cross_section(d, "pole", axs[1], color_by="regions", title="One pole: MEC regions")
        draw_cross_section(d, "sector", axs[2], B=DEMO_B, title="Modelled sector: B colouring hook (demo values)")
        fig.suptitle(d.name, fontsize=12)
        fig.tight_layout()
        path = out / f"cross_section_{stem}.png"
        fig.savefig(path, dpi=130)
        plt.close(fig)
        written.append(path)
        print("wrote", path)
    return written


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs")
