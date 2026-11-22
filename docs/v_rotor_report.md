# WP12 V rotor (Ref-V, Prius 2004): linear MEC parameters

Linear model: iron mu_r of M19-29G at 1.0 T (7507); bridges and center post saturated at 2.0 T (D40-D42); N28EH at 25 degC (Br 1.054 T).

| Bridge / post treatment | psi_m (mWb) | Ld (mH) | Lq (mH) | Lq/Ld | psi_m/Ld (A) |
|---|---|---|---|---|---|
| flux_source | 178.4 | 2.310 | 6.946 | 3.01 | 77 |
| magnet_reduction | 177.0 | 2.307 | 6.946 | 3.01 | 77 |
| linear | 124.9 | 4.171 | 6.947 | 1.67 | 30 |

## Against published Prius data (provisional; the check is nonlinear, CP5 / CP8)

| Quantity | Linear MEC | Published | Difference |
|---|---|---|---|
| psi_m (mWb), from measured back-EMF 85.7 V LL rms at 1000 rpm, 25 degC | 178.4 | 166.9 | +7% |
| Ld (mH), ORNL static (conditions not stated) | 2.31 | 1.92 | +20% |
| Lq (mH), ORNL static (conditions not stated) | 6.95 | about 5 | +39% |

The linear model has no iron saturation: at no load it already shows 1.61 T in the pole cap, 1.63 T in the rotor yoke and 1.02 T in the teeth, so psi_m and Lq are expected to fall in the nonlinear model (WP14). Ref-V rotor measured from ORNL/TM-2005/33 Fig. 21 (D45): rotor yoke 8.1 mm under the pole centre.

## Flux per pole at no load

| Path | mWb | share of magnet flux |
|---|---|---|
| Two magnets | 3.039 | 100 % |
| Two saturated bridges | 0.471 | 16% |
| Center post | none (one V pocket per pole, D45) | |
| Two end barriers (air) | 0.122 | 4% |
| Into the air gap | 2.446 | 80% |

## V angle sweep (same magnets, post and depth)

| alpha (deg) | psi_m (mWb) | Ld (mH) | Lq (mH) | Lq/Ld |
|---|---|---|---|---|
| 130 | 181.8 | 2.320 | 6.943 | 2.99 |
| 140 | 179.9 | 2.306 | 6.945 | 3.01 |
| 145 | 179.0 | 2.306 | 6.946 | 3.01 |
| 150 | 178.1 | 2.313 | 6.946 | 3.00 |
| 160 | 176.3 | 2.345 | 6.947 | 2.96 |
| 170 | 174.0 | 2.413 | 6.947 | 2.88 |
