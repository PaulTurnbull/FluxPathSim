"""Print the input and derived-quantity summary of both reference designs.

Run from the repository root:  python examples/show_reference_designs.py
"""

from pathlib import Path

from fluxpathsim import api
from fluxpathsim.model import summary

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"

for name in ("ref_v_prius2004.ipm.json", "ref_i_oilpump.ipm.json"):
    print(summary(api.load(BENCH / name)))
    print("=" * 72)
