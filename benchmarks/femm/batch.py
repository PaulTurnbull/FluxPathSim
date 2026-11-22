"""Batch FEMM runs over the benchmark set (WP25, D87). Run from the ``code`` folder with the project's Python:

    .venv\\Scripts\\python -m benchmarks.femm.batch plan
    .venv\\Scripts\\python -m benchmarks.femm.batch run --hide
    .venv\\Scripts\\python -m benchmarks.femm.batch run --set ref_i_oilpump --stages noload,mtpa

CP-D (WP33, the hairpin benchmark Ref-H, about 1.5 h): ``run --set cp-d --stages noload,mtpa --mtpa-positions 3``.
CP-E (WP35, the double-V benchmark Ref-W, about 6 h on Paul's PC, D124): ``run --set cp-e --stages
noload,mtpa,envelope --mtpa-positions 3 --mesh gap-half-lumped``.
CP-F (WP36, the surface-magnet benchmark Ref-S): ``run --set cp-f --stages noload,mtpa --mtpa-positions 3``.

By default (D87) the batch runs the validation pair (Prius and Ref-I) through noload, mtpa, envelope and shift, about
3 hours of FEMM in all; ``--set all`` and ``--stages ...,map`` give the full WP25 set and flux maps (days).
Jobs go stage by stage across the motors, so a run stopped early still leaves complete comparisons for every motor.
Every job resumes: points already in a motor's CSV are skipped, so the same command continues after an
interruption (Ctrl+C, a FEMM crash, a reboot). A failing job is logged and the batch moves on. The log is
``femm_runs/batch_log.txt``; at the end the accuracy report is written (``benchmarks.accuracy_report``).

Stages
------
* ``noload`` — 24 positions over an electrical period (psi_1, waveform, conventions).
* ``mtpa`` — the spec §7.2 points (zero, MTPA and q-only at 25-100 % Imax) at 5 averaging positions; FEMM's
  solutions of zero, q_1 and mtpa_1 at the middle position are kept for the branch diagnostics.
* ``envelope`` — the MEC's maximum-torque points at 8 speeds above base speed, 3 positions (spot checks of the
  flux-weakening envelope instead of a full map).
* ``shift`` — magnets moved to either end of their slots (only designs with magnet fill < 1): zero and mtpa_1 at
  5 positions, shift -1 and +1, in ``femm_runs/<key>_shift-1`` / ``_shift+1``.
* ``map`` — grid x grid currents (id <= 0, iq >= 0, to 1.2 Imax) at the map positions (not run by default).
"""

from __future__ import annotations

import argparse
import datetime
import statistics
import sys
import time
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

STAGE_ORDER = ("noload", "mtpa", "envelope", "shift", "map")
DEFAULT_STAGES = ("noload", "mtpa", "envelope", "shift")      # D87: no full flux maps by default
KEEP_MTPA = ("zero@2", "q_1@2", "mtpa_1@2")           # FEMM solutions kept for the branch diagnostics
SHIFT_POINTS = ("zero", "mtpa_1")
SHIFTS = (-1.0, 1.0)


def jobs(benchmarks, stages, grid: int = 11, positions: int = 3, runs=None, mtpa_positions: int = 5) -> list:
    """(benchmark, stage, magnet shift, out folder, number of points) in run order."""
    runs = Path(runs) if runs else ROOT / "femm_runs"
    out = []
    for st in STAGE_ORDER:
        if st not in stages:
            continue
        for b in benchmarks:
            d = b.design()
            if st == "noload":
                out.append((b, "noload", 0.0, b.run_dir(runs), 24))
            elif st == "mtpa":
                out.append((b, "mtpa", 0.0, b.run_dir(runs), 9 * mtpa_positions))
            elif st == "envelope":
                out.append((b, "envelope", 0.0, b.run_dir(runs), 8 * 3))
            elif st == "shift":
                if float(d.rotor.magnet_fill) < 1.0:
                    for s in SHIFTS:
                        out.append((b, "shift", s, runs / f"{b.key}_shift{s:+g}",
                                    len(SHIFT_POINTS) * 5))
            elif st == "map":
                out.append((b, "map", 0.0, b.run_dir(runs), grid * grid * positions))
    return out


