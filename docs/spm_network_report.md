# Ref-S surface-magnet network (WP36, D125)

![network](network_overlay_ref_s.png)

## Slotless limit against the closed form

Carter coefficient 1, no slot leakage, iron mu_r 1e7, linear; radial magnets; Ref-S otherwise. The closed
form has no leakage between the poles, so the MEC reads a little lower.

| Pole arc | Sleeve (mm) | MEC psi_m (mWb) | Closed form (mWb) | Difference | Lq / Ld |
|---|---|---|---|---|---|
| 1 | 0 | 90.708 | 91.458 | -0.82 % | 1.000 |
| 1 | 0.8 | 72.653 | 74.471 | -2.44 % | 1.000 |
| 0.8 | 0 | 86.124 | 86.982 | -0.99 % | 0.992 |
| 0.8 | 0.8 | 69.007 | 70.826 | -2.57 % | 0.996 |
| 0.6 | 0 | 73.249 | 73.991 | -1.00 % | 0.999 |
| 0.6 | 0.8 | 58.700 | 60.248 | -2.57 % | 0.998 |

## Saliency at small current (linear MEC, slotted, Ref-S stator)

| Pole arc | Magnetization | psi_m (mWb) | Ld (mH) | Lq (mH) | Lq / Ld |
|---|---|---|---|---|---|
| 1 | radial | 81.809 | 2.7017 | 2.7017 | 1.000 |
| 0.8 | radial | 77.650 | 2.7157 | 2.7088 | 0.997 |
| 0.6 | radial | 65.994 | 2.7025 | 2.7006 | 0.999 |
| 0.8 | parallel | 79.876 | 2.7157 | 2.7088 | 0.997 |

## Ref-S run (saturable, 21 x 21 x 5 map to id = +0.1 Imax)

psi_m 76.41 mWb; on MTPA at Imax (17 A peak): Ld 2.259 mH, Lq 2.742 mH, torque 9.66 N m at 5.5 deg; base speed 3794 rpm, max power 3.94 kW, rated efficiency 94.1 %; flux map 20.9 s, 2415 solves. FEMM comparison at CP-F.

Design checks: characteristic_current (info); reluctance_torque (info); magnet_eddy (info)
