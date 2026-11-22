# MEC accuracy against FEMM: benchmark set (spec §7.2)

Generated 2026-11-16 14:28 from `femm_runs (FEMM batch 2026-11-16; MEC with D89)`. MEC solved at FEMM's own rotor angles and currents; FEMM flux linkages include the MEC's end-winding term. Acceptance: psi_m ±10 %, Ld / Lq ±15 %, torque on MTPA ±10 %, envelope torque ±20 %, base speed and max power ±15 %, efficiency ±3 points.

## Benchmark set

| Motor | Name | Rotor | Winding | Slots / poles | Inputs | FEMM stages | Checks |
|---|---|---|---|---|---|---|---|
| ref_v_prius2004 | Ref-V: 2004 Toyota Prius traction motor | V | ISDW | 48 / 8 | published | noload, mtpa, envelope | 17 / 17 |
| ref_i_oilpump | Ref-I: 48 V oil-pump IPMSM (made-up) | I | FSCW | 9 / 6 | made-up | noload, mtpa, envelope | 16 / 17 |

2 motors; coverage (>= 6, both rotors, both windings): NOT met.

## Across the set: bias and spread

Mean signed MEC error, spread (standard deviation over motors) and worst case per check. A large mean with a small spread is a systematic bias (calibration candidate); a large spread is a model error that depends on the design.

| Check | Where | Motors | Mean | Spread | Worst | Pass |
|---|---|---|---|---|---|---|
| psi_m | id = iq = 0 | 2 | -3.0 % | 1.7 % | -4.7 % (ref_i_oilpump) | 2 / 2 |
| Ld | MTPA, 25 % Imax | 2 | +5.1 % | 0.6 % | +5.6 % (ref_v_prius2004) | 2 / 2 |
| Lq | MTPA, 25 % Imax | 2 | +1.4 % | 2.5 % | +3.9 % (ref_v_prius2004) | 2 / 2 |
| T | MTPA, 25 % Imax | 2 | -3.8 % | 1.9 % | -5.7 % (ref_i_oilpump) | 2 / 2 |
| Ld | MTPA, 50 % Imax | 2 | +7.6 % | 2.6 % | +10.2 % (ref_i_oilpump) | 2 / 2 |
| Lq | MTPA, 50 % Imax | 2 | +7.4 % | 0.0 % | +7.4 % (ref_v_prius2004) | 2 / 2 |
| T | MTPA, 50 % Imax | 2 | -0.8 % | 3.2 % | -4.1 % (ref_i_oilpump) | 2 / 2 |
| Ld | MTPA, 75 % Imax | 2 | +8.1 % | 5.0 % | +13.1 % (ref_i_oilpump) | 2 / 2 |
| Lq | MTPA, 75 % Imax | 2 | +7.9 % | 3.2 % | +11.1 % (ref_i_oilpump) | 2 / 2 |
| T | MTPA, 75 % Imax | 2 | -1.5 % | 0.8 % | -2.3 % (ref_i_oilpump) | 2 / 2 |
| Ld | MTPA, 100 % Imax | 2 | +8.4 % | 7.4 % | +15.7 % (ref_i_oilpump) | 1 / 2 |
| Lq | MTPA, 100 % Imax | 2 | +6.4 % | 6.0 % | +12.4 % (ref_i_oilpump) | 2 / 2 |
| T | MTPA, 100 % Imax | 2 | -5.3 % | 2.5 % | -7.7 % (ref_v_prius2004) | 2 / 2 |
| envelope | worst speed | 2 | -8.1 % | 3.2 % | -11.3 % (ref_i_oilpump) | 2 / 2 |
| max_power | envelope | 2 | -7.1 % | 2.1 % | -9.2 % (ref_i_oilpump) | 2 / 2 |
| base_speed | envelope | 2 | -3.7 % | 1.4 % | -5.1 % (ref_i_oilpump) | 2 / 2 |
| efficiency | rated point | 2 | -1.1 pt | 0.4 pt | -1.5 pt (ref_v_prius2004) | 2 / 2 |

### Calibration-policy check (one global factor, fitted on one half, tested on the other)

