# Prius q_1 (id 0, iq Imax, D83 network): FEMM flux across the q-axis rib and the pole cap

Exact cuts through FEMM's solutions (`mtpa --only q_1 --keep-ans`), across the iron only, all 8 poles (identical to
0.1 %), 5 rotor positions. Scripts `examples/femm_rib_cuts.py`, `examples/femm_cap_cuts.py`.

## q-axis rib (radial flux down the rib)

```
rib geometry: {'width_mm': 16.56, 'length_mm': 8.79} OB r 71.42 Rr 80.215
pos  r mm FEMM width FEMM |flux| mWb (8 ribs: mean, min, max) B iron   MEC rib_t / rib_b (mWb)
  1  72.0      15.75                2.356    2.354    2.357   1.90   2.208 / 2.187
  1  73.5      16.08                2.362    2.361    2.363   1.87   2.208 / 2.187
  1  75.0      16.41                2.360    2.359    2.361   1.83   2.208 / 2.187
  1  76.5      16.74                2.344    2.343    2.345   1.78   2.208 / 2.187
  1  78.0      17.06                2.299    2.298    2.300   1.72   2.208 / 2.187
  2  72.0      15.75                2.365    2.363    2.366   1.91   2.211 / 2.166
  2  73.5      16.08                2.373    2.372    2.374   1.88   2.211 / 2.166
  2  75.0      16.41                2.372    2.371    2.373   1.84   2.211 / 2.166
  2  76.5      16.74                2.361    2.360    2.362   1.80   2.211 / 2.166
  2  78.0      17.06                2.324    2.324    2.325   1.73   2.211 / 2.166
  3  72.0      15.75                2.341    2.339    2.342   1.89   2.165 / 2.135
  3  73.5      16.08                2.350    2.348    2.351   1.86   2.165 / 2.135
  3  75.0      16.41                2.351    2.349    2.352   1.82   2.165 / 2.135
  3  76.5      16.74                2.341    2.339    2.342   1.78   2.165 / 2.135
  3  78.0      17.06                2.300    2.299    2.301   1.72   2.165 / 2.135
  4  72.0      15.75                2.361    2.359    2.362   1.91   2.213 / 2.176
  4  73.5      16.08                2.368    2.366    2.369   1.87   2.213 / 2.176
  4  75.0      16.41                2.366    2.364    2.366   1.84   2.213 / 2.176
  4  76.5      16.74                2.350    2.349    2.352   1.79   2.213 / 2.176
  4  78.0      17.06                2.309    2.309    2.310   1.72   2.213 / 2.176
  5  72.0      15.75                2.360    2.358    2.361   1.91   2.179 / 2.148
  5  73.5      16.08                2.368    2.366    2.369   1.87   2.179 / 2.148
  5  75.0      16.41                2.367    2.366    2.368   1.84   2.179 / 2.148
  5  76.5      16.74                2.356    2.355    2.357   1.79   2.179 / 2.148
  5  78.0      17.06                2.316    2.315    2.316   1.73   2.179 / 2.148
```

**Reading:** the rib is not the error. FEMM carries 2.30-2.37 mWb per rib, the MEC 2.14-2.21 mWb (about 7 % low, not
high); FEMM's rib iron is 15.8-17.1 mm wide over 72-78 mm radius vs the MEC's 16.56 mm. The sensitivity result 'rib x
0.5 closes lambda_d' is compensation (less q flux overall), not a rib fault.

## Pole cap (sideways flux at each MEC cap-cell boundary)

