"""Command line for the FEMM comparison (WP07, WP25). Run from the ``code`` folder with the project's Python:

    .venv\\Scripts\\python -m benchmarks.femm.run_femm check
    .venv\\Scripts\\python -m benchmarks.femm.run_femm build   DESIGN.ipm.json
    .venv\\Scripts\\python -m benchmarks.femm.run_femm mesh    DESIGN.ipm.json
    .venv\\Scripts\\python -m benchmarks.femm.run_femm noload  DESIGN.ipm.json
    .venv\\Scripts\\python -m benchmarks.femm.run_femm mtpa    DESIGN.ipm.json
    .venv\\Scripts\\python -m benchmarks.femm.run_femm envelope DESIGN.ipm.json
    .venv\\Scripts\\python -m benchmarks.femm.run_femm map     DESIGN.ipm.json --grid 11 --positions 3
    .venv\\Scripts\\python -m benchmarks.femm.run_femm compare DESIGN.ipm.json femm_runs\\NAME\\mtpa.csv

Results go to ``femm_runs/<design file name>/``: the ``.fem`` model, a picture of it, ``<stage>.csv`` and the
comparison ``<stage>_compare.md`` with plots. ``--dry-run`` uses a stand-in for FEMM (no FEMM needed; the
"results" are the MEC's own, so the comparison shows zero error). ``--hide`` keeps the FEMM window minimised.
``--mesh NAME`` picks a mesh setting (``benchmarks/femm/mesh.py``; the ``mesh`` stage compares them all);
``--resume`` skips points already in the CSV (an interrupted run continues); ``--magnet-shift S`` moves the
magnets along their slots (fill < 1; results to ``<name>_shift<S>``). Many designs in one go:
``benchmarks.femm.batch``. Guide: ``docs/FEMM_GUIDE.md``.
"""

from __future__ import annotations

import argparse
import datetime
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

STAGES = ("check", "build", "mesh", "noload", "mtpa", "envelope", "map", "compare")


def open_femm(dry_run: bool = False, hide: bool = False, design=None):
    if dry_run:
        from benchmarks.femm.fake import FakeFemm
        return FakeFemm(design)
    try:
        import femm
    except ImportError:
        sys.exit("pyfemm is not installed in this Python. Run:  .venv\\Scripts\\python -m pip install pyfemm")
    femm.openfemm(1 if hide else 0)
    return femm


def default_out(design_path: Path, magnet_shift: float = 0.0) -> Path:
    name = Path(design_path).name.replace(".ipm.json", "").replace(".json", "")
    if magnet_shift:
        name += f"_shift{magnet_shift:+g}"
    return ROOT / "femm_runs" / name


def _progress(t0, log=print):
    def cb(done, total, row):
        el = time.perf_counter() - t0
        eta = el / done * (total - done)
        log(f"  {done:4d} / {total}  {row['point']:>10}  pos {int(row['position'])}  "
            f"lambda_d {1e3 * row['lambda_d_Wb']:8.2f} mWb  lambda_q {1e3 * row['lambda_q_Wb']:8.2f} mWb  "
            f"({row['solve_s']:.1f} s; about {eta / 60:.0f} min left)")
    return cb


def header_value(header: list, key: str):
    """Value of a ``key: value`` line in a CSV header (None if absent)."""
    for h in header:
        if h.lower().startswith(key.lower() + ":"):
            return h.split(":", 1)[1].strip()
    return None


def stage_points(design, stage: str, positions=None, grid: int = 11, sp=None) -> list:
    from benchmarks.femm import points as P
    if stage == "noload":
        return P.noload_points(design, positions or 24, sp)
    if stage == "mtpa":
        return P.mtpa_points(design, positions or 5, sp=sp)
    if stage == "envelope":
        return P.envelope_points(design, n_theta=positions or 3, sp=sp)
    if stage == "map":
        return P.map_points(design, grid, positions or 3, sp=sp)
    raise ValueError(f"No point list for stage '{stage}'.")