| Quantity | Fitted on | Factor (FEMM / MEC) | Tested on | RMS error before | after |
|---|---|---|---|---|---|
| psi_m (id = iq = 0) | ref_v_prius2004 | 1.0139 | ref_i_oilpump | 4.7 % | 3.4 % |
| psi_m (id = iq = 0) | ref_i_oilpump | 1.0496 | ref_v_prius2004 | 1.4 % | 3.5 % |
| T (MTPA, 100 % Imax) | ref_v_prius2004 | 1.0838 | ref_i_oilpump | 2.8 % | 5.4 % |
| T (MTPA, 100 % Imax) | ref_i_oilpump | 1.0286 | ref_v_prius2004 | 7.7 % | 5.1 % |

A factor is worth considering only if it helps both ways round and the two fitted factors agree (spec §7.2 calibration policy; decision at CP11).



## ref_v_prius2004: Ref-V: 2004 Toyota Prius traction motor

- noload: noload.csv predates input hashes (WP25); assumed to match the current design.
- mtpa: mtpa.csv predates input hashes (WP25); assumed to match the current design.

No load: psi_1 FEMM 182.2 mWb, MEC 179.5 mWb (-1.5 %); conventions OK (correlation 0.9999).

| Check | Where | FEMM | MEC | Unit | MEC error | Acceptance | | Note |
|---|---|---|---|---|---|---|---|---|
| psi_m | id = iq = 0 | 182.3 | 179.8 | mWb | -1.4 % | ±10 % | pass |  |
| Ld apparent | MTPA, 25 % Imax | 1.81 | 1.912 | mH | +5.6 % | ±15 % | pass |  |
| Lq apparent | MTPA, 25 % Imax | 4.717 | 4.901 | mH | +3.9 % | ±15 % | pass |  |
| Torque | MTPA, 25 % Imax | 133.9 | 131.4 | N m | -1.9 % | ±10 % | pass |  |
| Ld apparent | MTPA, 50 % Imax | 1.66 | 1.742 | mH | +5.0 % | ±15 % | pass |  |
| Lq apparent | MTPA, 50 % Imax | 3.595 | 3.862 | mH | +7.4 % | ±15 % | pass |  |
| Torque | MTPA, 50 % Imax | 253.2 | 259.2 | N m | +2.4 % | ±10 % | pass |  |
| Ld apparent | MTPA, 75 % Imax | 1.515 | 1.562 | mH | +3.1 % | ±15 % | pass |  |
| Lq apparent | MTPA, 75 % Imax | 2.755 | 2.883 | mH | +4.7 % | ±15 % | pass |  |
| Torque | MTPA, 75 % Imax | 343.5 | 341.2 | N m | -0.7 % | ±10 % | pass |  |
| Ld apparent | MTPA, 100 % Imax | 1.304 | 1.318 | mH | +1.0 % | ±15 % | pass |  |
| Lq apparent | MTPA, 100 % Imax | 2.026 | 2.034 | mH | +0.4 % | ±15 % | pass |  |
| Torque | MTPA, 100 % Imax | 417.1 | 384.8 | N m | -7.7 % | ±10 % | pass |  |
| Envelope torque | worst of 8 speeds above base (1862 rpm; point-corrected estimate) | 255.8 | 243.1 | N m | -5.0 % | ±20 % | pass |  |
| Max power | over the 8 speeds (point-corrected estimate) | 49.87 | 47.39 | kW | -5.0 % | ±15 % | pass |  |
| Base speed | MTPA at Imax (point-corrected estimate) | 1308 | 1279 | rpm | -2.3 % | ±15 % | pass |  |
| Efficiency | rated point (Imax on MTPA, 1279 rpm; point-corrected estimate) | 77.11 | 75.58 | % | -1.5 pt | ±3 pt | pass |  |

Torque error budget on the MTPA points (N m; the five terms add up to MEC - FEMM; largest in bold):

| Imax fraction | FEMM T | MEC - FEMM | magnet flux psi_m | cross-coupling | d-axis armature | q path | d on q |
|---|---|---|---|---|---|---|---|
| 0.25 | 133.9 | -2.5 (-1.9 %) | -0.93 | -3.49 | -2.38 | -1 | **+5.31** |
| 0.5 | 253.2 | +6.01 (+2.4 %) | -1.38 | -7.97 | -6.86 | +4.32 | **+17.9** |
| 0.75 | 343.5 | -2.31 (-0.7 %) | -1.94 | **-14.9** | -8.45 | +11.2 | +11.8 |
| 1 | 417.1 | -32.3 (-7.7 %) | -2.99 | **-27.4** | -4.73 | +8.47 | -5.57 |

