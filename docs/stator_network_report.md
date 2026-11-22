# WP10 stator network: inductance components (smooth iron rotor)

| Quantity | Ref-I (9s/6p FSCW) | Ref-V (Prius 48s/8p) |
|---|---|---|
| Modelled sector | 3 slots, periodic | 6 slots, anti-periodic |
| Carter coefficient | 1.0705 | 1.0655 |
| Fundamental magnetizing inductance L_m1 (mH) | 0.825 | 6.114 |
| Air-gap inductance, smooth rotor, ideal iron (mH) | 1.206 (+46.2% harmonic leakage) | 6.287 (+2.8% harmonic leakage) |
| Slot leakage (mH) | 0.129 | 0.517 |
| End-winding leakage (mH) | 0.019 | 0.269 |
| Linear iron mu_r used (steel at 1.0 T) | 7507 | 7507 |
| Total L_d = L_q, smooth rotor, linear iron (mH) | 1.333 | 6.973 |
| Slot permeance coefficients | winding 0.343, wedge 0.419, opening 0.504 | winding 3.126, wedge 0.142, opening 0.529 |

The smooth-rotor value is an upper bound on Lq; the real rotors (WP11, WP12) add the magnet and barriers on the d-axis and the q-axis rotor iron.
