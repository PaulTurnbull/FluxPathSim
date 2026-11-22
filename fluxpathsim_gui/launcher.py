"""Program entry point for ``python -m fluxpathsim_gui``, the ``fluxpathsim`` script and the PyInstaller executables (WP27).

    fluxpathsim [design.ipm.json]       open the window (optionally on a design file)
    fluxpathsim --self-test [--no-gui]  check the installation and exit (see ``selftest.py``)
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
    from fluxpathsim_gui.app import main as app_main
    return app_main(argv)


if __name__ == "__main__":
    sys.exit(main())
