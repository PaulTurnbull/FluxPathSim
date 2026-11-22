"""``python -m fluxpathsim_gui [design.ipm.json]`` starts the desktop application (``--self-test``, ``--version``:
see :mod:`fluxpathsim_gui.launcher`)."""

import sys

from fluxpathsim_gui.launcher import main

sys.exit(main())