def run_stage(femm, design_path, stage: str, *, out=None, positions=None, grid: int = 11, linear: bool = False,
              only=None, keep_ans: bool = False, mesh: str = "baseline", magnet_shift: float = 0.0,
              resume: bool = False, dry_run: bool = False, log=print, points=None, keep_points=None) -> dict:
    """Draw the design in FEMM, solve one stage's points and write the CSV and comparison report.

    Returns {"csv", "report", "solved", "skipped", "minutes"}. With ``resume`` the points already in the CSV (same
    point name and position) are skipped and new rows appended; the CSV's input hash, mesh and magnet shift must
    match. ``points`` overrides the stage's point list (dicts as in ``benchmarks.femm.points``); with ``keep_ans``,
    ``keep_points`` (``"<point>@<position>"`` strings) limits the kept FEMM solutions to those points."""
    from fluxpathsim import api
    from benchmarks.benchmark_set import input_hash
    from benchmarks.femm import mesh as M
    from benchmarks.femm import points as P
    from benchmarks.femm.driver import draw, run_points
    from benchmarks.femm.model import build_model, check_model
    from benchmarks.femm.reader import read_csv, write_report

    dpath = Path(design_path)
    design = api.load(dpath)
    out = Path(out) if out else default_out(dpath, magnet_shift)
    out.mkdir(parents=True, exist_ok=True)
    setting = M.get(mesh)
    m = build_model(design, linear=linear, magnet_shift=magnet_shift, **setting.build_kwargs(design))
    problems = check_model(m)
    if problems:
        raise RuntimeError("The generated model has problems (send this to Claude): " + "; ".join(problems))
    _picture(m, out / "model.png")

    sp, _ = P.parts(design)
    pts = list(points) if points is not None else stage_points(design, stage, positions, grid, sp)
    tag = stage + ("_linear" if linear else "")
    if only:
        want = [w.strip() for w in (only.split(",") if isinstance(only, str) else only) if w.strip()]
        names = sorted({str(p_["point"]) for p_ in pts})
        unknown = [w for w in want if w not in names]
        if unknown:
            raise ValueError(f"No point named {', '.join(unknown)} in this stage (points: {', '.join(names)})")
        pts = [p_ for p_ in pts if str(p_["point"]) in want]
        tag += "_" + "-".join(want)
    csv_path = out / f"{tag}.csv"
    h = input_hash(design)
    skipped = 0
    append = False
    if resume and csv_path.exists():
        old_header, old_rows = read_csv(csv_path)
        done = {(str(r["point"]), int(r["position"])) for r in old_rows}
        n0 = len(pts)
        pts = [p_ for p_ in pts if (str(p_["point"]), int(p_["position"])) not in done]
        skipped, append = n0 - len(pts), True
        if pts:                                            # adding points: the file's settings must match
            for key, want_v in (("input hash", h), ("mesh", mesh), ("magnet shift", f"{magnet_shift:g}")):
                have = header_value(old_header, key)
                default = {"mesh": "baseline", "magnet shift": "0"}.get(key)
                if (have if have is not None else default) not in (None, want_v):
                    raise RuntimeError(f"{csv_path.name} was made with {key} {have or default}, this run has "
                                       f"{want_v}: use the same setting, another --out folder, or delete the file "
                                       "to start again.")
        log(f"Resuming {csv_path.name}: {skipped} of {n0} points already solved"
            + (f" (mesh {header_value(old_header, 'mesh') or 'baseline'})." if not pts else "."))
    t1 = time.perf_counter()
    if pts:
        fem = draw(femm, m, out / ("model_linear.fem" if linear else "model.fem"))
        log(f"Model drawn: {fem}  ({len(m.nodes)} nodes, {len(m.labels)} regions; mesh {mesh})")
        header = [f"design: {design.name}", f"file: {dpath.name}", f"stage: {stage}", f"linear steel: {linear}",
                  f"points: {len(pts) + skipped}", f"model: {len(m.nodes)} nodes, {len(m.segments)} segments, "
                  f"{len(m.arcs)} arcs", f"mesh: {mesh}", f"mesh setting: {setting.describe()}",
                  f"magnet shift: {magnet_shift:g}", f"input hash: {h}",
                  f"date: {datetime.datetime.now():%Y-%m-%d %H:%M}", f"dry run: {dry_run}"]
        log(f"Solving {len(pts)} points ({stage}); results to {csv_path}")
        run_points(femm, m, sp, pts, csv_path, stage, header, progress=_progress(t1, log), append=append,
                   keep_ans=(out / "ans") if keep_ans else None, fem_path=fem,
                   keep_points=set(keep_points) if keep_points else None)
    minutes = (time.perf_counter() - t1) / 60
    report = None
    try:
        report = write_report(design, csv_path, out)
    except (KeyError, ValueError, IndexError) as e:
        if not only:
            raise
        log(f"No comparison report for a partial point set ({e}); the CSV is {csv_path}")
    return {"csv": csv_path, "report": report, "solved": len(pts), "skipped": skipped, "minutes": minutes}


