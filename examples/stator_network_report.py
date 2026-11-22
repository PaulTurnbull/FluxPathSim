"""WP10 review artifact: stator network inductance components for the reference motors (smooth rotor).

    python examples/stator_network_report.py  [output.md]
"""

import math
import sys
from pathlib import Path

from fluxpathsim.mec.builder import build_stator_part, flux_linkage, smooth_rotor_part
from fluxpathsim.model import MotorDesign, derived

ROOT = Path(__file__).resolve().parents[1]
MU0 = 4e-7 * math.pi


def L(d, **kw):
    sp = build_stator_part(d, **kw)
    return flux_linkage(sp, smooth_rotor_part(sp, R_tan=1e-6), 0.0, 1.0, 0.0).lambda_d, sp


def main(out: Path):
    rows = ["| Quantity | Ref-I (9s/6p FSCW) | Ref-V (Prius 48s/8p) |", "|---|---|---|"]
    vals = {}
    for key, f in (("I", "ref_i_oilpump"), ("V", "ref_v_prius2004")):
        d = MotorDesign.load(ROOT / "benchmarks" / f"{f}.ipm.json")
        der = derived(d)
        lay = der.winding.layout
        p = d.winding.poles // 2
        L_gap, sp = L(d, mu_r_iron=1e7, slot_leakage=False, end_leakage=False)
        L_slot = L(d, mu_r_iron=1e7, slot_leakage=True, end_leakage=False)[0] - L_gap
        L_real, sp_real = L(d)
        kw1 = lay.winding_factor(p)
        Lm1 = 6 / math.pi * MU0 * sp.r_gap_m * sp.info["L_m"] * (kw1 * d.winding.Nph / p) ** 2 / sp.info["g_eff_m"]
        vals[key] = [f"{sp.Ns} slots, {'anti-periodic' if sp.antiperiodic else 'periodic'}",
                     f"{sp.info['carter']:.4f}",
                     f"{Lm1 * 1e3:.3f}", f"{L_gap * 1e3:.3f} ({L_gap / Lm1 - 1:+.1%} harmonic leakage)",
                     f"{L_slot * 1e3:.3f}", f"{der.winding.L_end_H * 1e3:.3f}",
                     f"{sp_real.info['mu_r_iron']:.0f}", f"{L_real * 1e3:.3f}",
                     ", ".join(f"{k} {v:.3f}" for k, v in sp.leakage.items())]
    labels = ["Modelled sector", "Carter coefficient", "Fundamental magnetizing inductance L_m1 (mH)",
              "Air-gap inductance, smooth rotor, ideal iron (mH)", "Slot leakage (mH)", "End-winding leakage (mH)",
              "Linear iron mu_r used (steel at 1.0 T)", "Total L_d = L_q, smooth rotor, linear iron (mH)",
              "Slot permeance coefficients"]
    rows += [f"| {lab} | {vals['I'][i]} | {vals['V'][i]} |" for i, lab in enumerate(labels)]
    text = "# WP10 stator network: inductance components (smooth iron rotor)\n\n" + "\n".join(rows) + \
           "\n\nThe smooth-rotor value is an upper bound on Lq; the real rotors (WP11, WP12) add the magnet " \
           "and barriers on the d-axis and the q-axis rotor iron.\n"
    print(text)
    out.write_text(text, encoding="utf-8")


if __name__ == "__main__":
    main(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "docs" / "stator_network_report.md")
