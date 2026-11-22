"""Installation self-test (WP27): ``FluxPathSim-console.exe --self-test`` or ``python -m fluxpathsim_gui --self-test``.

Checks, in order, that everything the program needs is present and working: the Python packages, the materials
library, the five templates, one short engine run on the small template (coarse flux map), report and plot export in
every format, a surface-magnet and a double-V run, FEMM and DXF export (WP39), and (unless ``--no-gui``) the Qt window, built but never shown. Each step prints PASS or FAIL with
its time; the exit code is 0 when every step passes. Nothing outside a temporary folder is written: the window is
given its own throw-away settings file, so the user's preferences are untouched.

Its main use is checking a PyInstaller build (``docs/BUILD.md``), where a missing data file or hidden import shows
up only at run time.
"""

from __future__ import annotations

import os
import platform
import sys
import tempfile
import time
import traceback
from pathlib import Path
from typing import Callable

# Coarse map for the engine step: the result is not checked for accuracy, only that every stage runs.
SELFTEST_GRID = 11
SELFTEST_N_THETA = 1


def _say(out, text: str) -> None:
    try:
        out(text)
    except Exception:                    # windowed executable: no console to print to
        pass


def environment_text() -> str:
    from fluxpathsim import __version__
    frozen = getattr(sys, "frozen", False)
    where = sys.executable if frozen else str(Path(__file__).resolve().parents[1])
    return (f"FluxPathSim {__version__} self-test\n"
            f"  Python {platform.python_version()} ({platform.architecture()[0]}), {platform.platform()}\n"
            f"  {'Executable build' if frozen else 'Running from source'}: {where}")


def _step_imports(ctx):
    import matplotlib
    import numpy
    import pydantic
    import scipy
    import scipy.interpolate      # noqa: F401  (used by the flux maps)
    import scipy.optimize         # noqa: F401  (operating points)
    import scipy.sparse.linalg    # noqa: F401  (linear solvers)
    return (f"NumPy {numpy.__version__}, SciPy {scipy.__version__}, Pydantic {pydantic.__version__}, "
            f"Matplotlib {matplotlib.__version__}")


def _step_materials(ctx):
    from fluxpathsim import materials
    steels, magnets = materials.steel_names(), materials.magnet_names()
    if not steels or not magnets:
        raise RuntimeError("materials library is empty")
    mu = materials.steel(steels[0]).bh.mu(1.5)
    if not mu > 0:
        raise RuntimeError("B-H curve gives a non-positive permeability")
    return f"{len(steels)} steels, {len(magnets)} magnets ({materials.BUILTIN_PATH.name})"


def _step_templates(ctx):
    from fluxpathsim import api
    from fluxpathsim_gui.document import TEMPLATE_DIR
    files = sorted(TEMPLATE_DIR.glob("*.ipm.json"))
    if len(files) < 5:
        raise RuntimeError(f"expected 5 templates in {TEMPLATE_DIR}, found {len(files)}")
    for f in files:
        d = api.load(f)
        errors = [i for i in api.validate(d) if i.level == "error"]
        if errors:
            raise RuntimeError(f"{f.name}: {errors[0].message}")
        ctx.setdefault("designs", {})[f.name] = d
    return ", ".join(f.name for f in files)


def _step_engine(ctx):
    from fluxpathsim import api
    from fluxpathsim.fluxmap import FluxMapSettings
    designs = ctx.get("designs") or {}
    name = "ref_i_oilpump.ipm.json"
    if name not in designs:
        raise RuntimeError("template step failed; nothing to run")
    opts = api.RunOptions(map_settings=FluxMapSettings(n_id=SELFTEST_GRID, n_iq=SELFTEST_GRID,
                                                       n_theta=SELFTEST_N_THETA),
                          efficiency_map=False, cache=False)
    res = api.run(designs[name], opts)
    T = float(res.rated.T_shaft)
    if not T > 0:
        raise RuntimeError(f"rated shaft torque {T} N m is not positive")
    ctx["results"] = res
    return f"Ref-I rated shaft torque {T:.2f} N m at {res.rated.rpm:.0f} rpm (coarse map, not for use)"


def _step_new_rotors(ctx):
    """v1.1 rotors (WP39): one surface-magnet and one double-V design end to end (coarse maps: runs, not accuracy)."""
    from fluxpathsim import api
    from fluxpathsim.fluxmap import FluxMapSettings, default_settings
    designs = ctx.get("designs") or {}
    out = []
    for name, label in (("ref_s_servo.ipm.json", "Ref-S surface magnets"), ("ref_w_doublev.ipm.json", "Ref-W double V")):
        if name not in designs:
            raise RuntimeError(f"template {name} missing")
        d = designs[name]
        ms = (default_settings(d) if d.rotor.topology == "SPM"
              else FluxMapSettings(n_id=SELFTEST_GRID, n_iq=SELFTEST_GRID, n_theta=SELFTEST_N_THETA))
        res = api.run(d, api.RunOptions(map_settings=ms, efficiency_map=False, cache=False))
        T = float(res.rated.T_shaft)
        if not T > 0:
            raise RuntimeError(f"{label}: rated shaft torque {T} N m is not positive")
        out.append(f"{label} {T:.1f} N m")
        ctx.setdefault("v11", {})[name] = d
    return ", ".join(out) + " (coarse maps, not for use)"


