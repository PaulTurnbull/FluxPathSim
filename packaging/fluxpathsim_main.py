"""PyInstaller entry script (WP27). Kept outside the package so the analysis does not put ``fluxpathsim_gui/`` itself on
the module search path (its modules have short names such as ``run`` and ``units``)."""

import sys

from fluxpathsim_gui.launcher import main

if __name__ == "__main__":
    sys.exit(main())
