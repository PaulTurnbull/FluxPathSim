# WP13 nonlinear solver: evidence

Mesh (loop-flux) Newton-Raphson with the analytic Jacobian l/A dH/dB, an Armijo line search on the stored magnetic energy (convex, so descent is guaranteed from any start) and a secant-permeability fixed-point fallback with exact line minimisation (D38, D48). Steel: M19-29G. Tolerance: KVL residual <= 1e-9 x the largest MMF in the problem.

## 1. Single saturable branch vs bisection

Coil MMF F drives an iron core (200 mm, 4 cm2) in series with a 0.5 mm air gap. Reference: bisection (Brent) on F = l H(B) + g B / mu0 to 1e-15.

| F (A) | B, solver (T) | B, bisection (T) | relative error | Newton iterations |
|---|---|---|---|---|
| 5 | 0.0106140910 | 0.0106140910 | 4.5e-12 | 2 |
| 50 | 0.1118587951 | 0.1118587951 | 6.0e-10 | 2 |
| 500 | 1.1786405199 | 1.1786405199 | 2.2e-16 | 3 |
| 2000 | 1.7270124095 | 1.7270124095 | 1.6e-11 | 7 |
| 10000 | 2.0346109960 | 2.0346109960 | 0.0e+00 | 5 |
| 100000 | 2.6443472117 | 2.6443472117 | 4.4e-16 | 3 |
| 1e+06 | 8.2878839941 | 8.2878839941 | 3.4e-14 | 1 |

## 2. CP3 bridge circuit

Coil, iron core and a 0.5 mm air gap in parallel with a thin saturable bridge (2 mm x 0.1 cm2): the circuit used at CP3 to show that undamped nodal Newton fails. Iterations to convergence from the default start (linear solve at mu_r(1.0 T)).

| Coil MMF (A) | Core B (T) | Bridge B (T) | Undamped nodal Newton (CP3) | WP13 Newton | line-search cuts | WP13 fixed point |
|---|---|---|---|---|---|---|
| 50 | 0.159 | 1.951 | 9 | 8 | 0 | 13 |
| 200 | 0.528 | 2.110 | no convergence (60) | 10 | 0 | 8 |
| 500 | 1.226 | 2.306 | 14 | 10 | 0 | 7 |
| 1000 | 1.561 | 2.393 | 5 | 8 | 0 | 10 |
| 2000 | 1.730 | 2.436 | 5 | 7 | 0 | 11 |
| 5000 | 1.946 | 2.491 | 5 | 6 | 0 | 11 |
| 10000 | 2.035 | 2.514 | 5 | 5 | 0 | 12 |
| 20000 | 2.112 | 2.533 | 5 | 4 | 0 | 10 |
| 50000 | 2.324 | 2.587 | 5 | 3 | 0 | 8 |

## 3. Residual history

CP3 circuit at 1000 A, started with every branch flux 10,000 times its solution (far beyond saturation):

| Iteration | relative KVL residual |
|---|---|
| 0 | 1.02e+00 |
| 1 | 9.75e-01 |
| 2 | 9.42e-01 |
| 3 | 8.50e-01 |
| 4 | 4.07e-01 |
| 5 | 5.16e-02 |
| 6 | 1.75e-03 |
| 7 | 2.68e-06 |
| 8 | 6.40e-12 |

Line-search step cuts: 0. The last steps show the quadratic convergence of Newton (the error roughly squares each iteration).

## 4. Motor networks with saturable iron

Full linear WP10-WP12 networks (sector, rotor at phi_A + tau/3) with every stator tooth tip, tooth body and yoke segment and every rotor pole-cap, q-rib and rotor-yoke branch given the steel's B-H curve. Bridges and posts remain the WP11/12 saturated flux sources (WP14 makes them saturable). Times are the mean of 5 solves of the assembled network, including the topology analysis.

| Design | id (A) | iq (A) | Newton iterations | cuts | fallback | peak iron B (T) | KVL residual | time (ms) |
|---|---|---|---|---|---|---|---|---|
| Ref-V Prius | 0 | 0 | 7 | 0 | no | 1.85 | 5e-11 | 7.5 |
| Ref-V Prius | -325 | 0 | 7 | 0 | no | 2.01 | 4e-11 | 5.8 |
| Ref-V Prius | 0 | 325 | 7 | 0 | no | 2.13 | 4e-12 | 6.0 |
| Ref-V Prius | -227.5 | 227.5 | 9 | 0 | no | 2.15 | 2e-11 | 6.7 |
| Ref-V Prius | 0 | 975 | 9 | 0 | no | 2.47 | 3e-15 | 7.0 |
| Ref-V Prius | 975 | 0 | 11 | 0 | no | 2.49 | 9e-13 | 7.9 |
| | | | | | | | | 31 nodes, 69 branches, 36 loop unknowns |
| Ref-I | 0 | 0 | 2 | 0 | no | 1.15 | 2e-10 | 2.9 |
| Ref-I | -45 | 0 | 6 | 0 | no | 1.36 | 4e-12 | 5.1 |
| Ref-I | 0 | 45 | 7 | 0 | no | 2.03 | 9e-11 | 5.4 |
| Ref-I | -31.5 | 31.5 | 8 | 0 | no | 1.89 | 4e-14 | 6.0 |
| Ref-I | 0 | 135 | 12 | 0 | no | 2.29 | 6e-11 | 8.0 |
| Ref-I | 135 | 0 | 9 | 0 | no | 2.22 | 3e-10 | 6.9 |
| | | | | | | | | 25 nodes, 55 branches, 27 loop unknowns |

## 5. Timing on a 156-node grid

12 x 13 grid of saturable iron with coils, air gaps and an anti-periodic boundary: 156 nodes, 300 branches, 144 loop unknowns, 271 saturable branches, peak B 2.01 T. Newton: 17 iterations, 31.6 ms per solve (WP14 target for the motor network: 20 ms).