Flux-linkage differences behind the terms (MEC - FEMM, mWb): 0.25 Imax: magnet flux psi_m -2.51, cross-coupling -9.40, d-axis armature -6.41, q path -2.65, d on q +14.01; 0.5 Imax: magnet flux psi_m -2.51, cross-coupling -14.51, d-axis armature -12.48, q path +4.76, d on q +19.73; 0.75 Imax: magnet flux psi_m -2.51, cross-coupling -19.25, d-axis armature -10.94, q path +8.04, d on q +8.47; 1 Imax: magnet flux psi_m -2.51, cross-coupling -22.98, d-axis armature -3.97, q path +4.83, d on q -3.18

Envelope spot checks (FEMM at the MEC's maximum-torque points; same current on both sides; the estimate corrects the MEC map by each point's FEMM / MEC difference and repeats the search):

| Speed (rpm) | id / iq (A pk) | Torque FEMM / MEC (N m) | Error | Voltage FEMM / MEC (V pk) | Error | Envelope T estimate / MEC (N m) | Error | lambda_d err (mWb) | lambda_q err |
|---|---|---|---|---|---|---|---|---|---|
| 1862 | -164.7 / 63.46 | 203.6 / 224.1 | +10.1 % | 228.7 / 256.5 | +12.2 % | 255.8 / 243.1 | -5.0 % | -22.18 | +11.6 % |
| 2453 | -135.3 / 40.46 | 131.1 / 146.7 | +11.8 % | 217.9 / 247.7 | +13.7 % | 175.4 / 166.9 | -4.9 % | -17.22 | +13.1 % |
| 3044 | -118.3 / 30.62 | 96.77 / 107.5 | +11.1 % | 212.9 / 241.5 | +13.4 % | 131.7 / 125.6 | -4.6 % | -14.24 | +12.5 % |
| 3635 | -107.8 / 24.98 | 77.39 / 84.64 | +9.4 % | 211.4 / 236.6 | +11.9 % | 104.9 / 100.7 | -4.0 % | -11.57 | +10.8 % |
| 4226 | -101 / 21.24 | 64.9 / 69.99 | +7.8 % | 211.7 / 233.6 | +10.3 % | 87.29 / 84.18 | -3.6 % | -9.71 | +9.3 % |
| 4818 | -96.14 / 18.55 | 56.06 / 59.87 | +6.8 % | 212.9 / 232.3 | +9.1 % | 74.79 / 72.33 | -3.3 % | -8.45 | +8.2 % |
| 5409 | -92.56 / 16.51 | 49.38 / 52.37 | +6.0 % | 214.3 / 231.6 | +8.1 % | 65.47 / 63.45 | -3.1 % | -7.57 | +7.4 % |
| 6000 | -89.81 / 14.89 | 44.11 / 46.54 | +5.5 % | 215.5 / 231.2 | +7.2 % | 58.24 / 56.53 | -2.9 % | -6.92 | +6.9 % |

Voltage limit 274.2 V peak: a FEMM voltage above the MEC's means the real machine runs out of voltage earlier at that speed.

## ref_i_oilpump: Ref-I: 48 V oil-pump IPMSM (made-up)

No load: psi_1 FEMM 17.13 mWb, MEC 16.33 mWb (-4.7 %); conventions OK (correlation 0.9999).

