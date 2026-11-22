"""User preferences, kept between sessions (WP22; Paul at WP21 review: run settings are user preferences, not part
of the design file).

Stored as JSON in the user's settings folder: ``%APPDATA%\\FluxPathSim\\settings.json`` on Windows,
``~/Library/Application Support/FluxPathSim`` on macOS, ``~/.config/fluxpathsim`` elsewhere. ``FLUXPATHSIM_CONFIG_DIR`` overrides
the folder (tests). A missing or damaged file gives the defaults; unknown keys are ignored. Qt-free.
"""

from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Optional

from .run import GRID_CHOICES, N_THETA_CHOICES, RunSettings
from .units import LENGTH_SYSTEMS

MAX_RECENT = 8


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


def legacy_config_dir() -> Path:
    """The settings folder used before the program was renamed from IPM-MEC (D131)."""
    return _config_dir("IPM-MEC", "IPM-MEC", "ipm-mec")


def migrate_legacy_settings(new: Optional[Path] = None, old: Optional[Path] = None) -> bool:
    """Copy settings.json from the IPM-MEC folder the first time FluxPathSim starts (D131): recent files, units and
    run settings carry over. Does nothing once the new file exists or when there is no old one."""
    new = new or config_dir()
    old = old or legacy_config_dir()
    src, dst = old / "settings.json", new / "settings.json"
    if dst.exists() or not src.is_file():
        return False
    try:
        new.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(src.read_bytes())
        return True
    except OSError:
        return False


@dataclass
class Preferences:
    length_unit: str = "mm"
    run: RunSettings = field(default_factory=RunSettings)
    recent_files: list = field(default_factory=list)
    last_dir: str = ""
    window_geometry: str = ""          # Qt saveGeometry() as base64
    window_state: str = ""             # Qt saveState() as base64
    splitter_sizes: list = field(default_factory=list)
    geometry_view: str = "pole"

    # ---- recent files ------------------------------------------------------------------------------------
    def add_recent(self, path) -> None:
        p = str(Path(path))
        self.recent_files = [p] + [r for r in self.recent_files if r != p]
        del self.recent_files[MAX_RECENT:]
        self.last_dir = str(Path(path).parent)

    def existing_recent(self) -> list[str]:
        return [r for r in self.recent_files if Path(r).exists()]

    # ---- persistence -------------------------------------------------------------------------------------
    def to_dict(self) -> dict:
        d = asdict(self)
        d["run"] = asdict(self.run)
        return d

    @classmethod
    def from_dict(cls, d: dict) -> "Preferences":
        p = cls()
        if not isinstance(d, dict):
            return p
        if d.get("length_unit") in LENGTH_SYSTEMS:
            p.length_unit = d["length_unit"]
        r = d.get("run")
        if isinstance(r, dict):
            rs = RunSettings()
            g = r.get("grid_points")
            n = r.get("n_theta")
            e = r.get("efficiency_map")
            b = r.get("back_emf_rpm")
            sm = r.get("spm_small_map")
            p.run = RunSettings(grid_points=g if g in GRID_CHOICES else rs.grid_points,
                                n_theta=n if n in N_THETA_CHOICES else rs.n_theta,
                                efficiency_map=e if isinstance(e, bool) else rs.efficiency_map,
                                back_emf_rpm=float(b) if isinstance(b, (int, float)) and b > 0 else rs.back_emf_rpm,
                                spm_small_map=sm if isinstance(sm, bool) else rs.spm_small_map)
        if isinstance(d.get("recent_files"), list):
            p.recent_files = [str(x) for x in d["recent_files"] if isinstance(x, str)][:MAX_RECENT]
        for k in ("last_dir", "window_geometry", "window_state"):
            if isinstance(d.get(k), str):
                setattr(p, k, d[k])
        if isinstance(d.get("splitter_sizes"), list) and all(isinstance(x, int) for x in d["splitter_sizes"]):
            p.splitter_sizes = list(d["splitter_sizes"])
        if d.get("geometry_view") in ("pole", "sector", "full"):
            p.geometry_view = d["geometry_view"]
        return p


def load(path: Optional[Path] = None) -> Preferences:
    if path is None and not os.environ.get("FLUXPATHSIM_CONFIG_DIR"):
        migrate_legacy_settings()
    path = path or config_dir() / "settings.json"
    try:
        return Preferences.from_dict(json.loads(Path(path).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return Preferences()


def save(prefs: Preferences, path: Optional[Path] = None) -> Optional[Path]:
    """Write the preferences; returns the path, or None if the folder is not writable (never raises)."""
    path = Path(path or config_dir() / "settings.json")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(prefs.to_dict(), indent=2), encoding="utf-8")
        tmp.replace(path)
        return path
    except OSError:
        return None
