"""Run both reference motors end to end and write their reports (WP20).

    python examples/run_ref_motors.py            # writes examples/out/<motor>.pdf / .json / _*.csv

The first run computes the flux maps (about 6-8 s per motor); the efficiency maps add about 20 s each.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from fluxpathsim import api, report          # noqa: E402

OUT = ROOT / "examples" / "out"


def main(efficiency_map: bool = True) -> list[Path]:
    OUT.mkdir(parents=True, exist_ok=True)
    written = []
    for stem, f in (("ref_v_prius2004", "ref_v_prius2004.ipm.json"), ("ref_i_oilpump", "ref_i_oilpump.ipm.json")):
        design = api.load(ROOT / "benchmarks" / f)
        res = api.run(design, api.RunOptions(efficiency_map=efficiency_map))
        s = res.summary()
        print(f"{design.name}: rated {s['rated_T_shaft_Nm']:.4g} N m at {s['rated_rpm']:.0f} rpm, max power "
              f"{s['max_power_W'] / 1e3:.4g} kW, run {res.timings['total_s']:.1f} s")
        for fl in res.flags:
            print(f"  {fl.level}: {fl.message}")
        written.append(report.to_pdf(res, OUT / f"{stem}.pdf"))
        written.append(report.to_json(res, OUT / f"{stem}.json"))
        written += report.to_csv(res, OUT / stem)
    return written


if __name__ == "__main__":
    for p in main():
        print("wrote", p)
