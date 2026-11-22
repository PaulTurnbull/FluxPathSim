# WP14 / CP5: nonlinear motor network at no load

CP5 closed Nov 14, 2026 (D51): saturable bridges are the default bridge model; magnet-reduction default ratio 2:1; S3 leakage rule replaced; Ref-V magnet changed to an N28EH-class grade.

Saturable network (D50): stator tooth tips, bodies and yoke; rotor pole cap (radial and tangential branches), q-axis rib (two halves), rotor yoke, **bridges and center post** all on the steel's B-H curve (M19-29G, stacking factor applied). Magnets linear at Tm. Solved with the WP13 mesh Newton solver. No-load quantities are taken over one electrical period (48 rotor positions).

## 1. Prius no-load flux linkage and back-EMF vs ORNL

Measured (ORNL/TM-2006/423 Table 3.4, magnets at about 25 degC): 85.7 V line-line rms at 1000 rpm -> fundamental phase flux linkage psi_1 = 167.1 mWb (assuming a sinusoidal waveform). Model magnets: **N28EH** at 25 degC, Br 1.054 T (estimated grade, D51).

| Model | psi_1 (mWb) | vs measured | E LL rms at 1000 rpm (V) | E LL rms at 5998 rpm (V) |
|---|---|---|---|---|
| Linear (bridges as 2.0 T flux sources) | 179.2 | +7.2% | 93.6 | 561.4 |
| **Nonlinear (WP14)** | 174.2 | +4.2% | 91.0 | 545.8 |
| Measured | 167.1 | | 85.7 | 539.8 |

Nonlinear phase flux-linkage harmonics (relative to the fundamental): 3rd 0.1%, 5th 1.1%, 7th 0.6%, 9th 0.0%, 11th 1.0%, 13th 0.7%; total 1.8%.

### Magnet grade (CP5 decision, D51)

With the grade first estimated, N38UH (Br 1.252 T at 25 degC), the nonlinear model gave psi_1 = 204.3 mWb (+22%); saturation removed only 6.5 % of the linear excess. The MEC matches the measurement with Br of about 1.01 T. Paul's review: early-2000s traction designs, worried about demagnetization, used high heavy-rare-earth grades with low Br, some below 1.0 T. Ref-V now uses an N28EH-class grade (IEC 60404-8-1 REFeB 210/240, Br 1.06 T at 20 degC), marked estimated. The remaining +4.2% is within the +-10 % target and is left for the CP8 torque comparison and the P5 FEMM study (other candidates: vertex leakage, 3D end effects, estimated inputs).

| Br at 25 degC (T) | psi_1 (mWb) | vs measured |
|---|---|---|
| 1.252 (N38UH) | 204.3 | +22.3% |
| 1.150 | 189.5 | +13.4% |
| 1.054 (N28EH) | 174.2 | +4.2% |
| 1.010 | 166.7 | -0.2% |

## 2. Bridge-model comparison (D41)

