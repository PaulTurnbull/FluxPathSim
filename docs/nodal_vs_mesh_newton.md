# Undamped Newton: nodal vs mesh (CP3 evidence)

Circuit: coil MMF F -> iron core (M19, 200 mm x 4 cm2) -> node X; from X back to the
coil two parallel paths: a 0.5 mm air gap (4 cm2) and a thin saturable bridge
(2 mm x 0.1 cm2, like a rotor bridge). Plain Newton from a zero start, no damping,
tolerance 1e-9 on the relative residual, at most 60 iterations. This only
illustrates the finding; the WP13 solver will add damping and fallbacks.

| Coil MMF (A) | Core B (T) | Bridge B (T) | Nodal Newton iterations | Mesh Newton iterations |
|---|---|---|---|---|
| 50 | 0.16 | 1.95 | 9 | 8 |
| 200 | 0.53 | 2.11 | no convergence (60) | 10 |
| 500 | 1.23 | 2.31 | 14 | 12 |
| 1000 | 1.56 | 2.39 | 5 | 10 |
| 2000 | 1.73 | 2.44 | 5 | 9 |
| 5000 | 1.95 | 2.49 | 5 | 8 |
| 10000 | 2.03 | 2.51 | 5 | 7 |
| 20000 | 2.11 | 2.53 | 5 | 6 |
| 50000 | 2.32 | 2.59 | 5 | 5 |

Credit: Roy Schultz (Ford, GE) identified this behaviour in the mid-1990s, before
the published comparisons (Derbas et al. 2009, Bash et al. 2010). Decision D38.
