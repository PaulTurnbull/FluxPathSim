# WP08 winding report

## Winding factors (star of slots)

| Q | 2p | q | layers | pitch | kw1 | kp1 | kd1 | repeats every | boundary |
|---|---|---|---|---|---|---|---|---|---|
| 9 | 6 | 1/2 | 2 | 1 | 0.8660 | 0.8660 | 1.0000 | 3 slots | periodic |
| 12 | 8 | 1/2 | 2 | 1 | 0.8660 | 0.8660 | 1.0000 | 3 slots | periodic |
| 12 | 10 | 2/5 | 2 | 1 | 0.9330 | 0.9659 | 0.9659 | 6 slots | anti-periodic |
| 12 | 14 | 2/7 | 2 | 1 | 0.9330 | 0.9659 | 0.9659 | 6 slots | anti-periodic |
| 9 | 8 | 3/8 | 2 | 1 | 0.9452 | 0.9848 | 0.9598 | 9 slots | periodic |
| 9 | 10 | 3/10 | 2 | 1 | 0.9452 | 0.9848 | 0.9598 | 9 slots | periodic |
| 18 | 16 | 3/8 | 2 | 1 | 0.9452 | 0.9848 | 0.9598 | 9 slots | periodic |
| 12 | 10 | 2/5 | 1 | 1 | 0.9659 | 0.9659 | 1.0000 | 6 slots | anti-periodic |
| 24 | 4 | 2 | 2 | 5 | 0.9330 | 0.9659 | 0.9659 | 6 slots | anti-periodic |
| 48 | 8 | 2 | 2 | 5 | 0.9330 | 0.9659 | 0.9659 | 6 slots | anti-periodic |
| 36 | 4 | 3 | 2 | 7 | 0.9019 | 0.9397 | 0.9598 | 9 slots | anti-periodic |
| 48 | 8 | 2 | 1 | 6 | 0.9659 | 1.0000 | 0.9659 | 6 slots | anti-periodic |
| 36 | 6 | 2 | 1 | 6 | 0.9659 | 1.0000 | 0.9659 | 6 slots | anti-periodic |
| 12 | 4 | 1 | 2 | 3 | 1.0000 | 1.0000 | 1.0000 | 3 slots | anti-periodic |

## Reference motors

### Ref-I: 48 V oil-pump IPMSM (made-up)

| Item | Value |
|---|---|
| Layout | 2 layer(s), side, pitch 1, 3 coils/phase x 15 turns |
| kw1 (kp x kd) | 0.8660 (0.8660 x 1.0000) |
| Conductors per slot | 30 |
| Target Cu area per conductor (kfill 0.40) | 1.440 mm2 |
| Wire | AWG 16 heavy build: bare 1.291 mm, insulated 1.370 mm |
| Cu area per conductor | 1.309 mm2 |
| Achieved fill (Cu / winding area) | 0.363 (insulated 0.409) |
| Current density at Imax 45 A pk | 24.3 A/mm2 rms |
| End turn per end / mean turn | 18.3 / 116.6 mm |
| Rs at 130 degC | 99.02 mOhm |
| End-winding leakage | 18.6 uH |

### Ref-V: 2004 Toyota Prius traction motor

| Item | Value |
|---|---|
| Layout | 1 layer(s), single, pitch 6, 8 coils/phase x 9 turns |
| kw1 (kp x kd) | 0.9659 (1.0000 x 0.9659) |
| Conductors per slot | 9 |
| Target Cu area per conductor (kfill 0.45) | 8.474 mm2 |
| Wire | 4 x AWG 14 heavy build: bare 1.628 mm, insulated 1.715 mm |
| Cu area per conductor | 8.324 mm2 |
| Achieved fill (Cu / winding area) | 0.442 (insulated 0.491) |
| Current density at Imax 325 A pk | 27.6 A/mm2 rms |
| End turn per end / mean turn | 137.5 / 442.2 mm |
| Rs at 100 degC | 86.67 mOhm |
| End-winding leakage | 268.8 uH |
