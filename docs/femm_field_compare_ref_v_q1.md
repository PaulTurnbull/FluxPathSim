# FEMM field vs MEC network: Ref-V: 2004 Toyota Prius traction motor

Point: id 0 A, iq 198.9 A peak; rotor position 5 of 5 (theta_r 28.500 deg). FEMM file `model.ans`. Frame check: 100.0 % of FEMM magnet elements inside the MEC's magnets.
MEC (2-D, no end winding): lambda_d 86.7 mWb, lambda_q 441.7 mWb.

## Stator: flux through each tooth and yoke section (cut across the iron)

Sign of the FEMM column follows the cut direction, which flips on anti-periodic images; compare magnitudes.

| Branch | MEC (mWb) | FEMM (mWb) | MEC |B| (T) | FEMM |B| (T) | |MEC| - |FEMM| |
|---|---|---|---|---|---|
| tip0 | -1.080 | -1.067 | 1.61 | 1.59 | +0.014 |
| body0 | -1.211 | -1.225 | 2.02 | 2.05 | -0.014 |
| yoke0 | -0.166 | -0.423 | 0.11 | 0.27 | -0.257 |
| tip1 | -1.083 | 1.201 | 1.61 | 1.78 | -0.118 |
| body1 | -1.222 | 1.237 | 2.04 | 2.07 | -0.014 |
| yoke1 | -1.389 | 1.680 | 0.88 | 1.06 | -0.291 |
| tip2 | -1.016 | 0.814 | 1.51 | 1.21 | +0.202 |
| body2 | -1.152 | 1.143 | 1.92 | 1.91 | +0.008 |
| yoke2 | -2.540 | 2.832 | 1.61 | 1.80 | -0.292 |
| tip3 | -0.441 | 0.095 | 0.66 | 0.14 | +0.346 |
| body3 | -0.655 | 0.287 | 1.09 | 0.48 | +0.368 |
| yoke3 | -3.195 | 3.104 | 2.03 | 1.97 | +0.091 |
| tip4 | 0.757 | -0.972 | 1.12 | 1.44 | -0.215 |
| body4 | 0.938 | -1.090 | 1.57 | 1.82 | -0.152 |
| yoke4 | -2.257 | 2.056 | 1.43 | 1.30 | +0.201 |
| tip5 | 1.302 | -1.170 | 1.94 | 1.74 | +0.133 |
| body5 | 1.213 | -1.220 | 2.03 | 2.04 | -0.007 |
| yoke5 | -1.045 | 0.824 | 0.66 | 0.52 | +0.221 |

## Magnets: flux along the magnetization (FEMM: mean B.n over the magnet x width x L)

| Magnet | FEMM (mWb) | FEMM B.n (T) |
|---|---|---|
| pole 0 magnet 0 | 1.283 | 0.813 |
| pole 0 magnet 1 | 1.266 | 0.802 |
| pole 1 magnet 0 | 1.284 | 0.813 |
| pole 1 magnet 1 | 1.267 | 0.802 |

MEC magnet branches: r.magnet0_L 1.138 mWb (0.721 T), r.magnet0_R 1.215 mWb (0.770 T)

## Rotor regions: iron |B| (FEMM over each region polygon, all poles; MEC branches of the key)

| Region | FEMM mean (T) | FEMM 90th pct (T) | MEC branches mean (T) | MEC max (T) | MEC branches |
|---|---|---|---|---|---|
| pole_cap | 1.78 | 2.12 | 1.32 | 2.03 | 14 |
| bridge | 1.89 | 2.52 | 2.18 | 2.49 | 2 |
| q_rib | 1.86 | 2.29 | 1.22 | 1.29 | 2 |
| rotor_yoke | 1.64 | 2.16 | 1.26 | 2.07 | 2 |

## Rotor branches: flux through a cut at the branch midpoint (approximate in the rotor)

Cuts follow the network drawing, which is schematic in the rotor (two yoke branches share one cut); use the pole-cap tangential rows and the region table above.

| Branch | key | MEC (mWb) | FEMM (mWb) | MEC |B| | FEMM |B| |
|---|---|---|---|---|---|
| r.magnet0_L | rotor.magnet[0] | 1.138 | 0.122 | 0.72 | 0.08 |
| r.magnet0_R | rotor.magnet[0] | 1.215 | -1.429 | 0.77 | 0.90 |
| r.cap_r0_0 | rotor.pole_cap[0] | -0.023 | 0.266 | 0.06 | 0.64 |
| r.cap_r0_1 | rotor.pole_cap[0] | 0.237 | 0.037 | 0.58 | 0.09 |
| r.cap_r0_2 | rotor.pole_cap[0] | 0.534 | -0.461 | 1.32 | 1.14 |
| r.cap_r0_3L | rotor.pole_cap[0] | 0.390 | -0.327 | 1.94 | 1.63 |
| r.cap_r0_3R | rotor.pole_cap[0] | -0.311 | 0.132 | 1.55 | 0.66 |
| r.cap_r0_4 | rotor.pole_cap[0] | 0.117 | -0.057 | 0.29 | 0.14 |
| r.cap_r0_5 | rotor.pole_cap[0] | 0.612 | -0.675 | 1.49 | 1.65 |
| r.cap_r0_6 | rotor.pole_cap[0] | 0.798 | -0.738 | 1.91 | 1.77 |
| r.cap_t0_0 | rotor.pole_cap[0] | 0.423 | -0.486 | 0.92 | 1.05 |
| r.cap_t0_1 | rotor.pole_cap[0] | 0.871 | -0.804 | 1.38 | 1.27 |
| r.cap_t0_2 | rotor.pole_cap[0] | 1.560 | -1.130 | 2.03 | 1.47 |
| r.cap_t0_3 | rotor.pole_cap[0] | 1.262 | -0.985 | 1.64 | 1.28 |
| r.cap_t0_4 | rotor.pole_cap[0] | 0.961 | -0.877 | 1.52 | 1.39 |
| r.cap_t0_5 | rotor.pole_cap[0] | 0.865 | -0.568 | 1.87 | 1.23 |
| r.bridge0_L | rotor.bridge[0][0] | 0.220 | -0.123 | 1.87 | 1.04 |
| r.bridge0_R | rotor.bridge[0][1] | 0.293 | -0.000 | 2.49 | 0.00 |
| r.ryoke0_L | rotor.rotor_yoke[0] | -1.929 | -0.559 | 2.07 | 0.60 |
| r.ryoke0_R | rotor.rotor_yoke[0] | -0.425 | -0.559 | 0.46 | 0.60 |
| r.rib0_t | rotor.q_rib[0] | 1.677 | 2.290 | 1.29 | 1.76 |
| r.rib0_b | rotor.q_rib[0] | 1.504 | -2.371 | 1.16 | 1.82 |
