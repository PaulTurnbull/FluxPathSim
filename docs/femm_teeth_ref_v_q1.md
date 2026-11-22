# Prius q_1 (id 0, iq Imax): stator tooth-body flux, FEMM vs MEC at all five rotor positions

FEMM solutions from `mtpa --only q_1 --keep-ans`; cuts across each tooth body (exact iron). Electrical angle of the tooth
from the nearest d-axis (pole centre; q-axis at +-90). Magnitudes (cut signs flip on anti-periodic images).

| Position | Tooth | el. deg from d-axis | MEC (mWb) | FEMM (mWb) | MEC - FEMM |
|---|---|---|---|---|---|
| 1 | body0 | -66 | 1.190 | 1.182 | +0.008 |
| 1 | body1 | -36 | 1.096 | 0.914 | +0.181 |
| 1 | body2 | -6 | 0.403 | 0.703 | -0.300 |
| 1 | body3 | +24 | 1.193 | 1.198 | -0.004 |
| 1 | body4 | +54 | 1.215 | 1.216 | -0.001 |
| 1 | body5 | +84 | 1.226 | 1.237 | -0.011 |
| 2 | body0 | -78 | 1.205 | 1.214 | -0.009 |
| 2 | body1 | -48 | 1.186 | 1.177 | +0.009 |
| 2 | body2 | -18 | 0.189 | 0.145 | +0.044 |
| 2 | body3 | +12 | 1.127 | 1.155 | -0.028 |
| 2 | body4 | +42 | 1.213 | 1.212 | +0.001 |
| 2 | body5 | +72 | 1.226 | 1.242 | -0.016 |
| 3 | body0 | -90 | 1.210 | 1.224 | -0.013 |
| 3 | body1 | -60 | 1.208 | 1.217 | -0.008 |
| 3 | body2 | -30 | 0.837 | 0.448 | +0.389 |
| 3 | body3 | +0 | 0.687 | 0.947 | -0.260 |
| 3 | body4 | +30 | 1.191 | 1.197 | -0.006 |
| 3 | body5 | +60 | 1.227 | 1.238 | -0.011 |
| 4 | body0 | +78 | 1.212 | 1.226 | -0.014 |
| 4 | body1 | -72 | 1.220 | 1.228 | -0.008 |
| 4 | body2 | -42 | 1.097 | 0.980 | +0.117 |
| 4 | body3 | -12 | 0.036 | 0.346 | -0.310 |
| 4 | body4 | +18 | 1.165 | 1.174 | -0.008 |
| 4 | body5 | +48 | 1.229 | 1.231 | -0.002 |
| 5 | body0 | +66 | 1.211 | 1.225 | -0.014 |
| 5 | body1 | -84 | 1.222 | 1.237 | -0.014 |
| 5 | body2 | -54 | 1.152 | 1.143 | +0.008 |
| 5 | body3 | -24 | 0.655 | 0.287 | +0.368 |
| 5 | body4 | +6 | 0.938 | 1.090 | -0.152 |
| 5 | body5 | +36 | 1.213 | 1.220 | -0.007 |

## Reading

- Teeth more than about 45 electrical degrees from the d-axis (towards the q-axis) agree within 1-2 % at every position.
- The mismatch is in the one or two teeth nearest the **d-axis** (-42 to +6 el. deg), where the q-axis current reverses
  the tooth flux (FEMM 0.15-0.95 mWb there vs 1.2 elsewhere): one tooth up to +0.39 mWb in the MEC, the next up to
  -0.31 mWb, at every position. These teeth weigh most in lambda_d. (The earlier 'pole-edge teeth' reading came from
  tooth numbers, not angles, and is withdrawn.)
- A finer MEC pole-cap grid (n_cap 7 -> 31) moves lambda_d only from -33.6 % to -30.4 %.
- Pictures: `femm_mec_bmap_ref_v_q1_pos3.png`, `..._pos5.png` (`examples/femm_mec_bmap.py`). FEMM's rotor iron under
  and beside the V is at about 1.8-2.0 T on both sides of the V tip; the MEC carries the yoke flux in one branch.
