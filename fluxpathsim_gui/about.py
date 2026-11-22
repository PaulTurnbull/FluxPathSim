"""Application name and version text (Qt-free)."""

from __future__ import annotations

import platform

APP_TITLE = "FluxPathSim"
WEBSITE = "https://fluxpathsim.com"


def version_text() -> str:
    from fluxpathsim import __version__
    return (f"<b>{APP_TITLE}</b> {__version__}<br>"
            "Permanent-magnet motor design aid: nonlinear magnetic equivalent circuit for torque, power and "
            "efficiency.<br>"
            f'<a href="{WEBSITE}">fluxpathsim.com</a> · Apache License 2.0<br><br>'
            "Mesh (loop-flux) nonlinear MEC solver on the advice of Roy Schultz (see README).<br>"
            f"Python {platform.python_version()}")