| Check | Where | FEMM | MEC | Unit | MEC error | Acceptance | | Note |
|---|---|---|---|---|---|---|---|---|
| psi_m | id = iq = 0 | 17.13 | 16.32 | mWb | -4.7 % | ±10 % | pass |  |
| Ld apparent | MTPA, 25 % Imax | 0.6108 | 0.6383 | mH | +4.5 % | ±15 % | pass |  |
| Lq apparent | MTPA, 25 % Imax | 1.185 | 1.172 | mH | -1.1 % | ±15 % | pass |  |
| Torque | MTPA, 25 % Imax | 0.9263 | 0.8735 | N m | -5.7 % | ±10 % | pass |  |
| Ld apparent | MTPA, 50 % Imax | 0.5425 | 0.598 | mH | +10.2 % | ±15 % | pass |  |
| Lq apparent | MTPA, 50 % Imax | 1.064 | 1.142 | mH | +7.4 % | ±15 % | pass |  |
| Torque | MTPA, 50 % Imax | 1.991 | 1.91 | N m | -4.1 % | ±10 % | pass |  |
| Ld apparent | MTPA, 75 % Imax | 0.4936 | 0.5582 | mH | +13.1 % | ±15 % | pass |  |
| Lq apparent | MTPA, 75 % Imax | 0.9476 | 1.053 | mH | +11.1 % | ±15 % | pass |  |
| Torque | MTPA, 75 % Imax | 3.018 | 2.948 | N m | -2.3 % | ±10 % | pass |  |
| Ld apparent | MTPA, 100 % Imax | 0.4546 | 0.5261 | mH | +15.7 % | ±15 % | MISS |  |
| Lq apparent | MTPA, 100 % Imax | 0.8384 | 0.942 | mH | +12.4 % | ±15 % | pass |  |
| Torque | MTPA, 100 % Imax | 3.967 | 3.857 | N m | -2.8 % | ±10 % | pass |  |
| Envelope torque | worst of 8 speeds above base (3786 rpm; point-corrected estimate) | 2.926 | 2.595 | N m | -11.3 % | ±20 % | pass |  |
| Max power | over the 8 speeds (point-corrected estimate) | 1.178 | 1.069 | kW | -9.2 % | ±15 % | pass |  |
| Base speed | MTPA at Imax (point-corrected estimate) | 2642 | 2507 | rpm | -5.1 % | ±15 % | pass |  |
| Efficiency | rated point (Imax on MTPA, 2507 rpm; point-corrected estimate) | 76.89 | 76.16 | % | -0.7 pt | ±3 pt | pass |  |

Torque error budget on the MTPA points (N m; the five terms add up to MEC - FEMM; largest in bold):

| Imax fraction | FEMM T | MEC - FEMM | magnet flux psi_m | cross-coupling | d-axis armature | q path | d on q |
|---|---|---|---|---|---|---|---|
| 0.25 | 0.9263 | -0.0528 (-5.7 %) | **-0.0386** | -0.007 | -0.00492 | -0.00448 | +0.00225 |
| 0.5 | 1.991 | -0.0806 (-4.1 %) | **-0.0687** | -0.0361 | -0.0578 | +0.0408 | +0.0411 |
| 0.75 | 3.018 | -0.0705 (-2.3 %) | -0.0908 | -0.0824 | **-0.165** | +0.12 | +0.148 |
| 1 | 3.967 | -0.11 (-2.8 %) | -0.112 | -0.144 | **-0.325** | +0.186 | +0.285 |

Flux-linkage differences behind the terms (MEC - FEMM, mWb): 0.25 Imax: magnet flux psi_m -0.81, cross-coupling -0.15, d-axis armature -0.10, q path -0.27, d on q +0.13; 0.5 Imax: magnet flux psi_m -0.81, cross-coupling -0.43, d-axis armature -0.68, q path +0.74, d on q +0.74; 0.75 Imax: magnet flux psi_m -0.81, cross-coupling -0.73, d-axis armature -1.47, q path +1.18, d on q +1.44; 1 Imax: magnet flux psi_m -0.81, cross-coupling -1.04, d-axis armature -2.35, q path +1.26, d on q +1.93

Envelope spot checks (FEMM at the MEC's maximum-torque points; same current on both sides; the estimate corrects the MEC map by each point's FEMM / MEC difference and repeats the search):

