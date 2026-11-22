"""WP29b review artifacts: DXF exports of the Prius (full machine and one segment) and Ref-I, read back and drawn.

    python examples/export_dxf_samples.py      ->  docs/dxf/*.dxf, *.dxf.txt, dxf_readback.png
"""
from pathlib import Path

import matplotlib
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from fluxpathsim import api  # noqa: E402
from fluxpathsim.geometry import dxf as D  # noqa: E402

OUT = Path(__file__).resolve().parent.parent / "docs" / "dxf"
COLORS = {"STATOR_LAMINATION": "#52514e", "ROTOR_LAMINATION": "#2a78d6", "MAGNETS": "#e34948",
          "WINDING": "#eda100", "AXES": "#9a9893"}
CASES = [("benchmarks/ref_v_prius2004.ipm.json", "ref_v_prius2004", "full", D.DEFAULT_PARTS),
         ("benchmarks/ref_v_prius2004.ipm.json", "ref_v_prius2004_segment", "segment", D.PARTS),
         ("benchmarks/ref_i_oilpump.ipm.json", "ref_i_oilpump", "full", D.PARTS)]


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    fig, axs = plt.subplots(1, 3, figsize=(18, 6.5))
    for ax, (f, stem, view, parts) in zip(axs, CASES):
        d = api.load(f)
        r = D.export_dxf(d, OUT / f"{stem}.dxf", parts=parts, view=view)
        doc = D.read_dxf(r.dxf_path)
        for e in doc["entities"]:
            P = e.points()
            if isinstance(e, D.Circle):
                P = np.vstack([P, P[:1]])
            ax.plot(P[:, 0], P[:, 1], color=COLORS[e.layer], lw=1.1 if isinstance(e, D.Arc) else 0.6)
        ax.set_aspect("equal")
        ax.set_title(f"{stem}.dxf read back: {r.n_entities} entities", fontsize=9)
        print(r.dxf_path.name, r.counts)
    fig.tight_layout()
    fig.savefig(OUT / "dxf_readback.png", dpi=110)


if __name__ == "__main__":
    main()
