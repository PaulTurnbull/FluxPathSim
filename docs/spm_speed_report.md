# Ref-S surface-magnet speed (WP36b, D127)

Three changes after CP-F (D126): at least 5 magnet cells per pole (was 9), a 5 x 7 x 5 flux map for surface magnets (was 21 x 21 x 5 + the id > 0 row), and control mode "id0" (id = 0 below base speed, field weakening above) as an option. Ref-S stays on MTPA (Q1).

## 1. Rotor cells against the CP-F FEMM points

FEMM: gap-half mesh, 3 positions, the MEC's D125 MTPA currents. MEC error per magnet-cell count; ✗ outside the CP11 band.

| Quantity | FEMM | 3 cells | **5 cells (WP36b)** | 7 cells | 9 cells (D125) | Band |
|---|---|---|---|---|---|---|
| psi_m (mWb) | 75.92 | +1.6 % | +1.6 % | +1.6 % | +1.6 % | ±5 % |
| Ld apparent (mH) at 25 % Imax | 2.668 | -1.1 % | -5.9 % | -8.9 % | -9.3 % | ±16 % |
| Lq apparent (mH) at 25 % Imax | 2.863 | +8.9 % | +0.2 % | -6.3 % | -6.1 % | ±13 % |
| Torque (N m) at 25 % Imax | 2.417 | +1.6 % | +1.6 % | +1.6 % | +1.6 % | ±8 % |
| Ld apparent (mH) at 50 % Imax | 2.586 | -1.3 % | -5.1 % | -7.6 % | -8.2 % | ±16 % |
| Lq apparent (mH) at 50 % Imax | 2.823 | +10.1 % | +1.5 % | -5.1 % | -4.9 % | ±13 % |
| Torque (N m) at 50 % Imax | 4.816 | +1.7 % | +1.7 % | +1.7 % | +1.7 % | ±8 % |
| Ld apparent (mH) at 75 % Imax | 2.483 | -1.8 % | -5.2 % | -6.6 % | -7.6 % | ±16 % |
| Lq apparent (mH) at 75 % Imax | 2.769 | +11.6 % | +3.0 % | -3.5 % | -3.4 % | ±13 % |
| Torque (N m) at 75 % Imax | 7.172 | +1.8 % | +1.9 % | +2.0 % | +2.0 % | ±8 % |
| Ld apparent (mH) at 100 % Imax | 2.371 | -1.2 % | -4.1 % | -5.4 % | -6.2 % | ±16 % |
| Lq apparent (mH) at 100 % Imax | 2.685 | +14.0 % ✗ | +5.2 % | -1.0 % | -1.0 % | ±13 % |
| Torque (N m) at 100 % Imax | 9.453 | +1.9 % | +2.1 % | +2.4 % | +2.3 % | ±8 % |

psi_m and torque do not depend on the cell count; more cells lower both inductances, and 5 cells is closest to FEMM overall (D126).

## 2. Run time and results (whole `api.run`, no cache)

| Case | Rotor nodes | Map solves | Map (s) | Run (s) | psi_m (mWb) | Rated T (N m) | Base speed (rpm) | Max power (kW) |
|---|---|---|---|---|---|---|---|---|
| D125: 9 cells, 21 x 21 x 5, MTPA | 177 | 2415 | 22.03 | 23.29 | 76.41 | 9.665 | 3794 | 3.941 |
| WP36b: 5 cells, 5 x 7 x 5, MTPA (Ref-S default) | 117 | 210 | 1.17 | 1.85 | 76.34 | 9.613 | 3772 | 3.912 |
| WP36b: 5 cells, 5 x 7 x 5, id = 0 | 117 | 210 | 0.96 | 1.64 | 76.34 | 9.523 | 3610 | 3.912 |
| 5 cells, 21 x 21 x 5, id = 0 (fine map) | 117 | 2415 | 9.70 | 10.37 | 76.34 | 9.523 | 3610 | 3.913 |

Times from Claude's workspace (Paul's PC: D125 run 24.7 s). The rest of a run is the no-load waveform and field checks (about 0.5 s) and the envelope (about 0.2 s); unchanged (Q3, D126).

## 3. id = 0 against MTPA control on Ref-S (5 x 7 x 5 map)

| Speed (rpm) | MTPA: T (N m), id (A), region | id = 0: T (N m), id (A), region |
|---|---|---|
| 1000 | 9.512, -2.15, MTPA | 9.414, 0.00, id=0 |
| 3000 | 9.456, -2.15, MTPA | 9.355, 0.00, id=0 |
| 3700 | 9.438, -2.15, MTPA | 9.417, -1.26, FW |
| 4000 | 9.340, -4.41, FW | 9.340, -4.41, FW |

Base speed: MTPA 3772 rpm, id = 0 3610 rpm (MTPA's small -id, -2.15 A, lowers the voltage). Above base speed both add -id to hold the voltage; an id = 0 drive adds just enough (the smallest current angle on the current limit), D127. Just above its base speed the id = 0 torque rises a little: Ref-S has some saliency at Imax (apparent Lq / Ld about 1.13 in FEMM, 1.2-1.3 in the MEC), so the added -id brings reluctance torque until the current angle reaches the MTPA angle; from there both controls give the same envelope.

| Efficiency (%) at | MTPA | id = 0 |
|---|---|---|
| 2.38 N m, 1000 rpm | 92.63 | 92.59 |
| 7.14 N m, 1000 rpm | 88.01 | 87.86 |
| 2.38 N m, 3000 rpm | 93.28 | 93.23 |
| 7.14 N m, 3000 rpm | 94.22 | 94.08 |
| 2.38 N m, 4000 rpm | 92.75 | 92.69 |
| 7.14 N m, 4000 rpm | 94.89 | 94.89 |

![envelope](spm_speed_ref_s.png)

Map size: `tests/test_wp36b_spm_speed.py::test_small_map_refinement_gate` (5 x 7 x 5 against 21 x 21 x 5 at 1 x and 3 x Imax) and `examples/spm_map_size.py`.
