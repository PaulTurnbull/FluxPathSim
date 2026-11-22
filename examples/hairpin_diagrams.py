"""WP33 review artifacts: the two-ended hairpin winding diagrams (D106) of the hairpin benchmarks.

    python examples/hairpin_diagrams.py      # writes docs/hairpin_winding_ref_h.png (and private designs' diagrams)
"""
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib.figure import Figure  # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fluxpathsim import api  # noqa: E402
from fluxpathsim.model import derived  # noqa: E402
from fluxpathsim_gui.winding_plots import draw_winding  # noqa: E402


def main() -> None:
    jobs = [("benchmarks/ref_h_hairpin.ipm.json", "docs/hairpin_winding_ref_h.png")]
    try:                                                     # Paul's private example designs (D132), when present
        from benchmarks.private import HAIRPIN_DIAGRAMS
        jobs += list(HAIRPIN_DIAGRAMS)
    except ImportError:
        pass
    for src, out in jobs:
        d = api.load(ROOT / src)
        lay = derived(d).winding.layout
        fig = Figure(figsize=(15, 4.6))
        draw_winding(fig, lay, 1, d.winding.a)
        fig.savefig(ROOT / out, dpi=130)
        print("wrote", out)


if __name__ == "__main__":
    main()
