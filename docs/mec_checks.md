# MEC-only checks on the benchmark set (D87)

Generated 2026-11-21 14:15 by `benchmarks/mec_checks.py`. No FEMM: every design runs through the MEC with the default settings; the tests below are plausibility checks, not accuracy checks.

| Motor | Run (s) | Tests passed | Torque at Imax (N m) | Base speed (rpm) | Max power (kW) | Rated eff. | Warnings |
|---|---|---|---|---|---|---|---|
| ref_v_prius2004 | 8.3 | 7 / 7 | 384.9 | 1279 | 51.5 | 75.6 % | saturation, saturation, back_emf |
| bench_v10_fscw | 21.1 | 7 / 7 | 12.38 | 1463 | 1.96 | 83.6 % | saturation, back_emf |
| ref_i_oilpump | 9.1 | 7 / 7 | 3.859 | 2507 | 1.06 | 76.2 % | back_emf |
| bench_i4_industrial | 6.8 | 7 / 7 | 25.64 | 3088 | 8.7 | 94.3 % | saturation, back_emf |
| ref_h_hairpin | 8.9 | 7 / 7 | 357.7 | 3410 | 142 | 94.6 % | saturation, back_emf |
| ref_w_doublev | 9.1 | 7 / 7 | 372 | 3594 | 157 | 95.1 % | saturation, bridge, back_emf |
| ref_s_servo | 1.3 | 7 / 7 | 9.613 | 3772 | 3.91 | 94.0 % | - |

## ref_v_prius2004: Ref-V: 2004 Toyota Prius traction motor

| Test | | Detail |
|---|---|---|
| flux map converged | ok | 2205 solves, mean 4.2 / max 9 Newton iterations, 0 fallbacks |
| MTPA torque rises with current | ok | 20.12 -> 384.9 N m |
| MTPA angle within 0-90 deg | ok | 17.7 - 57.0 deg; wanders (non-monotonic) |
| envelope torque does not rise with speed | ok | 384.9 -> 56.53 N m |
| envelope within current / voltage limits | ok | 0 points outside |
| efficiencies between 0 and 1 | ok | 75.6 %, 94.3 % |
| psi_m, Ld, Lq positive | ok | psi_m 179.8 mWb, Ld 1.315 mH, Lq 2.026 mH |

Design checks:

- warning: Stator tooth peak B 2.10 T at the rated point (MTPA at Imax, base speed) exceeds 1.9 T: over-saturated.
- warning: Stator yoke peak B 2.07 T at the rated point (MTPA at Imax, base speed) exceeds 1.9 T: over-saturated.
- info: Characteristic current psi_m / Ld = 59 A rms is below Imax (250 A rms): MTPV region; in principle unlimited speed at constant power.
- warning: No-load line-line back-EMF peak at 6000 rpm is 982 V, above the 500 V bus: uncontrolled generation if the inverter trips at speed.
- info: Stator iron B up to 2.10 T, above the M19-29G loss table (1.70 T): iron loss extrapolated.

## bench_v10_fscw: Bench-V10: 12-slot / 10-pole V IPMSM with tooth coils, 48 V (made-up)

| Test | | Detail |
|---|---|---|
| flux map converged | ok | 2205 solves, mean 3.8 / max 9 Newton iterations, 0 fallbacks |
| MTPA torque rises with current | ok | 0.607 -> 12.38 N m |
| MTPA angle within 0-90 deg | ok | 3.2 - 37.3 deg; monotonic |
| envelope torque does not rise with speed | ok | 12.38 -> 2.709 N m |
| envelope within current / voltage limits | ok | 0 points outside |
| efficiencies between 0 and 1 | ok | 83.6 %, 93.5 % |
| psi_m, Ld, Lq positive | ok | psi_m 20.2 mWb, Ld 0.3076 mH, Lq 0.5009 mH |

Design checks:

- warning: Stator tooth peak B 1.97 T at the rated point (MTPA at Imax, base speed) exceeds 1.9 T: over-saturated.
- info: Characteristic current psi_m / Ld = 32 A rms is below Imax (56.57 A rms): MTPV region; in principle unlimited speed at constant power.
- warning: No-load line-line back-EMF peak at 6000 rpm is 114 V, above the 48 V bus: uncontrolled generation if the inverter trips at speed.
- info: Stator iron B up to 1.97 T, above the M19-29G loss table (1.70 T): iron loss extrapolated.

## ref_i_oilpump: Ref-I: 48 V oil-pump IPMSM (made-up)

| Test | | Detail |
|---|---|---|
| flux map converged | ok | 2205 solves, mean 3.9 / max 12 Newton iterations, 0 fallbacks |
| MTPA torque rises with current | ok | 0.1657 -> 3.859 N m |
| MTPA angle within 0-90 deg | ok | 4.2 - 45.4 deg; monotonic |
| envelope torque does not rise with speed | ok | 3.859 -> 1.534 N m |
| envelope within current / voltage limits | ok | 0 points outside |
| efficiencies between 0 and 1 | ok | 76.2 %, 86.6 % |
| psi_m, Ld, Lq positive | ok | psi_m 16.32 mWb, Ld 0.5216 mH, Lq 0.9299 mH |

Design checks:

- info: Characteristic current psi_m / Ld = 18 A rms is below Imax (31.82 A rms): MTPV region; in principle unlimited speed at constant power.
- warning: No-load line-line back-EMF peak at 6000 rpm is 54 V, above the 48 V bus: uncontrolled generation if the inverter trips at speed.
- info: Stator iron B up to 1.79 T, above the M270-35A loss table (1.70 T): iron loss extrapolated.

## bench_i4_industrial: Bench-I4: 36-slot / 4-pole industrial bar IPMSM (made-up)

| Test | | Detail |
|---|---|---|
| flux map converged | ok | 2205 solves, mean 3.6 / max 9 Newton iterations, 0 fallbacks |
| MTPA torque rises with current | ok | 1.168 -> 25.64 N m |
| MTPA angle within 0-90 deg | ok | 3.8 - 43.8 deg; monotonic |
| envelope torque does not rise with speed | ok | 25.64 -> 18.55 N m |
| envelope within current / voltage limits | ok | 0 points outside |
| efficiencies between 0 and 1 | ok | 94.3 %, 93.8 % |
| psi_m, Ld, Lq positive | ok | psi_m 388.9 mWb, Ld 9.387 mH, Lq 28.56 mH |

Design checks:

- warning: Stator tooth peak B 1.96 T at the rated point (MTPA at Imax, base speed) exceeds 1.9 T: over-saturated.
- info: Characteristic current psi_m / Ld = 27 A rms is above Imax (14.14 A rms): limited constant-power speed range.
- warning: No-load line-line back-EMF peak at 4500 rpm is 712 V, above the 560 V bus: uncontrolled generation if the inverter trips at speed.
- info: Stator iron B up to 1.96 T, above the M19-29G loss table (1.70 T): iron loss extrapolated.

## ref_h_hairpin: Ref-H: 48-slot / 8-pole hairpin traction motor (made-up)

| Test | | Detail |
|---|---|---|
| flux map converged | ok | 2205 solves, mean 4.0 / max 8 Newton iterations, 0 fallbacks |
| MTPA torque rises with current | ok | 16.04 -> 357.7 N m |
| MTPA angle within 0-90 deg | ok | 6.3 - 47.7 deg; monotonic |
| envelope torque does not rise with speed | ok | 357.7 -> 90.4 N m |
| envelope within current / voltage limits | ok | 0 points outside |
| efficiencies between 0 and 1 | ok | 94.6 %, 96.8 % |
| psi_m, Ld, Lq positive | ok | psi_m 106.5 mWb, Ld 0.1978 mH, Lq 0.4403 mH |

Design checks:

