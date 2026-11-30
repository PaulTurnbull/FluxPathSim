"""Program entry point for ``python -m fluxpathsim_gui``, the ``fluxpathsim`` script and the PyInstaller executables (WP27).

    fluxpathsim [design.ipm.json]       open the window (optionally on a design file)
    fluxpathsim --self-test [--no-gui]  check the installation and exit (see ``selftest.py``)
    fluxpathsim --startup-timing        also write the time of each start-up stage to startup_timing.txt
    fluxpathsim --version               print the version and exit

The options are handled before PySide6 is imported, so ``--version`` and ``--self-test --no-gui`` work without Qt.
"""

from __future__ import annotations

import multiprocessing
import sys

USAGE = __doc__.split("\n\n")[1]


def main(argv=None) -> int:
    multiprocessing.freeze_support()          # harmless when not frozen; needed if a library ever starts a process
    argv = list(sys.argv if argv is None else argv)
    args = argv[1:]
    if "--version" in args:
        from fluxpathsim import __version__
        print(f"FluxPathSim {__version__}")
        return 0
    if "--help" in args or "-h" in args:
        print(USAGE)
        return 0
    if "--self-test" in args:
        from fluxpathsim_gui.selftest import main as selftest_main
        return selftest_main(args)
    return start_gui(argv)


def start_gui(argv) -> int:
    """Splash first, then the heavy imports and the window (WP43, reviewer issue 1)."""
    import os

    from fluxpathsim_gui import splash as S

    os.environ.setdefault("QT_API", "pyside6")          # Matplotlib on PySide6 even if PyQt is installed (as app.py)
    timer = S.StartupTimer(enabled=S.TIMING_FLAG in argv[1:])
    timer.mark("launcher started")
    argv = [a for a in argv if a != S.TIMING_FLAG]
    app, splash = S.show(argv)
    timer.mark("Qt loaded, splash shown")
    try:
        S.message(splash, "plotting")
        import matplotlib
        matplotlib.use("QtAgg")
        timer.mark("plotting library loaded")
        S.message(splash, "engine")
        import fluxpathsim.api                                 # noqa: F401 (the engine, before the window needs it:
        import fluxpathsim.model                               # noqa: F401  the api imports lazily, so load the model,
        import fluxpathsim.performance                         # noqa: F401  flux maps and performance here, and the
        import fluxpathsim.fluxmap                             # noqa: F401  timing shows where the time goes)
        timer.mark("engine loaded")
        S.message(splash, "window")
        from fluxpathsim_gui.app import main as app_main
        timer.mark("window code loaded")
    except BaseException:
        S.close(splash)
        raise
    return app_main(argv, splash=splash, timer=timer)


if __name__ == "__main__":
    sys.exit(main())