No-load psi_1 with each bridge treatment, relative to the full nonlinear model (saturable iron and saturable bridges). 'Magnet reduction' removes the bridges and narrows each magnet by the strip that saturates them (Paul's rule): fixed 2:1 (default since CP5, D51) or B_sat / Br. **CP5 decision (D51):** saturable bridges are the default; the other treatments remain as options.

| Design | Iron | Bridges | psi_1 (mWb) | vs full nonlinear |
|---|---|---|---|---|
| Ref-V Prius | saturable | saturable (reference) | 174.21 | +0.0% |
| Ref-V Prius | saturable | flux source, 2.0 T | 176.52 | +1.3% |
| Ref-V Prius | saturable | magnet reduction, B_sat/Br | 179.12 | +2.8% |
| Ref-V Prius | saturable | magnet reduction, 2:1 (default) | 177.56 | +1.9% |
| Ref-V Prius | linear mu_r(1 T) | flux source, 2.0 T | 179.17 | +2.9% |
| Ref-V Prius | linear mu_r(1 T) | magnet reduction, B_sat/Br | 179.32 | +2.9% |
| Ref-V Prius | linear mu_r(1 T) | magnet reduction, 2:1 (default) | 177.72 | +2.0% |
| Ref-I | saturable | saturable (reference) | 16.07 | +0.0% |
| Ref-I | saturable | flux source, 2.0 T | 16.48 | +2.5% |
| Ref-I | saturable | magnet reduction, B_sat/Br | 16.49 | +2.6% |
| Ref-I | saturable | magnet reduction, 2:1 (default) | 16.00 | -0.5% |
| Ref-I | linear mu_r(1 T) | flux source, 2.0 T | 16.47 | +2.5% |
| Ref-I | linear mu_r(1 T) | magnet reduction, B_sat/Br | 16.49 | +2.6% |
| Ref-I | linear mu_r(1 T) | magnet reduction, 2:1 (default) | 15.99 | -0.5% |

## 3. Magnet flux split at the d-axis position (S3 revisit)

Per pole, from KCL at the pole cap (nonlinear model).

| Design | Magnet flux (mWb) | Bridges | Barriers | Center post | Gap |
|---|---|---|---|---|---|
| Ref-V Prius | 3.004 | 16.9% | 3.9% | 0.0% | **79.2%** |
| Ref-I | 0.583 | 20.5% | 8.6% | 0.0% | **70.9%** |

**CP5 decision (D51):** the S3 default rule (wt, hy proposals) replaces the fixed leakage factor 0.85 by the saturated bridge / post flux (2.0 T) plus a 5 % end-barrier allowance:

| Design | Network gap flux (mWb) | New S3 estimate (mWb) | Ratio |
|---|---|---|---|
| Ref-V Prius | 2.378 | 2.465 | 1.037 |
| Ref-I | 0.413 | 0.446 | 1.079 |

The fixed 0.85 overestimated the gap flux by about 10 % (Ref-V) and 20 % (Ref-I). The estimate only proposes default tooth and yoke widths; both reference designs enter them explicitly.


## 4. Peak flux density at no load

Maximum |B| over the branches of each region and over the electrical period.

| Region | Ref-V Prius | Ref-I |
|---|---|---|
| stator tooth tip | 0.89 T | 0.86 T |
| stator tooth body | 1.00 T | 1.08 T |
| stator yoke | 0.75 T | 0.97 T |
| rotor pole cap | 1.31 T | 1.15 T |
| rotor bridge | 2.15 T | 2.25 T |
| rotor q-axis rib | 0.00 T | 0.00 T |
| rotor yoke | 1.61 T | 0.73 T |
| magnet | 0.95 T | 1.04 T |

Ref-V Prius: bridge B at the d-axis position 2.15 T; magnet B 0.95 T (Br 1.05 T). The q-axis rib carries no flux at no load: the bridge flux of adjacent poles passes from one bridge to the next across the rib top.

Ref-I: bridge B at the d-axis position 2.25, 2.25 T; magnet B 1.04, 1.04 T (Br 1.15 T). The q-axis rib carries no flux at no load: the bridge flux of adjacent poles passes from one bridge to the next across the rib top.

Rotor yoke (Prius 1.85 T): the WP11 lumped branch carries a whole magnet's bottom-face flux through the region's mean width. Physically that flux builds up along the magnet towards the q-axis, where the section is widest, so the lumped branch likely overstates the yoke's B and MMF drop. A candidate refinement (split the yoke along the magnet), noted for CP5; it would raise psi_1, not lower it.

## 5. Torque cross-check

Average over one electrical period (61 positions) of T = 3/2 p (lambda_d i_q - lambda_q i_d) and of the virtual-work torque dW'/dtheta at constant phase currents (central difference). The two must agree on average (energy balance); the virtual-work torque also contains the ripple. Nonlinear model.

| Design | id (A) | iq (A) | T flux linkage (N m) | T virtual work (N m) | difference | ripple p-p (N m) |
|---|---|---|---|---|---|---|
| Ref-V Prius | 0 | 150 | 98.40 | 97.52 | 0.89% | 125.4 |
| Ref-V Prius | -150 | 200 | 257.48 | 256.11 | 0.53% | 511.3 |
| Ref-V Prius | -230 | 230 | 315.33 | 313.66 | 0.53% | 796.9 |
| Ref-I | 0 | 20 | 1.35 | 1.36 | 0.11% | 0.3 |
| Ref-I | -20 | 30 | 2.93 | 2.93 | 0.19% | 2.8 |
| Ref-I | -32 | 32 | 3.61 | 3.62 | 0.24% | 5.0 |

The MEC's air-gap permeances are piecewise linear in rotor angle, so its virtual-work torque has corners at slot-harmonic positions and overstates the ripple; the average is what v1 uses. Sample counts that are multiples of the slot-harmonic order alias the ripple into the average (24 positions gave a 36 % error on the Prius), hence the prime count.

## 6. Solve statistics (no load, per rotor position)

| Design | nodes | branches | saturable | Newton iterations (mean / max) | time per solve, mean (ms) |
|---|---|---|---|---|---|
| Ref-V Prius | 31 | 69 | 38 | 10.0 / 10 | 7.6 |
| Ref-I | 25 | 55 | 31 | 6.0 / 6 | 5.2 |

Time includes assembling the network for the rotor position. Target: 20 ms.

## Figures

`docs/noload_B_ref_v.png`, `docs/noload_B_ref_i.png`: modelled sector coloured by each MEC branch's |B| at no load (one rotor position).