| Speed (rpm) | id / iq (A pk) | Torque FEMM / MEC (N m) | Error | Voltage FEMM / MEC (V pk) | Error | Envelope T estimate / MEC (N m) | Error | lambda_d err (mWb) | lambda_q err |
|---|---|---|---|---|---|---|---|---|---|
| 2900 | -39.89 / 20.82 | 2.915 / 3.21 | +10.1 % | 20.6 / 24.56 | +19.2 % | 3.763 / 3.52 | -6.5 % | -4.14 | +20.8 % |
| 3343 | -37.02 / 17.36 | 2.427 / 2.618 | +7.9 % | 20.44 / 23.91 | +17.0 % | 3.365 / 3.009 | -10.6 % | -3.59 | +17.7 % |
| 3786 | -34.64 / 15.25 | 2.121 / 2.248 | +6.0 % | 20.67 / 23.77 | +15.0 % | 2.926 / 2.595 | -11.3 % | -3.21 | +15.4 % |
| 4229 | -32.83 / 13.64 | 1.887 / 1.977 | +4.7 % | 20.92 / 23.74 | +13.4 % | 2.561 / 2.28 | -11.0 % | -2.95 | +13.8 % |
| 4672 | -31.42 / 12.34 | 1.699 / 1.762 | +3.7 % | 21.15 / 23.69 | +12.0 % | 2.278 / 2.033 | -10.7 % | -2.75 | +12.4 % |
| 5114 | -30.26 / 11.27 | 1.544 / 1.587 | +2.7 % | 21.34 / 23.62 | +10.7 % | 2.051 / 1.834 | -10.5 % | -2.60 | +11.2 % |
| 5557 | -29.32 / 10.37 | 1.414 / 1.443 | +2.0 % | 21.52 / 23.56 | +9.5 % | 1.865 / 1.671 | -10.4 % | -2.48 | +10.3 % |
| 6000 | -28.52 / 9.605 | 1.304 / 1.323 | +1.5 % | 21.7 / 23.52 | +8.4 % | 1.709 / 1.534 | -10.3 % | -2.38 | +9.5 % |

Voltage limit 26.33 V peak: a FEMM voltage above the MEC's means the real machine runs out of voltage earlier at that speed.

Branch groups (MEC flux summed over each group's branches against FEMM's flux through the same cross-sections; rotor cuts are approximate, the network drawing is schematic there):

zero, position 2 (`mtpa_zero_pos2.ans`):

| Group | Branches | MEC (mWb) | FEMM (mWb) | MEC excess | max B MEC / FEMM (T) |
|---|---|---|---|---|---|
| stator teeth (body) | 3 | 0.776 | 0.794 | -2.3 % | 1.13 / 1.16 |
| stator tooth tips | 3 | 0.776 | 0.785 | -1.1 % | 0.91 / 0.92 |
| stator yoke | 3 | 0.388 | 0.238 | +62.8 % | 0.92 / 0.56 |
| magnets | 12 | 1.16 | 1.21 | -4.1 % | 1.04 / 1.09 |
| bridges | 4 | 0.241 | 0.0817 | +194.9 % | 2.26 / 0.78 |
| q-axis rib | 4 | 0.00153 | 0.00137 | +11.7 % | 0.00 / 0.00 |
| pole cap | 52 | 1.89 | 1.92 | -1.5 % | 1.20 / 1.28 |
| rotor yoke | 14 | 2.32 | 0.737 | +214.9 % | 0.69 / 0.28 |

q_1, position 2 (`mtpa_q_1_pos2.ans`):

| Group | Branches | MEC (mWb) | FEMM (mWb) | MEC excess | max B MEC / FEMM (T) |
|---|---|---|---|---|---|
| stator teeth (body) | 3 | 1.31 | 1.3 | +0.8 % | 1.92 / 1.89 |
| stator tooth tips | 3 | 1.25 | 1.25 | +0.0 % | 1.47 / 1.46 |
| stator yoke | 3 | 0.66 | 0.402 | +64.0 % | 1.55 / 0.92 |
| magnets | 12 | 1.14 | 1.17 | -2.9 % | 1.03 / 1.06 |
| bridges | 4 | 0.246 | 0.0893 | +175.4 % | 2.34 / 1.12 |
| q-axis rib | 4 | 0.635 | 0.804 | -21.1 % | 1.08 / 1.32 |
| pole cap | 52 | 3.26 | 2.64 | +23.4 % | 1.78 / 1.79 |
| rotor yoke | 14 | 2.44 | 1.74 | +40.1 % | 0.88 / 0.54 |

