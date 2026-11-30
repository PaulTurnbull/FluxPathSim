"""Start-up splash and timing (WP43, reviewer issue 1: for 8-10 s after launch nothing appeared, so a new user could
think something was wrong).

The launcher imports only this module and PySide6.QtWidgets, creates the QApplication and shows the splash before
the engine, Matplotlib and the window's panes are imported; the splash's status line follows the start-up stages and
the splash closes when the window shows (or before any start-up error). The Windows executable also shows an image
from PyInstaller's bootloader before Python starts; it is closed here when the Qt splash takes over.

``--startup-timing`` writes the time of each stage to ``startup_timing.txt`` in the settings folder (and prints it
when there is a console). Nothing here imports the engine; Qt is imported only inside the functions that need it.
"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Optional

T0 = time.perf_counter()                 # as early as Python code runs: the launcher imports this module first

#: status lines shown on the splash, by stage
MESSAGES = {
    "start": "Starting...",
    "plotting": "Loading the plotting library...",
    "engine": "Loading the magnetic-circuit engine...",
    "window": "Building the window...",
    "design": "Opening the design...",
}
FIRST_START_NOTE = ("The first start after installing can take longer\n"
                    "while Windows checks the new files.")
TIMING_FILE = "startup_timing.txt"
TIMING_FLAG = "--startup-timing"
NO_SPLASH_FLAGS = ("--self-test", "--version", "--help", "-h")
SIZE = (480, 270)


def wanted(args) -> bool:
    """Whether to show a splash for these command-line arguments (not for the self-test, --version, --help)."""
    return not any(a in NO_SPLASH_FLAGS for a in args)


class StartupTimer:
    """Seconds since the launcher started, per stage; written to the settings folder with ``--startup-timing``."""

    def __init__(self, enabled: bool = False, t0: float = T0):
        self.enabled, self.t0 = bool(enabled), t0
        self.stages: list[tuple[str, float]] = []

    def mark(self, stage: str) -> float:
        t = time.perf_counter() - self.t0
        self.stages.append((stage, t))
        return t

    def text(self) -> str:
        from fluxpathsim import __version__
        lines = [f"FluxPathSim {__version__} start-up (seconds since Python started the launcher; the time before "
                 "that, unpacking and starting Python, is not included)"]
        prev = 0.0
        for stage, t in self.stages:
            lines.append(f"{t:8.3f}  (+{t - prev:6.3f})  {stage}")
            prev = t
        return "\n".join(lines) + "\n"

    def write(self, folder: Optional[Path] = None) -> Optional[Path]:
        """Write the timings (only when enabled); returns the file, or None. Never raises."""
        if not self.enabled:
            return None
        try:
            if folder is None:
                from .paths import config_dir
                folder = config_dir()
            folder = Path(folder)
            folder.mkdir(parents=True, exist_ok=True)
            p = folder / TIMING_FILE
            p.write_text(self.text(), encoding="utf-8")
            try:
                print(self.text(), end="")
                print(f"Written to {p}")
            except (OSError, AttributeError, ValueError):      # windowed executable: no console
                pass
            return p
        except OSError:
            return None


def first_start(folder: Optional[Path] = None) -> bool:
    """True when no settings file exists yet (first start after installing)."""
    try:
        if folder is None:
            from .paths import config_dir
            folder = config_dir()
        return not (Path(folder) / "settings.json").is_file()
    except OSError:
        return False


# ---- PyInstaller bootloader splash (Windows executable) -----------------------------------------------------------
def bootloader_splash_close() -> bool:
    """Close PyInstaller's bootloader splash if this is the executable and it is showing; True if closed."""
    try:
        import pyi_splash                                  # only present in a PyInstaller build with a Splash
    except ImportError:
        return False
    try:
        if pyi_splash.is_alive():
            pyi_splash.close()
            return True
    except (RuntimeError, ConnectionError, OSError):
        pass
    return False


# ---- Qt splash ------------------------------------------------------------------------------------------------
def _pixmap(QtCore, QtGui, note: bool):
    from fluxpathsim import __version__
    W, H = SIZE
    pm = QtGui.QPixmap(W, H)
    pm.fill(QtGui.QColor("#fbfaf7"))
    p = QtGui.QPainter(pm)
    try:
        p.setRenderHint(QtGui.QPainter.RenderHint.Antialiasing)
        p.setPen(QtGui.QColor("#d8d5cd"))
        p.drawRect(0, 0, W - 1, H - 1)
        icon = QtGui.QPixmap(str(Path(__file__).with_name("resources") / "fluxpathsim.png"))
        if not icon.isNull():
            p.drawPixmap(28, 30, icon.scaled(104, 104, QtCore.Qt.AspectRatioMode.KeepAspectRatio,
                                             QtCore.Qt.TransformationMode.SmoothTransformation))
        f = QtGui.QFont()
        f.setPointSize(22)
        f.setBold(True)
        p.setFont(f)
        p.setPen(QtGui.QColor("#1f1f1e"))
        p.drawText(152, 72, "FluxPathSim")
        f.setPointSize(10)
        f.setBold(False)
        p.setFont(f)
        p.setPen(QtGui.QColor("#4a4a48"))
        p.drawText(154, 98, f"Version {__version__}")
        p.drawText(154, 120, "Permanent-magnet motor design aid")
        p.drawText(154, 140, "fluxpathsim.com")
        if note:
            f.setPointSize(9)
            p.setFont(f)
            p.setPen(QtGui.QColor("#6b6b6b"))
            p.drawText(QtCore.QRect(28, 168, W - 56, 40), int(QtCore.Qt.AlignmentFlag.AlignLeft), FIRST_START_NOTE)
    finally:
        p.end()
    return pm


def show(argv) -> tuple:
    """Create the QApplication and show the splash. Returns (app, splash); splash is None if it could not be shown
    (the program then starts without it)."""
    from PySide6 import QtCore, QtGui, QtWidgets

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication(list(argv))
    splash = None
    try:
        splash = QtWidgets.QSplashScreen(_pixmap(QtCore, QtGui, first_start()))
        splash.show()
        message(splash, "start")
    except Exception:                                     # cosmetic: never stop the program over the splash
        splash = None
    bootloader_splash_close()                             # the Qt splash takes over from the executable's image
    return app, splash


def message(splash, stage: str) -> None:
    """Show a stage's status line on the splash and let it repaint."""
    if splash is None:
        return
    try:
        from PySide6 import QtCore, QtGui, QtWidgets
        splash.showMessage("  " + MESSAGES.get(stage, stage),
                           int(QtCore.Qt.AlignmentFlag.AlignBottom | QtCore.Qt.AlignmentFlag.AlignLeft),
                           QtGui.QColor("#1f6f4a"))
        QtWidgets.QApplication.processEvents()
    except Exception:
        pass


def close(splash, window=None) -> None:
    """Close the splash: when ``window`` shows, or at once (before an error dialog)."""
    bootloader_splash_close()
    if splash is None:
        return
    try:
        if window is not None:
            splash.finish(window)
        else:
            splash.close()
    except Exception:
        pass
