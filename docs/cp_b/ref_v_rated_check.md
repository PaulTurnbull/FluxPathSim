# FEMM export check: Ref-V: 2004 Toyota Prius traction motor, rated

Rotor angle 22.5 deg (MEC), mesh fine; exported file Ref-V__2004_Toyota_Prius_traction_motor_rated.fem, 97853 mesh nodes; pyfemm-drawn 97853 mesh nodes.

| Quantity | Exported .fem | pyfemm-drawn | MEC (2-D) | Exported vs pyfemm (%) |
|---|---:|---:|---:|---:|
| lambda_a (mWb) | -150.76 | -150.76 | -176.33 | +0.000 |
| lambda_b (mWb) | 406.96 | 406.96 | 430.78 | +0.000 |
| lambda_c (mWb) | -194.17 | -194.17 | -179.68 | +0.000 |
| lambda_d (mWb) | -171.43 | -171.43 | -201.26 | +0.000 |
| lambda_q (mWb) | 347.06 | 347.06 | 352.45 | +0.000 |
| torque, gap integral (N m) | 481.09 | 481.09 | 373.29 | +0.000 |
| torque, 3/2 p (ld iq - lq id) (N m) | 399.77 | 399.77 | 373.29 | +0.000 |

Flux-linkage differences are relative to the largest pyfemm phase / dq flux linkage.
**Largest difference 0.000 % -> PASS** (CP-B: within 0.1 %).
