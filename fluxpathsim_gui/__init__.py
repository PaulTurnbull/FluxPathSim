"""Desktop application for fluxpathsim. Contains no physics code.

WP21 (this layer) is the Qt-free view-model: everything the window shows and does, testable without Qt.

* :mod:`fluxpathsim_gui.forms` — input tabs and field specs built from the model's metadata.
* :mod:`fluxpathsim_gui.units` — display units (mm or inch for lengths).
* :mod:`fluxpathsim_gui.document` — the edited design: text entry, two-level validation, derived values, overrides,
  templates, open / save.
* :mod:`fluxpathsim_gui.run` — run settings and the run state machine (worker-thread jobs, cancel, stale results).
* :mod:`fluxpathsim_gui.viewmodel` — :class:`MainViewModel`, the main window's state and actions, with events.

WP22-WP24 add the PySide6 window on top (``pip install -e .[gui]``).

The names below are imported on first use (WP43): importing the package, as the launcher does, loads nothing heavy,
so the start-up splash appears before the engine and Matplotlib are imported.
"""

__all__ = ["MainViewModel", "DesignDocument", "DocumentError", "RunSettings", "RunState"]
_HOME = {"MainViewModel": "viewmodel", "DesignDocument": "document", "DocumentError": "document",
         "RunSettings": "run", "RunState": "run"}


def __getattr__(name):
    if name in _HOME:
        import importlib
        return getattr(importlib.import_module(f"{__name__}.{_HOME[name]}"), name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__():
    return sorted(list(globals()) + __all__)