- warning: Stator tooth peak B 2.24 T at the rated point (MTPA at Imax, base speed) exceeds 1.9 T: over-saturated.
- info: Characteristic current psi_m / Ld = 289 A rms is below Imax (353.6 A rms): MTPV region; in principle unlimited speed at constant power.
- warning: No-load line-line back-EMF peak at 14000 rpm is 1153 V, above the 400 V bus: uncontrolled generation if the inverter trips at speed.
- info: Stator iron B up to 2.24 T, above the M19-29G loss table (1.70 T): iron loss extrapolated.
- info: Bar winding: in-slot AC resistance factor 1.37 at 933 Hz (maximum speed), so the phase resistance is 1.20 x Rs there (end turns at DC). Copper loss and voltage drop use it at every speed. Thinner bars (more hairpin layers) lower it.

## ref_w_doublev: Ref-W: 48-slot / 8-pole hairpin double-V traction motor (made-up)

| Test | | Detail |
|---|---|---|
| flux map converged | ok | 2205 solves, mean 4.1 / max 6 Newton iterations, 0 fallbacks |
| MTPA torque rises with current | ok | 17.11 -> 372 N m |
| MTPA angle within 0-90 deg | ok | 4.8 - 41.5 deg; monotonic |
| envelope torque does not rise with speed | ok | 372 -> 84.78 N m |
| envelope within current / voltage limits | ok | 0 points outside |
| efficiencies between 0 and 1 | ok | 95.1 %, 96.9 % |
| psi_m, Ld, Lq positive | ok | psi_m 113.8 mWb, Ld 0.1553 mH, Lq 0.3534 mH |

Design checks:

- warning: Stator tooth peak B 2.13 T at the rated point (MTPA at Imax, base speed) exceeds 1.9 T: over-saturated.
- warning: Bridge r.post0 at 1.76 T at no load, below 1.8 T: not saturating, magnet leakage may be underestimated.
- info: Characteristic current psi_m / Ld = 445 A rms is above Imax (353.6 A rms): limited constant-power speed range.
- warning: No-load line-line back-EMF peak at 14000 rpm is 1625 V, above the 400 V bus: uncontrolled generation if the inverter trips at speed.
- info: Stator iron B up to 2.13 T, above the M19-29G loss table (1.70 T): iron loss extrapolated.
- info: Bar winding: in-slot AC resistance factor 1.37 at 933 Hz (maximum speed), so the phase resistance is 1.20 x Rs there (end turns at DC). Copper loss and voltage drop use it at every speed. Thinner bars (more hairpin layers) lower it.

## ref_s_servo: Ref-S: small SPM servo motor (made-up)

| Test | | Detail |
|---|---|---|
| flux map converged | ok | 210 solves, mean 3.1 / max 4 Newton iterations, 0 fallbacks |
| MTPA torque rises with current | ok | 0.4867 -> 9.613 N m |
| MTPA angle within 0-90 deg | ok | 0.3 - 7.3 deg; monotonic |
| envelope torque does not rise with speed | ok | 9.613 -> 9.505 N m |
| envelope within current / voltage limits | ok | 0 points outside |
| efficiencies between 0 and 1 | ok | 94.0 %, 93.2 % |
| psi_m, Ld, Lq positive | ok | psi_m 76.34 mWb, Ld 2.404 mH, Lq 2.992 mH |

Design checks:

- info: Characteristic current psi_m / Ld = 20 A rms is above Imax (12.02 A rms): limited constant-power speed range.
- info: Surface magnets: the reluctance torque at Imax is 0.9 % of the MTPA torque (Ld and Lq nearly equal by design), so the MTPA angle (7.3 deg) stays near id = 0; the flux maps reach id = +0.1 Imax to cover it.
- info: Surface magnets face the air gap directly, so the slot and winding harmonics induce eddy currents in them: the magnet eddy-current loss, not modelled, can be a large share of the losses at high speed (more so for tooth-coil windings and solid, unsegmented magnets), and it heats the magnets. Efficiency at high speed reads high.