def run_mesh_study(femm, design_path, *, out=None, settings=None, dry_run: bool = False, log=print) -> dict:
    """Solve no load and the MTPA point at Imax (middle averaging position) with each mesh setting; write
    ``mesh.csv`` and ``mesh_compare.md`` (differences from ``baseline``, nodes, solve time)."""
    from fluxpathsim import api, performance
    from benchmarks.femm import mesh as M
    from benchmarks.femm import points as P
    from benchmarks.femm.driver import draw, run_points
    from benchmarks.femm.model import build_model, check_model

    dpath = Path(design_path)
    design = api.load(dpath)
    out = Path(out) if out else default_out(dpath)
    out.mkdir(parents=True, exist_ok=True)
    bar = getattr(design.stator, "slot_type", None) == "bar"
    names = list(settings or [k for k, v in M.MESH_SETTINGS.items() if bar or not v.lump_bars])
    if "baseline" not in names:
        names.insert(0, "baseline")
    sp, _ = P.parts(design)
    th = float(P.averaging_positions(design, 5, sp)[2])
    mach = performance.machine_model(design)
    _, i_d, i_q, _ = mach.mtpa(mach.Imax)
    csv_path = out / "mesh.csv"
    if csv_path.exists():
        csv_path.unlink()
    t1 = time.perf_counter()
    for k, name in enumerate(names):
        setting = M.get(name)
        m = build_model(design, **setting.build_kwargs(design))
        problems = check_model(m)
        if problems:
            raise RuntimeError(f"Mesh setting {name}: model problems: " + "; ".join(problems))
        fem = draw(femm, m, out / f"mesh_{name}.fem")
        pts = [{"point": f"{name}/zero", "position": 2, "theta_r": th, "id": 0.0, "iq": 0.0},
               {"point": f"{name}/mtpa_1", "position": 2, "theta_r": th, "id": float(i_d), "iq": float(i_q)}]
        header = [f"design: {design.name}", f"file: {dpath.name}", "stage: mesh",
                  f"settings: {', '.join(names)}", f"date: {datetime.datetime.now():%Y-%m-%d %H:%M}",
                  f"dry run: {dry_run}"]
        log(f"Mesh setting {k + 1} / {len(names)}: {name} ({setting.describe()})")
        run_points(femm, m, sp, pts, csv_path, "mesh", header, append=k > 0, fem_path=fem,
                   progress=_progress(time.perf_counter(), log))
    md = M.write_mesh_report(design, csv_path, out)
    return {"csv": csv_path, "report": md, "minutes": (time.perf_counter() - t1) / 60}


def _picture(m, path) -> None:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from benchmarks.femm.model import draw_model
    fig, ax = plt.subplots(figsize=(9, 9), layout="constrained")
    draw_model(m, ax)
    fig.savefig(path, dpi=120)
    plt.close(fig)