def _csv_name(stage: str) -> str:
    return {"shift": "mtpa_" + "-".join(SHIFT_POINTS) + ".csv"}.get(stage, f"{stage}.csv")


def done_points(folder: Path, stage: str) -> int:
    from benchmarks.femm.reader import read_csv
    p = Path(folder) / _csv_name(stage)
    if not p.exists():
        return 0
    try:
        return len({(str(r["point"]), int(r["position"])) for r in read_csv(p)[1]})
    except Exception:                                     # a damaged file is re-solved
        return 0


def seconds_per_solve(b, mesh: str, runs=None):
    """Median FEMM solve time (s) from this motor's earlier runs with the same mesh setting, or None."""
    from benchmarks.femm.reader import read_csv
    from benchmarks.femm.run_femm import header_value
    times = []
    base = Path(runs) if runs else ROOT / "femm_runs"
    for name in (b.key,) + tuple(b.run_dirs):
        for p in sorted((base / name).glob("*.csv")) if (base / name).is_dir() else []:
            try:
                header, rows = read_csv(p)
            except Exception:
                continue
            if (header_value(header, "mesh") or "baseline") == mesh:
                times += [r["solve_s"] for r in rows if r.get("solve_s")]
    return statistics.median(times) if times else None


def plan_text(js, mesh: str, runs=None) -> str:
    lines = [f"{'motor':22s} {'stage':8s} {'shift':>5s} {'points':>7s} {'to do':>6s} {'s/solve':>8s} {'hours':>6s}"]
    total_h, unknown = 0.0, 0
    rate = {}
    for b, st, s, folder, n in js:
        todo = max(0, n - done_points(folder, st))
        if b.key not in rate:
            rate[b.key] = seconds_per_solve(b, mesh, runs)
        r = rate[b.key]
        h = todo * r / 3600 if r else None
        if h is not None:
            total_h += h
        elif todo:
            unknown += todo
        lines.append(f"{b.key:22s} {st:8s} {s:+5g} {n:7d} {todo:6d} {(f'{r:.0f}' if r else '?'):>8s} "
                     f"{(f'{h:.1f}' if h is not None else '?'):>6s}")
    lines.append(f"Known time: about {total_h:.1f} h" + (f"; {unknown} points on motors with no timing yet "
                                                         "(run the mesh stage or one stage first)" if unknown else ""))
    return "\n".join(lines)


def run(js, *, mesh: str, grid: int, positions: int, femm, dry_run: bool, log, mtpa_positions: int = 5) -> list:
    from benchmarks.femm.run_femm import run_stage
    results = []
    for k, (b, st, s, folder, n) in enumerate(js):
        log(f"[{k + 1}/{len(js)}] {b.key}: {st}" + (f" (magnet shift {s:+g})" if s else "") + f", {n} points")
        t0 = time.perf_counter()
        try:
            if st == "shift":
                r = run_stage(femm, b.path, "mtpa", out=folder, only=",".join(SHIFT_POINTS), mesh=mesh,
                              magnet_shift=s, resume=True, dry_run=dry_run, log=log)
            elif st == "mtpa":
                r = run_stage(femm, b.path, "mtpa", out=folder, mesh=mesh, resume=True, dry_run=dry_run, log=log,
                              keep_ans=True, keep_points=KEEP_MTPA if mtpa_positions == 5 else
                              tuple(p.replace("@2", f"@{mtpa_positions // 2}") for p in KEEP_MTPA),
                              positions=mtpa_positions)
            elif st == "map":
                r = run_stage(femm, b.path, "map", out=folder, mesh=mesh, grid=grid, positions=positions,
                              resume=True, dry_run=dry_run, log=log)
            else:
                r = run_stage(femm, b.path, st, out=folder, mesh=mesh, resume=True, dry_run=dry_run, log=log)
            log(f"    done: {r['solved']} solved, {r['skipped']} already there, {r['minutes']:.1f} min; "
                f"report {r['report']}")
            results.append((b.key, st, s, "ok", r))
        except KeyboardInterrupt:
            log("    stopped by the user; run the same command again to continue")
            raise
        except Exception as e:                            # log and move on
            log(f"    FAILED after {(time.perf_counter() - t0) / 60:.1f} min: {e}")
            log("    " + traceback.format_exc().replace("\n", "\n    "))
            results.append((b.key, st, s, "failed", str(e)))
    return results


