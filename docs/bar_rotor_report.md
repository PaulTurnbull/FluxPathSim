# WP11 bar rotor (Ref-I): linear MEC parameters

Linear model: iron mu_r of M270-35A at 1.0 T (7507); bridges saturated, as flux sources at 2.0 T (D40); magnet N42SH at 120 degC (Br 1.153 T, mu_r 1.05).

| Quantity | d-axis aligned (1 position) | Average of 3 positions over a slot pitch |
|---|---|---|
| psi_m (mWb) | 16.97 | 16.38 |
| Ld (mH) | 0.613 | 0.705 |
| Lq (mH) | 1.331 | 1.320 |
| Saliency Lq/Ld | 2.17 | 1.87 |
| Characteristic current psi_m/Ld (A) vs Imax 45 A pk | 28 | 23 |

psi_m over one electrical period (36 positions): mean 16.45, min 15.84, max 16.97 mWb.

## Flux per pole at no load

| Path | mWb | share of magnet flux |
|---|---|---|
| Magnet | 0.582 | 100 % |
| Two saturated bridges | 0.106 | 18% |
| Two end barriers (air) | 0.051 | 9% |
| Into the air gap | 0.424 | 73% |

S3 default rule assumes 85 % reaches the gap; the network gives 73% (note for the S3 revisit at CP5).

## Independent hand estimate

Magnet + Carter gap, saturated bridges as fixed leakage, barrier leakage ignored, rectangular field over the pole-cap arc: psi_m = 18.75 mWb. Network (3-position average) is -12.6% (barrier leakage is the main difference).

## Magnet fill fraction sweep (D30): SynRM to IPM

| Fill | psi_m (mWb) | Ld (mH) | Lq (mH) | Lq/Ld | psi_m/Ld (A) |
|---|---|---|---|---|---|
| 0.00 | 0.00 | 0.701 | 1.320 | 1.88 | 0 |
| 0.25 | 4.11 | 0.702 | 1.320 | 1.88 | 6 |
| 0.50 | 8.22 | 0.703 | 1.320 | 1.88 | 12 |
| 0.75 | 12.31 | 0.704 | 1.320 | 1.88 | 17 |
| 1.00 | 16.38 | 0.705 | 1.320 | 1.87 | 23 |

Linear-stage approximation (D40): the saturated-bridge flux is scaled with the fill fraction, so psi_m falls to zero at fill 0 (SynRM). Ld barely changes with fill because the magnet's recoil permeability (1.05) is close to air. The nonlinear model (WP14) treats bridge saturation properly; a SynRM's unsaturated bridges will then raise Ld.
