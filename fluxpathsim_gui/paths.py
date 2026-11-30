"""The user's settings folder (Qt-free, no engine imports, so the start-up splash can use it; WP43)."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _config_dir(win: str, mac: str, other: str) -> Path:
    if sys.platform.startswith("win"):
        return Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) / win
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / mac
    return Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / other


def config_dir() -> Path:
    env = os.environ.get("FLUXPATHSIM_CONFIG_DIR")
    if env:
        return Path(env)
    return _config_dir("FluxPathSim", "FluxPathSim", "fluxpathsim")
