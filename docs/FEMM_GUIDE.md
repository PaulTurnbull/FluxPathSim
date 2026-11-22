# FEMM comparison: step-by-step guide (WP07)

This guide takes you from a fresh FEMM install to a FEMM-vs-MEC comparison of a design. Every step is one command
in a Command Prompt opened in the `code` folder. Each stage writes its results to `femm_runs\<design name>\`;
send Claude the `*_compare.md` file (and a screenshot when asked) after each stage.

You do not need to draw anything in FEMM: the generator draws the motor from the `.ipm.json` file, with the same
geometry the MEC uses.

## 0. One-time setup (about 10 minutes)

1. **FEMM version.** Start FEMM, open *Help > About*. FEMM 4.2 is needed (the 21 April 2019 build is the current
   release). Older 4.2 builds may lack the air-gap element used to turn the rotor; if *About* shows a build
   before 2018, install the current build from femm.info first.
2. **Register FEMM for Python** (once): right-click FEMM in the Start menu, *More > Run as administrator*, then
   close it.
3. **Install pyfemm** into the project's Python:

       .venv\Scripts\python -m pip install pyfemm

## 1. Check that Python can drive FEMM (1 minute)

    .venv\Scripts\python -m benchmarks.femm.run_femm check

A FEMM window opens, draws a small C-shaped iron core with a coil, solves it and closes. The console prints the
coil inductance, the no-fringing estimate and their ratio, and `OK: Python drives FEMM and reads results.` The
ratio should be between 1.0 and 1.6 (fringing at the gap adds inductance). The model is kept as
`femm_runs\femm_check.fem` if you want to open it.

If it fails: an error mentioning *ActiveX*, *COM* or *femm.ActiveFEMM* means step 0.2 was missed; *No module named
femm* means step 0.3 was missed.

## 2. Build the motor model and look at it (1-2 minutes)

    .venv\Scripts\python -m benchmarks.femm.run_femm build "benchmarks\ref_v_prius2004.ipm.json"

FEMM opens and draws the whole motor. FEMM stays open until you press Enter in the Command Prompt (it was
started by Python and closes when Python finishes); the model is also saved as `femm_runs\ref_v_prius2004\model.fem`,
which you can open in FEMM any time with *File > Open*. Things to look at in the FEMM window (zoom with the mouse wheel or the
toolbar magnifier):

- the stator with all slots, the rotor with its pockets and magnets, the shaft hole;
- two thin circles in the middle of the air gap: the **air-gap element** (AGE) that turns the rotor without
  redrawing it; the strip between them carries a `<No Mesh>` label (FEMM's air-gap element fills it itself);
- block labels (small squares with a name) in every region: the steel, *Air*, *Copper* (with the phase circuit A,
  B or C and the number of turns, negative for return conductors), the magnet grade (with its magnetization
  direction as an angle);
- *Mesh > Create Mesh* shows the mesh (a few tens of thousands of elements for the Prius).

`femm_runs\ref_v_prius2004\model.png` is a picture of the same geometry drawn by the generator (phases marked
A+ / A- etc., magnet directions as red arrows). **Send Claude a screenshot of the FEMM window** (whole motor and a
zoom on one pole) before going on.

## 3. No-load check: conventions (2-5 minutes)

    .venv\Scripts\python -m benchmarks.femm.run_femm noload "benchmarks\ref_v_prius2004.ipm.json"

FEMM solves the motor with no current at 24 rotor positions over one electrical period. The console shows each
solve, then the comparison. The first line of the report is the important one:

- **Conventions OK** — FEMM and the MEC agree on rotor direction, phase order and the d-axis. Go on.
- **Convention problem** — send Claude `noload_compare.md`; it is a sign or angle convention to fix in the
  generator, not a model error.

The report also gives the no-load flux linkage psi_1 from both models: the first real accuracy number.

## 4. MTPA points: the acceptance check (5-15 minutes)

    .venv\Scripts\python -m benchmarks.femm.run_femm mtpa "benchmarks\ref_v_prius2004.ipm.json"

This solves the points of spec §7.2: torque, apparent Ld and Lq on the MEC's MTPA trajectory at 25, 50, 75 and
100 % of Imax, plus psi_m, each averaged over 5 rotor positions (45 solves). The report table marks each quantity
*pass* or *MISS* against the acceptance limits (psi_m ±10 %, Ld / Lq ±15 %, torque ±10 %).

## 5. Flux maps (optional; about 10 hours on the Prius at the WP07 mesh)

    .venv\Scripts\python -m benchmarks.femm.run_femm map "benchmarks\ref_v_prius2004.ipm.json" --grid 11 --positions 3

363 solves on an 11 x 11 current grid (not part of the v1 validation, D87). Add `--hide` to keep FEMM minimised. Results are written row by row, so an
interrupted run keeps what it finished.

## 6. The validation runs: Prius and Ref-I, about 3 hours (D87)

The v1 validation uses two motors: the Prius (V rotor, distributed winding; its no-load and MTPA runs are already
done) and Ref-I (bar rotor, tooth coils). Full flux maps are not run; the flux-weakening envelope is checked at the
MEC's own operating points instead. The other benchmark motors are checked with the MEC only
(`.venv\Scripts\python -m benchmarks.mec_checks`, no FEMM, a few minutes).

**6a. See the plan** (points still to do and, where earlier runs give a solve time, the hours):

    .venv\Scripts\python -m benchmarks.femm.batch plan

**6b. Run it** (FEMM minimised; leave it running):

    .venv\Scripts\python -m benchmarks.femm.batch run --hide

| Job | Solves | Estimate |
|---|---|---|
| Prius noload, mtpa | done (WP07) | 0 |
| Prius envelope: 8 speeds above base x 3 positions | 24 | about 40 min at 100 s a solve |
| Ref-I noload (24), mtpa (45), envelope (24) | 93 | Ref-I timing is measured by its first job; a small model |

Jobs run stage by stage across the two motors, and every job resumes: if the run stops (Ctrl+C, a FEMM crash, a
reboot), the same command carries on where it stopped. A job that fails is logged in `femm_runs\batch_log.txt`
and the batch moves on. To stop at a time limit, Ctrl+C: everything finished so far is kept and reported.

**6c. Report.** The batch writes it at the end; to re-make it (it reads whatever results exist):

    .venv\Scripts\python -m benchmarks.accuracy_report --set validation

Send Claude the folder `femm_runs\accuracy\`. Per motor: the spec §7.2 checks, the torque error budget (which
flux-linkage term the error comes from), the envelope spot checks (torque and voltage at the same currents, and
envelope torque, base speed, power and efficiency estimated from the FEMM-corrected MEC map), and branch-group fluxes
from the kept FEMM solutions.

**Optional: faster meshes.** `run_femm mesh <design>` compares six mesh settings on two points (about 20 min on the
Prius) and suggests the fastest within 1 % of the WP07 mesh; `--mesh NAME` then applies it to the batch. Not needed
for the 3-hour plan. **Optional: the full WP25 set and flux maps** (`batch run --set all --stages
noload,mtpa,envelope,shift,map`): days of FEMM; kept for later releases.

## 7. Checking the FEMM export (CP-B, about 20 minutes)

Part 1 of WP29 writes `.fem` files directly (File > Export FEMM model..., or `fluxpathsim.femm.export`). This check
shows that FEMM opens, meshes and solves them and gets the same answer as the model the WP07 driver draws through
pyfemm.

1. **One command per motor** (each solves the exported file and the pyfemm-drawn model at the rated point, fine
   mesh; about 5 minutes for the Prius, 1 minute for Ref-I):

       .venv\Scripts\python -m benchmarks.femm.check_export benchmarks\ref_v_prius2004.ipm.json --point rated
       .venv\Scripts\python -m benchmarks.femm.check_export benchmarks\ref_i_oilpump.ipm.json --point rated

   Each prints a table (exported file, pyfemm-drawn, MEC) and writes
   `femm_runs\export_check\<name>_rated_check.md`. Acceptance: **within 0.1 %** (the last line says PASS).
2. **By hand, from the window** (a few minutes): open the Prius template, File > Export FEMM model..., choose
   "Rated point" and "Normal" mesh, save. Open the file in FEMM, Analysis > Analyze (it meshes first), View
   Results; compare the circuit flux linkages and the Lua console's `print(mo_gapintegral("AGE", 0))` with the side
   note (`.export.txt`). Tell me anything in the dialog or the note that is unclear.
3. Send me the two `_check.md` files (or their tables).

The sector option (periodic boundaries, about 8 x faster on the Prius) is WP29 part 2, after this check.

## 8. Hairpin checkpoint CP-D (WP33, about 1.5-2 hours)

Bar (hairpin) stators are drawn with each bar as its own copper block (one turn, in its phase's circuit) and the liner
and gaps as slot air; the rest of the model is as before. CP-D checks the MEC on the made-up hairpin benchmark Ref-H
(`benchmarks\ref_h_hairpin.ipm.json`: 48 slots, 8 poles, 6 hairpin layers, a = 4) and the WP32 AC factor.

1. **Look first (2 minutes):** File > New from template > Traction motor, hairpin (Ref-H); File > Export FEMM
   model..., no load, normal mesh; open it in FEMM and Mesh > Create Mesh. The 0.24 mm gaps between bars refine the
   slot mesh: note the node count (expect well above the Prius's).
2. **No load and MTPA (27 + 24 solves):**

       .venv\Scripts\python -m benchmarks.femm.batch plan --set cp-d --stages noload,mtpa --mtpa-positions 3
       .venv\Scripts\python -m benchmarks.femm.batch run --set cp-d --stages noload,mtpa --mtpa-positions 3 --hide

   (zero, MTPA and q-only at 25 / 50 / 75 / 100 % Imax, 3 rotor positions; no load at 24 positions). Results in
   `femm_runs\ref_h_hairpin\`, the accuracy report in `femm_runs\accuracy\accuracy_report.md`. Acceptance: the
   CP11 bands (psi_m within 5 %, Ld / Lq on MTPA within 16 % / 13 %, MTPA torque within 8 %).
3. **Slot AC factor (about 20 minutes, WP32 T3):**

       .venv\Scripts\python -m benchmarks.femm.slot_ac benchmarks\ref_h_hairpin.ipm.json

   Acceptance: the mean factor within 10 % of Dowell up to the frequency at maximum speed (933 Hz).
4. Send me `accuracy_report.md`, `ref_h_hairpin\mtpa_compare.md` and the slot AC `.md`.

## 8a. Quick hairpin check: Barwound 200 mm motor, under 2 hours (D118)

The first CP-D try (2026-11-19) did not finish one Ref-H no-load solve in 10 minutes: the model draws each of its 576
bars as its own block, and the 0.24 mm enamel gaps between bars (bars only 1.1 mm high) force a very fine slot mesh
on top of the fine (baseline) gap mesh. This quicker check uses Paul's simpler **Barwound 200 OD 135 rotor 65
length** design (48 slots, 8 poles, 2 hairpin layers = 4 bars per slot, a = 1, full pitch; the author's own design,
not included in the public repository, nor is its batch file `FEMM_QUICK_HAIRPIN.bat`) with two speed-ups:

* **normal mesh** (gap 0.5 g, air-gap-element arcs 0.5 deg; the export default) instead of the fine validation mesh;
* **bars lumped per slot** (mesh setting `gap-half-lumped`): the bars of a slot that carry the same phase and sign
  (all four here) are one copper block with their summed turns, filling the slot's winding region. Copper and air are
  both mu_r = 1, so this changes only where the current sits, not the iron; the effect is on the small slot-leakage
  share (expected under about 1-2 % on Ld / Lq, none on psi_m). Geometry: 692 nodes / 150 regions, about the
  Prius's 590 / 142 (per-bar: 1460 / 294).

Points: MTPA stage at 3 positions (zero, MTPA and q-only at 25 / 50 / 75 / 100 % Imax: 27 solves), then no load at 24
positions (24 solves). At the Prius's 1.5-2 minutes a solve that is 75-100 minutes. Run it all with
`FEMM_QUICK_HAIRPIN.bat` in the code folder, or step by step:

1. **Look first (3 minutes):**

       .venv\Scripts\python -m benchmarks.femm.run_femm build "results\Barwound 200 OD 135 rotor 65 length.ipm.json" --mesh gap-half-lumped --out femm_runs\barwound_200

   In FEMM: Mesh > Create Mesh and note the node count (expect roughly 80,000-100,000, like the Prius). Over
   about 150,000: use `--mesh coarse-lumped` in the steps below instead.
2. **MTPA (27 solves, about 45 minutes):**

       .venv\Scripts\python -m benchmarks.femm.run_femm mtpa "results\Barwound 200 OD 135 rotor 65 length.ipm.json" --positions 3 --mesh gap-half-lumped --out femm_runs\barwound_200 --hide

   **Time gate:** the first line printed gives the solve time. Over about 3 minutes, stop (Ctrl+C), delete
   `femm_runs\barwound_200\mtpa.csv` and start again with `--mesh coarse-lumped` (a CSV keeps its mesh;
   `--resume` refuses a different one). Interrupted on the same mesh: add `--resume`.
3. **No load (24 solves, about 40 minutes):** as step 2 with `noload` instead of `mtpa` and `--positions 24`.
4. **Optional, if time is left (about 10 small solves):**

       .venv\Scripts\python -m benchmarks.femm.slot_ac "results\Barwound 200 OD 135 rotor 65 length.ipm.json"

5. Send me `femm_runs\barwound_200\mtpa_compare.md`, `noload_compare.md` (and the slot AC `.md`). Acceptance as
   CP-D: the CP11 bands (psi_m within 5 %, Ld / Lq on MTPA within 16 % / 13 %, MTPA torque within 8 %).

If this runs quickly, Ref-H itself can be run the same way (lumped it has 612 nodes / 150 regions):
`batch run --set cp-d --stages noload,mtpa --mtpa-positions 3 --mesh gap-half-lumped --hide`.

## 8b. Double-V checkpoint CP-E: Ref-W, about 6 hours (WP35, D122; passed, D124)

Ref-W is Ref-H's hairpin stator and winding with a double-V rotor (only the rotor differs), so run it like the quick
hairpin check: normal mesh, bars lumped per slot (`gap-half-lumped`). Double-click `FEMM_CPE_DOUBLE_V.bat` in the code
folder, or:

    .venv\Scripts\python -m benchmarks.femm.batch run --set cp-e --stages noload,mtpa,envelope --mtpa-positions 3 --mesh gap-half-lumped --hide

Stages, in order: no load at 24 positions (conventions, psi_1), MTPA at 3 positions (27 solves), the envelope at 8
speeds above base speed x 3 positions (24 solves): 75 solves. Estimated at 2.5 hours; on Paul's PC it took 6 h 08 min
(no load about 220 s per solve, MTPA 175-360 s, envelope 300-590 s; D124).
Watch the first solve time in the log: over about 3 minutes, stop, delete `femm_runs\ref_w_doublev` and run
`FEMM_CPE_DOUBLE_V.bat coarse-lumped`. Short of time: leave out `envelope` (about 1.7 hours); the MTPA bands are the
gate. The batch resumes after an interruption.

Send me `femm_runs\ref_w_doublev\noload_compare.md`, `mtpa_compare.md`, `envelope_compare.md` and
`femm_runs\accuracy\accuracy_report.md`. Acceptance: the CP11 bands (psi_m within 5 %, Ld / Lq on MTPA within 16 % /
13 %, MTPA torque within 8 %; envelope torque within 12 % and max power within 10 % where the envelope stage ran). If
a pattern appears (for example the channel saturating under q load), the report's branch groups point to it and the
fix is scoped with you (plan §5, WP35).

## 8c. Surface-magnet checkpoint CP-F: Ref-S (WP36, D125) — passed on the MTPA stage (D126)

**As run (D126):** MTPA stage only, gap-half mesh (131,533 mesh nodes), 27 solves of 70-84 s, 35 min:

    .venv\Scripts\python -m benchmarks.femm.batch run --set cp-f --stages mtpa --mtpa-positions 3 --mesh gap-half --hide

Despite the small drawing, the half-machine model with a 0.5 mm gap meshes finely: on the baseline mesh the full
51 solves would have taken an estimated 3.5-5 h, not 1 h. Estimate any FEMM batch as the first solve time x the
number of solves.

Ref-S is a small made-up servo motor: 12 slots / 10 poles, tooth coils of round wire, radially magnetized surface
magnets (pole arc 0.8) under a 0.3 mm bandage. The model is small (about 930 drawing nodes), so the baseline mesh is
used. Double-click `FEMM_CPF_SPM.bat` in the code folder, or:

    .venv\Scripts\python -m benchmarks.femm.batch run --set cp-f --stages noload,mtpa --mtpa-positions 3 --hide

Stages: no load at 24 positions (conventions, psi_1), MTPA at 3 positions (27 solves): 51 solves. Watch the first
solve time in the log: over about 2 minutes, stop, delete `femm_runs\ref_s_servo` and run `FEMM_CPF_SPM.bat
gap-half`. The batch resumes after an interruption.

In FEMM each radially magnetized magnet is drawn as slices of at most 2 degrees, each magnetized along the radius
through its centre (FEMM gives one direction per block); the sleeve is part of the air gap (non-magnetic), and the
rotor lamination ends under the magnets.

Send me `femm_runs\ref_s_servo\noload_compare.md`, `mtpa_compare.md` and `femm_runs\accuracy\accuracy_report.md`.
Acceptance: the CP11 bands (psi_m within 5 %, Ld / Lq on MTPA within 16 % / 13 %, MTPA torque within 8 %). Things
to look at: the MTPA angle is small (Ld about equal to Lq), so the apparent Ld at 25 % Imax rests on a small id and
reads noisily; the q-only points are close to the MTPA points.

## Your own designs

The quickest way to look at any design in FEMM is the program itself: **File > Export FEMM model...** writes a
`.fem` file you open in FEMM and solve by hand (no Python needed; `docs/USER_GUIDE.md` §8). The commands below are
for the batch comparisons.

Use the path of any saved design instead of the Prius file, e.g. the Bench-V10 motor:

    .venv\Scripts\python -m benchmarks.femm.run_femm mtpa "benchmarks\set\bench_v10_fscw.ipm.json"

Other options on every solving stage: `--mesh NAME` (a mesh setting, `benchmarks\femm\mesh.py`), `--resume`
(skip points already in the CSV) and `--magnet-shift S` (magnets moved along their slots, -1 to 1).

## Some points only, and keeping FEMM's solutions

`--only` solves just the named points of a stage (names as in the CSV's `point` column: `zero`, `mtpa_0.25` ...
`q_1`); results go to their own CSV (e.g. `mtpa_q_1.csv`), so a full run's files are kept. `--keep-ans` keeps FEMM's
solution of every point in `femm_runs\<design>\ans\` (FEMM overwrites `model.ans` at each solve), for the field
comparison (`examples\femm_field_compare.py`). For example, the five rotor positions of q_1 on the Prius:

    .venv\Scripts\python -m benchmarks.femm.run_femm mtpa "benchmarks\ref_v_prius2004.ipm.json" --only q_1 --keep-ans --hide

## Re-making a report

    .venv\Scripts\python -m benchmarks.femm.run_femm compare "benchmarks\ref_v_prius2004.ipm.json" femm_runs\ref_v_prius2004\mtpa.csv

## What the comparison does

- Both models see the same geometry, materials, winding and currents. FEMM is solved at exactly the MEC's rotor
  angles and currents, and the MEC is solved directly at those points (not interpolated), so differences are
  model differences.
- FEMM is 2-D. The MEC's end-winding leakage term (L_end i) is added to FEMM's flux linkages before comparing, so
  the end-winding estimate is the same on both sides.
- Torque is compared as 3/2 p (lambda_d iq - lambda_q id) from each model's flux linkages. FEMM's own air-gap
  torque integral is listed beside it as a cross-check.
- `--linear` builds the model with linear steel (mu_r at 1 T) and compares with the MEC's linear network (bridges
  linear too).
- `--dry-run` runs everything without FEMM (the "FEMM" answers are the MEC's own, so all errors are zero). Use it
  to check that a design file is accepted before starting a long run.

## Model details (for reference)

Full machine (no symmetry boundaries); rotor drawn at angle 0 and turned by the air-gap element's inner angle;
outer stator surface A = 0; steel B-H curve from the materials library (the same curve as the MEC, extended to
3 T), stacking factor as FEMM's lamination fill; magnets linear with the MEC's Br, mu_r and Hc at the magnet
temperature; shaft, slot openings and pocket air are air; air-gap mesh size g / 3, elsewhere FEMM's automatic
mesh. Each phase is one series circuit; the circuit current is the phase current divided by the parallel paths
and every slot region carries its signed number of conductors.