def main(argv=None) -> int:
    from benchmarks import benchmark_set as BS
    from benchmarks.femm import mesh as M
    ap = argparse.ArgumentParser(prog="batch", description="FEMM batch runs over the benchmark set (WP25)")
    ap.add_argument("action", choices=["plan", "run"])
    ap.add_argument("--set", default="validation",
                    help="benchmark keys, comma-separated; 'validation' (default: Prius and Ref-I, D87), 'cp-d' "
                         "(Ref-H hairpin, WP33), 'cp-e' (Ref-W double V, WP35), 'cp-f' (Ref-S surface magnets, WP36) or "
                         "'all'")
    ap.add_argument("--stages", default=",".join(DEFAULT_STAGES),
                    help="stages (default noload,mtpa,envelope,shift; add map for full flux maps)")
    ap.add_argument("--mesh", default=M.DEFAULT_MESH, choices=M.names())
    ap.add_argument("--grid", type=int, default=11, help="map grid points per axis (default 11)")
    ap.add_argument("--positions", type=int, default=3, help="map rotor positions (default 3)")
    ap.add_argument("--mtpa-positions", type=int, default=5,
                    help="rotor positions of the mtpa stage (default 5; CP-D uses 3)")
    ap.add_argument("--hide", action="store_true", help="minimise the FEMM window")
    ap.add_argument("--dry-run", action="store_true", help="no FEMM: a stand-in returns the MEC's values")
    ap.add_argument("--no-report", action="store_true", help="do not write the accuracy report at the end")
    ap.add_argument("--log", default=None, help="log file (default <runs>/batch_log.txt)")
    ap.add_argument("--runs", default=None, help="results folder (default femm_runs)")
    args = ap.parse_args(argv)

    stages = [s.strip() for s in args.stages.split(",") if s.strip()]
    bad = [s for s in stages if s not in STAGE_ORDER]
    if bad:
        ap.error(f"unknown stage(s): {', '.join(bad)} (stages: {', '.join(STAGE_ORDER)})")
    benchmarks = BS.select(args.set)
    runs = Path(args.runs) if args.runs else ROOT / "femm_runs"
    js = jobs(benchmarks, stages, args.grid, args.positions, runs, args.mtpa_positions)
    print(plan_text(js, args.mesh, runs))
    if args.action == "plan":
        return 0

    log_path = Path(args.log) if args.log else runs / "batch_log.txt"
    log_path.parent.mkdir(parents=True, exist_ok=True)

    def log(msg: str) -> None:
        line = f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}  {msg}"
        print(line, flush=True)
        with log_path.open("a", encoding="utf-8") as fh:
            fh.write(line + "\n")

    from benchmarks.femm.run_femm import open_femm
    log(f"Batch: {len(js)} jobs, mesh {args.mesh}, map {args.grid} x {args.grid} x {args.positions}"
        + (" (dry run)" if args.dry_run else ""))
    femm = None
    results = []
    try:
        if args.dry_run:                                  # the stand-in answers with the design being solved
            from benchmarks.femm.fake import FakeFemm
            for job in js:
                results += run([job], mesh=args.mesh, grid=args.grid, positions=args.positions,
                               femm=FakeFemm(job[0].design()), dry_run=True, log=log,
                               mtpa_positions=args.mtpa_positions)
        else:
            femm = open_femm(False, args.hide)
            results = run(js, mesh=args.mesh, grid=args.grid, positions=args.positions, femm=femm, dry_run=False,
                          log=log, mtpa_positions=args.mtpa_positions)
    except KeyboardInterrupt:
        return 130
    finally:
        if femm is not None and not args.dry_run:
            try:
                femm.closefemm()
            except Exception:
                pass
    failed = [r for r in results if r[3] != "ok"]
    log(f"Batch finished: {len(results) - len(failed)} jobs ok, {len(failed)} failed.")
    if not args.no_report:
        from benchmarks import accuracy_report
        md = accuracy_report.write(benchmarks=benchmarks, runs=runs, log=log)
        log(f"Accuracy report: {md}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