def _step_exports(ctx):
    """FEMM model of the surface-magnet servo (radial magnet slices) and DXF outlines of the double-V hairpin design
    (WP39). The double V's FEMM model takes about 10 s (a block per bar), too long for a self-test."""
    from fluxpathsim.femm.export import export_femm
    from fluxpathsim.geometry.dxf import export_dxf
    designs = {**(ctx.get("designs") or {}), **(ctx.get("v11") or {})}
    spm, vv = designs.get("ref_s_servo.ipm.json"), designs.get("ref_w_doublev.ipm.json")
    if spm is None or vv is None:
        raise RuntimeError("templates ref_s_servo / ref_w_doublev missing")
    tmp = Path(ctx["tmp"])
    fem = export_femm(spm, tmp / "selftest", point="noload", mesh="coarse", mec_check=False)
    dxf = export_dxf(vv, tmp / "selftest")
    files = [Path(fem.fem_path), Path(dxf.dxf_path)]
    bad = [str(p.name) for p in files if not p.is_file() or p.stat().st_size == 0]
    if bad:
        raise RuntimeError(f"empty or missing: {', '.join(bad)}")
    return ", ".join(f"{p.suffix} {p.stat().st_size // 1024} kB" for p in files)


def _step_reports(ctx):
    from fluxpathsim import report
    res = ctx.get("results")
    if res is None:
        raise RuntimeError("engine step failed; nothing to export")
    tmp = Path(ctx["tmp"])
    files = [report.to_pdf(res, tmp / "selftest.pdf"), report.to_json(res, tmp / "selftest.json")]
    files += report.to_csv(res, tmp / "selftest")
    import matplotlib
    matplotlib.use("Agg", force=True)
    from matplotlib.figure import Figure

    from fluxpathsim_gui import result_plots
    fig = Figure(figsize=(6, 4))
    result_plots.plot_torque_speed(fig, res)
    for ext in ("png", "svg", "pdf"):
        p = tmp / f"selftest_plot.{ext}"
        fig.savefig(p)
        files.append(p)
    empty = [p.name for p in files if not Path(p).is_file() or Path(p).stat().st_size == 0]
    if empty:
        raise RuntimeError(f"empty or missing: {', '.join(empty)}")
    return f"{len(files)} files (PDF, JSON, CSV report; PNG, SVG, PDF plot)"


def _step_gui(ctx):
    import matplotlib
    from PySide6 import QtCore, QtWidgets
    matplotlib.use("QtAgg", force=True)

    from fluxpathsim_gui import prefs as P
    from fluxpathsim_gui.app import MainWindow
    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(["fluxpathsim-selftest"])
    win = MainWindow(prefs=P.Preferences(), prefs_path=Path(ctx["tmp"]) / "settings.json")
    app.processEvents()
    title = win.windowTitle()
    win.hide()
    win.deleteLater()
    app.processEvents()
    return f"Qt {QtCore.qVersion()}, platform '{app.platformName()}', window '{title}' built (not shown)"


STEPS: list[tuple[str, Callable]] = [
    ("Python packages", _step_imports),
    ("Materials library", _step_materials),
    ("Design templates", _step_templates),
    ("Engine run (flux map, envelope, losses)", _step_engine),
    ("Report and plot export", _step_reports),
    ("Surface-magnet and double-V runs", _step_new_rotors),
    ("FEMM and DXF export", _step_exports),
    ("Qt window", _step_gui),
]


def run_selftest(out: Callable[[str], None] = print, gui: bool = True) -> int:
    """Run the checks, report each through ``out``; return 0 when all pass, 1 otherwise."""
    _say(out, environment_text())
    failed = 0
    with tempfile.TemporaryDirectory(prefix="fluxpathsim_selftest_") as tmp:
        ctx = {"tmp": tmp}
        for name, fn in STEPS:
            if fn is _step_gui and not gui:
                _say(out, f"  SKIP  {name} (--no-gui)")
                continue
            t0 = time.perf_counter()
            try:
                info = fn(ctx)
                _say(out, f"  PASS  {name} ({time.perf_counter() - t0:.1f} s): {info}")
            except Exception as e:      # report every failure, keep going
                failed += 1
                _say(out, f"  FAIL  {name} ({time.perf_counter() - t0:.1f} s): {type(e).__name__}: {e}")
                for line in traceback.format_exc().rstrip().splitlines():
                    _say(out, "        " + line)
    _say(out, "Self-test passed." if not failed else f"Self-test FAILED: {failed} step(s).")
    return 0 if not failed else 1


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    return run_selftest(gui="--no-gui" not in argv)
