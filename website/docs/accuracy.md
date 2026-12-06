# Accuracy and validation

**FluxPathSim agrees with 2-D nonlinear finite-element analysis within 8 % on MTPA torque and within 10 % on
maximum power, with no correction factors.** The comparison uses the same geometry, materials, currents and rotor
positions on both sides, so it tests the model itself.

## Accuracy statement

| Quantity | Within | Tendency |
|---|---|---|
| Magnet flux linkage ψm | 5 % | slightly low |
| Apparent Ld / Lq on the MTPA line | 16 % / 13 % | read high |
| Torque on the MTPA line | 8 % | reads low |
| Envelope torque above base speed | 12 % | reads low |
| Maximum power | 10 % | reads low |
| Base speed | 6 % | |
| Efficiency at the rated point | 1.5 points | |

The statement was set on two motors (checkpoint CP11, November 2026) and has held on the three motors validated
since. Five motors is a small set, so treat the bands as indicative, especially for designs unlike these.

## Results by motor

MEC error relative to FEMM. "Checks" counts the comparisons of the specification's validation plan that fall
inside its tolerances (±10 % on ψm and torque, ±15 % on inductances, maximum power and base speed, ±20 % on envelope torque, ±3 points
on efficiency).

| Motor | Rotor and winding | Stages | Checks | ψm | MTPA torque, 25-100 % Imax |
|---|---|---|---|---|---|
| 2004 Toyota Prius (published dimensions) | V, distributed round wire, 48 slots / 8 poles | no load, MTPA, envelope | 17 / 17 | −1.4 % | −7.7 to +2.4 % |
| Ref-I oil pump (made-up) | bar, tooth-coil round wire, 9 slots / 6 poles | no load, MTPA, envelope | 16 / 17 | −4.7 % | −5.7 to −2.3 % |
| Ref-W (made-up) | double V, hairpin, 48 slots / 8 poles | no load, MTPA, envelope | 17 / 17 | −3.7 % | −4.0 to −0.7 % |
| Barwound 200 (author's design) | V, hairpin | MTPA | 13 / 13 | −0.6 % | −4.1 to +0.4 % |
| Ref-S servo (made-up) | surface magnets, tooth-coil, 12 slots / 10 poles | MTPA | inside the bands | +1.6 % | +1.6 to +2.3 % |

The one miss is Ref-I's apparent Ld at full current (+15.7 % against a ±15 % tolerance). Tooth-coil windings read
Ld increasingly high with current; see [limitations](limitations.md).

Envelope, maximum-power, base-speed and efficiency figures for the Prius and Ref-I are estimates: FEMM was run at
the MEC's own maximum-torque points at eight speeds above base speed, and the MEC map was corrected point by point.

| Envelope quantity | Prius | Ref-I |
|---|---|---|
| Envelope torque, worst of 8 speeds | −5.0 % | −11.3 % |
| Maximum power | −5.0 % | −9.2 % |
| Base speed | −2.3 % | −5.1 % |
| Efficiency at the rated point | −1.5 points | −0.7 points |

## How the comparison is done

- **Reference:** 2-D nonlinear magnetostatic FEA in [FEMM 4.2](https://www.femm.info), with the model drawn by
  FluxPathSim's own FEMM generator from the same design object, so both sides see identical geometry and materials.
- **Same points:** FEMM is solved at the MEC's rotor positions and currents and averaged the same way; the MEC's
  end-winding leakage is added to FEMM's flux linkages so both compare the same quantity.
- **No tuning:** no correction factor is fitted to FEA. The one adjustable model constant, the end-winding
  leakage coefficient, is left at its default.
- **The FEMM export is in the program:** File > Export FEMM model writes any design at any operating point, so you
  can repeat the check on your own motor.

## Against measurements

For the Prius, with ORNL's test currents read as rms values, locked-rotor torque is within −6 to +14 % of the
ORNL measurements between 75 A and 250 A, and the no-load back-EMF is within +3.3 to +8.5 %. ORNL's figures come
from a simple test set-up and the magnet grade is estimated, so these comparisons are indicative.

## Verification of the code

About 1,300 automated tests run on every change (on GitHub, and on Windows before each release). They include checks against closed-form
results (a smooth-rotor inductance within 0.05 %, an analytic machine's MTPA and base speed within 1e-6), the
nonlinear solver against bisection, conservation and reciprocity checks, and a golden-value guard that fails if the
validated model's numbers change.

The full tables and method are in the [theory manual, section 9](theory/index.md#9-verification-validation-and-known-limits).