def main(argv=None) -> int:
    from benchmarks.femm import mesh as M
    ap = argparse.ArgumentParser(prog="run_femm", description="FEMM model generator and MEC comparison (WP07, WP25)")
    ap.add_argument("stage", choices=STAGES)
    ap.add_argument("design", nargs="?", help=".ipm.json design file")
    ap.add_argument("csv", nargs="?", help="CSV to compare (compare stage)")
    ap.add_argument("--positions", type=int, default=None, help="rotor positions (noload: 24; mtpa: 5; envelope: 3; map: 3)")
    ap.add_argument("--grid", type=int, default=11, help="map grid points per axis (default 11)")
    ap.add_argument("--linear", action="store_true", help="linear steel (mu_r at 1 T), for the linear checks")
    ap.add_argument("--out", default=None, help="output folder (default femm_runs/<design>)")
    ap.add_argument("--hide", action="store_true", help="minimise the FEMM window while solving")
    ap.add_argument("--dry-run", action="store_true", help="no FEMM: a stand-in returns the MEC's own values")
    ap.add_argument("--only", default=None,
                    help="solve only these points, comma-separated names as in the CSV (e.g. q_1 or zero,q_1); "
                         "results go to <stage>_<names>.csv so the full run's files are kept")
    ap.add_argument("--keep-ans", action="store_true",
                    help="keep FEMM's solution of every point in <out>/ans/ (about 13 MB each on the Prius)")
    ap.add_argument("--mesh", default=M.DEFAULT_MESH, choices=M.names(),
                    help="mesh setting (default baseline = the WP07 mesh); the mesh stage compares them")
    ap.add_argument("--settings", default=None, help="mesh stage: comma-separated settings (default: all)")
    ap.add_argument("--magnet-shift", type=float, default=0.0,
                    help="move the magnets along their slots by this fraction of the free travel (-1..1)")
    ap.add_argument("--resume", action="store_true", help="skip points already in the CSV and append")
    args = ap.parse_args(argv)

    if args.stage == "check":
        from benchmarks.femm.driver import check_setup
        out = Path(args.out) if args.out else ROOT / "femm_runs"
        out.mkdir(parents=True, exist_ok=True)
        femm = open_femm(args.dry_run, args.hide)
        r = check_setup(femm, out)
        femm.closefemm()
        print(f"FEMM check: C-core inductance {r['L_H'] * 1e3:.3f} mH, ideal (no fringing) {r['L_ideal_H'] * 1e3:.3f} "
              f"mH, ratio {r['ratio']:.2f}; solved in {r['solve_s']:.1f} s.")
        ok = 0.95 <= r["ratio"] <= 1.6
        print("OK: Python drives FEMM and reads results." if ok else
              "Unexpected ratio (expected 1.0-1.6 with fringing): send this output to Claude.")
        return 0 if ok else 1

    if not args.design:
        ap.error("this stage needs a design file")
    from fluxpathsim import api
    dpath = Path(args.design)
    design = api.load(dpath)

    if args.stage == "compare":
        from benchmarks.femm.reader import write_report
        if not args.csv:
            ap.error("compare needs the CSV file")
        out = Path(args.out) if args.out else Path(args.csv).parent
        md = write_report(design, args.csv, out)
        print(md.read_text(encoding="utf-8"))
        print(f"Report: {md}")
        return 0

    if args.stage == "build":
        from benchmarks.femm.driver import draw
        from benchmarks.femm.model import build_model, check_model
        out = Path(args.out) if args.out else default_out(dpath, args.magnet_shift)
        out.mkdir(parents=True, exist_ok=True)
        m = build_model(design, linear=args.linear, magnet_shift=args.magnet_shift,
                        **M.get(args.mesh).build_kwargs(design))
        problems = check_model(m)
        if problems:
            print("The generated model has problems (send this to Claude):")
            for p in problems:
                print("  -", p)
            return 1
        _picture(m, out / "model.png")
        femm = open_femm(args.dry_run, args.hide, design)
        fem = draw(femm, m, out / ("model_linear.fem" if args.linear else "model.fem"))
        print(f"Model drawn: {fem}  ({len(m.nodes)} nodes, {len(m.labels)} regions)")
        print("The model is open in the FEMM window (it is also saved). Mesh > Create Mesh shows the mesh. "
              f"Picture of the geometry: {out / 'model.png'}")
        if not args.dry_run:
            # FEMM was started by this Python process and closes when it exits: keep it open until Paul is done
            print(f"FEMM stays open until you press Enter here. (Later you can open {fem} in FEMM with File > Open.)")
            try:
                input()
            except EOFError:
                pass
            femm.closefemm()
        return 0

    femm = open_femm(args.dry_run, args.hide, design)
    try:
        if args.stage == "mesh":
            r = run_mesh_study(femm, dpath, out=args.out, dry_run=args.dry_run,
                               settings=args.settings.split(",") if args.settings else None)
        else:
            r = run_stage(femm, dpath, args.stage, out=args.out, positions=args.positions, grid=args.grid,
                          linear=args.linear, only=args.only, keep_ans=args.keep_ans, mesh=args.mesh,
                          magnet_shift=args.magnet_shift, resume=args.resume, dry_run=args.dry_run)
    except (RuntimeError, ValueError) as e:
        if args.only and str(e).startswith("No point named"):
            ap.error(f"--only: {e}")
        print(str(e))
        return 1
    finally:
        if not args.dry_run:
            femm.closefemm()
    print(f"Done in {r['minutes']:.1f} min.")
    if args.keep_ans:
        print(f"FEMM solutions kept in {Path(r['csv']).parent / 'ans'}")
    if r.get("report"):
        print(Path(r["report"]).read_text(encoding="utf-8"))
        print(f"Report: {r['report']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
