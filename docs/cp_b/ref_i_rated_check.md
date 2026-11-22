# FEMM export check: Ref-I: 48 V oil-pump IPMSM (made-up), rated

Rotor angle 40 deg (MEC), mesh fine; exported file Ref-I__48_V_oil-pump_IPMSM__made-up__rated.fem, 41856 mesh nodes; pyfemm-drawn 41856 mesh nodes.

| Quantity | Exported .fem | pyfemm-drawn | MEC (2-D) | Exported vs pyfemm (%) |
|---|---:|---:|---:|---:|
| lambda_a (mWb) | 2.728 | 2.728 | 0.42772 | +0.000 |
| lambda_b (mWb) | 21.79 | 21.79 | 25.758 | +0.000 |
| lambda_c (mWb) | -24.532 | -24.532 | -26.186 | +0.000 |
| lambda_d (mWb) | 2.7326 | 2.7326 | 0.42772 | +0.000 |
| lambda_q (mWb) | 26.744 | 26.744 | 29.99 | +0.000 |
| torque, gap integral (N m) | 3.6025 | 3.6025 | 4.3874 | +0.000 |
| torque, 3/2 p (ld iq - lq id) (N m) | 4.2465 | 4.2465 | 4.3874 | +0.000 |

Flux-linkage differences are relative to the largest pyfemm phase / dq flux linkage.
**Largest difference 0.000 % -> PASS** (CP-B: within 0.1 %).