```
cap_t branch (pole-frame angle deg; 0 = d-axis): FEMM |flux| / MEC |flux| mWb averaged over 5 positions, FEMM cap depth
  cap_t0_0  at -11.56 deg: FEMM 0.252  MEC 0.179  ratio 0.71   FEMM iron depth 4.71 mm
  cap_t0_1  at  -9.46 deg: FEMM 0.622  MEC 0.581  ratio 0.93   FEMM iron depth 6.06 mm
  cap_t0_2  at  -7.36 deg: FEMM 0.923  MEC 0.850  ratio 0.92   FEMM iron depth 7.27 mm
  cap_t0_3  at  -5.25 deg: FEMM 1.134  MEC 1.232  ratio 1.09   FEMM iron depth 8.35 mm
  cap_t0_4  at  -3.15 deg: FEMM 1.247  MEC 1.166  ratio 0.94   FEMM iron depth 9.30 mm
  cap_t0_5  at  -1.05 deg: FEMM 1.264  MEC 1.390  ratio 1.10   FEMM iron depth 10.13 mm
  cap_t0_6  at  +1.05 deg: FEMM 1.188  MEC 1.241  ratio 1.04   FEMM iron depth 10.13 mm
  cap_t0_7  at  +3.15 deg: FEMM 1.074  MEC 1.230  ratio 1.14   FEMM iron depth 9.30 mm
  cap_t0_8  at  +5.25 deg: FEMM 0.940  MEC 1.266  ratio 1.35   FEMM iron depth 8.35 mm
  cap_t0_9  at  +7.36 deg: FEMM 0.794  MEC 1.004  ratio 1.26   FEMM iron depth 7.27 mm
  cap_t0_10 at  +9.46 deg: FEMM 0.643  MEC 0.989  ratio 1.54   FEMM iron depth 6.06 mm
  cap_t0_11 at +11.56 deg: FEMM 0.490  MEC 0.686  ratio 1.40   FEMM iron depth 4.71 mm
```

**Reading:** on one half of the pole (negative pole-frame angles) the MEC's sideways cap flux matches FEMM within
about 10 %; on the other half it is 26-54 % high from +5 deg to the pole end, where FEMM's sideways flux falls away
steadily (it leaves the cap radially through the air gap) and the MEC's stays high to about +9.5 deg. The remaining
error is localised to how flux leaves that half of the cap: the cap-to-gap-to-tooth coupling there.

## Rotor surface: flux crossing the air gap per MEC surface node

FEMM: L (A(phi1) - A(phi2)) just inside the rotor surface over each node's span, mean of 8 poles; MEC: sum of the
air-gap branches on the node, image nodes (`~`, one pole on) folded in by anti-periodicity. Script
`examples/femm_gap_cuts.py`. Average of the 5 q_1 positions.

```
node     span (pole-frame deg)  FEMM mWb   MEC mWb  MEC-FEMM
QT0        -22.50 ..  -14.94      1.191     1.300    +0.109
A0_0       -14.94 ..  -11.56      0.325     0.303    -0.022
A0_1       -11.56 ..   -9.46      0.166     0.182    +0.016
A0_2        -9.46 ..   -7.36      0.104     0.141    +0.037
A0_3        -7.36 ..   -5.25      0.021     0.078    +0.057
A0_4        -5.25 ..   -3.15     -0.070    -0.006    +0.064
A0_5        -3.15 ..   -1.05     -0.158    -0.091    +0.067
A0_6        -1.05 ..   +1.05     -0.229    -0.174    +0.056
A0_7        +1.05 ..   +3.15     -0.283    -0.249    +0.034
A0_8        +3.15 ..   +5.25     -0.313    -0.301    +0.012
A0_9        +5.25 ..   +7.36     -0.333    -0.338    -0.005
A0_10       +7.36 ..   +9.46     -0.349    -0.374    -0.025
A0_11       +9.46 ..  +11.56     -0.362    -0.358    +0.004
A0_12      +11.56 ..  +14.94     -0.486    -0.697    -0.212
QT1        +14.94 ..  +22.50     -1.157    -0.907    +0.250
sums: FEMM -1.932  MEC -1.492
```

**Reading:**

- At the pole end the cap-edge cell plus the rib top carry nearly the same total (MEC -1.60, FEMM -1.64 mWb) but the
  MEC puts about 0.2 mWb into the cap edge that FEMM puts into the rib top: the source of the excess sideways cap flux
  on that half. The surface over the end barrier is split half to the cap edge, half to the rib top
  (`rotor_networks.BRIDGE_SPAN_TO_CAP = 0.5`). Moving it to the rib (0.25 / 0) improves psi_m (Prius -3.1 -> -2.1 /
  -1.4 %) but makes lambda_d at q_1 worse on the Prius (-22.7 -> -24.1 / -26.1 %). Kept at 0.5 for now.
- The lambda_d error is in the cells within about 7 deg of the d-axis: each is 0.03-0.07 mWb less negative in the MEC
  (0.28 mWb in all), so the gap flux reverses at about -6.5 deg in FEMM vs about -3 deg in the MEC. Those cells weigh
  most in lambda_d (as the per-tooth comparison found at the d-axis teeth).
