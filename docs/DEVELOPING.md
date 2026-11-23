# Developing FluxPathSim: test tiers

How much of the test suite to run, and when (v1.1 plan §4, WP28). The full suite takes 6-8 minutes; most changes
need only a minute of it.

## 1. The four tiers

| Tier | What runs | When | Time |
|---|---|---|---|
| **T0 Focused** | The new tests of the work package being built | While writing code | seconds |
| **T1 Impact set** | T0 + the test files mapped to every changed file + the v1 golden guard + the schema / API freezes, without `slow` tests | Before each commit inside a WP | 5-60 s |
| **T2 Full** | The whole suite, `slow` included | At the end of a WP that touched the shared core, and at every checkpoint | 6-8 min |
| **T3 FEMM** | Reduced FEMM stages on Paul's PC (`benchmarks.femm.batch`) | New physics only, at its checkpoint | 0.5-2 h |

The **shared core** is `fluxpathsim/model.py`, `mec/builder.py`, `mec/solver.py`, `fluxmap.py`, `performance.py` and
`results.py` (listed in `tests/impact_map.toml`).

## 2. Commands

**Use the program's own Python, `.venv\Scripts\python.exe`.** SETUP.bat installed pytest and the other packages
there; a plain `python` is usually the system Python, which gives "No module named pytest".

The simplest way on Windows is `TESTS.bat` in the code folder (double-click, or from a console in that folder):

```
TESTS.bat            T1: quick impact set for your uncommitted changes
TESTS.bat golden     the v1 golden guard only (about 5 s)
TESTS.bat fast       everything except the slow tests (about 3.5 min)
TESTS.bat full       T2: everything (6-8 min)
```

The same by hand, from a console in the code folder:

```
.venv\Scripts\python.exe -m pytest -q tests\test_wp29_femm_export.py     # T0: one file (or -k name)
.venv\Scripts\python.exe tools\impact_tests.py                          # T1: list the impact set for uncommitted changes
.venv\Scripts\python.exe tools\impact_tests.py --run                    # T1: ... and run it
.venv\Scripts\python.exe tools\impact_tests.py --base wp28-done --run   # T1 for everything changed since a tag
.venv\Scripts\python.exe tools\impact_tests.py --files fluxpathsim/fluxmap.py --run
.venv\Scripts\python.exe -m pytest -q                                   # T2: everything
.venv\Scripts\python.exe -m pytest -q -m "not slow"                     # everything except the slow studies
.venv\Scripts\python.exe -m tools.golden_v1                             # golden guard on its own, readable diff
```

(Or activate the environment once with `.venv\Scripts\activate`, after which plain `python` is the right one.)
On Linux or macOS the commands are the same with `python` and forward slashes.

Extra pytest arguments go after `--`, for example `... tools\impact_tests.py --run -- -x --durations=10`.

## 3. Markers

Registered in `pyproject.toml` (unknown markers are errors, `--strict-markers`):

| Marker | Meaning | Count |
|---|---|---|
| `slow` | Studies and real-run set-ups that only matter when their own module changes: flux-map refinement (WP16), real-result plots and window runs (WP23-24), FEMM dry runs and the accuracy harness (WP07, WP25), the self-test subprocess (WP27) | 38 tests, about 4.5 of the 7.5 minutes here |
| `femm` | FEMM model generator and accuracy-harness tests (`benchmarks/femm`; dry runs, no FEMM needed) | whole files |
| `gui` | View-model and window tests (`fluxpathsim_gui`) | whole files |
| `golden` | The v1 golden guard | 4 tests |

Select with `-m`, e.g. `-m "not slow and not femm"`, `-m gui`.

A test is marked `slow` when it costs several seconds of its own (or its module fixture serves only slow tests).
Marking a test that shares an expensive module fixture with fast tests saves nothing: the fixture just moves to the
next test.

## 4. The impact map

`tests/impact_map.toml` maps glob patterns of repository paths to test files. A module maps to the tests whose
subject it is and its direct consumers, not to every test that imports it: engine behaviour on the reference motors
is covered by the golden guard instead. Changed test files always run themselves.

When you add a module, add a line for it. `tests/test_wp28_test_tiers.py` fails if a tracked file matches no pattern
or a listed test file does not exist, and the runner prints changed files that are not mapped.

## 5. The v1 golden guard

`tests/test_golden_v1.py` runs the Prius (Ref-V) and Ref-I on an 11 x 11 x 3 saturable flux map (no cache, about
4 s) and compares with `tests/golden_v1.json`: psi_m, Rs, Vmax; MTPA angle, currents, torque and apparent Ld, Lq at
25 / 50 / 75 / 100 % Imax; flux linkages, torque and apparent Ld, Lq at three fixed currents; base speed; and EM
torque, shaft torque, current, voltage, efficiency and region at 5 speeds up to the maximum speed.

Two tolerance classes (D95, D134):

- **1e-9 relative** for everything computed at given currents or speeds, and for the torque at the MTPA optimum.
  A change of 1e-8 in mu0 fails 60 of these values.
- **1e-6 relative** for quantities *located* by the MTPA maximum search: the MTPA angle and currents, Ld and Lq
  evaluated there, base speed and the envelope voltage, current and efficiency (`LOCATED` in `tools/golden_v1.py`;
  current and efficiency added by D134: in MTPV the envelope point is found by a maximum-torque search over the
  current angle, and GitHub CI on Python 3.11 moved them by 2.5e-8 and 1.0e-8 with the torque unchanged). The torque is flat at its
  maximum, so its location is defined only to about the square root of machine precision (1.5e-8), and it moved by
  up to 1.9e-8 between Paul's Windows PC and Claude's Linux workspace with identical code. The values at the optimum
  agree to 1e-9 on both.

Every v1.1 feature must leave v1 designs unchanged and proves it with this one test.

**Regenerating the values is a decision**, logged in DECISIONS.md and in the file itself, never a way to make the
test pass:

```
.venv\Scripts\python.exe -m tools.golden_v1                                       # see what moved, and by how much
.venv\Scripts\python.exe -m tools.golden_v1 --write --decision D95 --reason "one line: why v1 behaviour changed"
```

`--write` refuses to run without a decision number. After regenerating, run T2 and re-check the reference
reports, and consider whether the FEMM validation (Prius, Ref-I) needs re-running (it does if the guard moved
materially).

If the guard fails on another PC with no code change, look at the `rel` column: a few 1e-10-1e-8 differences in
search-located quantities are a platform difference (BLAS, NumPy build), not a regression. Record it and adjust the
tolerance classes by decision, as D95 and D134 did; do not regenerate the values:

```
.venv\Scripts\python.exe -m tools.golden_v1 --settings-only --decision Dnn --reason "which quantities and why"
```

`--settings-only` writes the new `LOCATED` list into the file and logs the decision, leaving the recorded values
untouched (it does not run the designs).

## 6. What is deliberately not re-run

- Geometry fuzz: 500 cases in the WP's own tests at WP end, only when a geometry file changed.
- Flux-map refinement studies (`slow`): only when `fluxmap.py` changes (T2).
- GUI suites: only when `fluxpathsim_gui/` changes.
- Benchmark-set MEC checks (`benchmarks/mec_checks.py`, 7 motors, about 3 min): at checkpoints.
- Prius / Ref-I FEMM validation: only if the golden guard moves.
