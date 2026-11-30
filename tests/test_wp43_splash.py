"""WP43 (reviewer issue 1): a splash at launch, shown before the engine, Matplotlib and the window's panes are
imported; closed when the window shows or before a start-up error; ``--startup-timing`` writes each stage's time.
Real Qt is not available here: the Qt calls run on the fake Qt, the order is checked in a subprocess."""

import json
import subprocess
import sys
import types
from pathlib import Path

import pytest

from fluxpathsim_gui import splash as S

ROOT = Path(__file__).resolve().parents[1]
HEAVY = ("matplotlib", "numpy", "scipy", "pydantic", "fluxpathsim.api", "fluxpathsim.mec", "fluxpathsim_gui.app",
         "fluxpathsim_gui.viewmodel")


def test_splash_appears_before_anything_heavy_is_imported():
    code = f"""
import json, sys
sys.path.insert(0, {str(ROOT)!r})
from _pytest.monkeypatch import MonkeyPatch
from tests import _fake_qt
_fake_qt.install(MonkeyPatch())
from fluxpathsim_gui import splash as S, launcher
def show(argv):
    print(json.dumps([m for m in {HEAVY!r} if m in sys.modules]))
    raise SystemExit(0)
S.show = show
launcher.main(["fluxpathsim"])
"""
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout.strip().splitlines()[-1]) == []


def test_package_import_is_light_and_names_still_resolve():
    code = (f"import sys; sys.path.insert(0, {str(ROOT)!r}); import fluxpathsim_gui, fluxpathsim_gui.launcher; "
            "heavy = [m for m in ('numpy', 'fluxpathsim.api', 'fluxpathsim_gui.viewmodel') if m in sys.modules]; "
            "from fluxpathsim_gui import MainViewModel, RunSettings; print(heavy, MainViewModel.__name__)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=120)
    assert out.stdout.strip() == "[] MainViewModel", out.stderr
    import fluxpathsim_gui
    with pytest.raises(AttributeError):
        fluxpathsim_gui.NoSuchName


def test_no_splash_for_self_test_version_help():
    assert S.wanted(["design.ipm.json"]) and S.wanted([])
    for a in ("--self-test", "--version", "--help", "-h"):
        assert not S.wanted([a])


def test_startup_timing(tmp_path):
    t = S.StartupTimer(enabled=False)
    t.mark("a")
    assert t.write(tmp_path) is None and not (tmp_path / S.TIMING_FILE).exists()
    t = S.StartupTimer(enabled=True, t0=S.T0)
    for st in ("launcher started", "Qt loaded, splash shown", "window shown"):
        t.mark(st)
    p = t.write(tmp_path)
    text = p.read_text(encoding="utf-8")
    assert p.name == S.TIMING_FILE and "window shown" in text and "FluxPathSim" in text
    times = [s for _, s in t.stages]
    assert times == sorted(times) and times[0] >= 0


def test_first_start(tmp_path):
    assert S.first_start(tmp_path)
    (tmp_path / "settings.json").write_text("{}")
    assert not S.first_start(tmp_path)


def test_bootloader_splash_is_closed_when_present(monkeypatch):
    assert S.bootloader_splash_close() is False                     # running from source: no pyi_splash
    state = {"alive": True}
    fake = types.ModuleType("pyi_splash")
    fake.is_alive = lambda: state["alive"]
    fake.close = lambda: state.update(alive=False)
    monkeypatch.setitem(sys.modules, "pyi_splash", fake)
    assert S.bootloader_splash_close() is True and state["alive"] is False
    assert S.bootloader_splash_close() is False                     # already closed


class _Splash:
    def __init__(self):
        self.finished = self.closed = None
        self.messages = []

    def finish(self, w):
        self.finished = w

    def close(self):
        self.closed = True

    def showMessage(self, text, *a):
        self.messages.append(text)


@pytest.fixture
def app_module(monkeypatch, tmp_path):
    from tests import _fake_qt
    _fake_qt.install(monkeypatch)
    monkeypatch.setenv("FLUXPATHSIM_CONFIG_DIR", str(tmp_path))
    for m in [m for m in sys.modules if m.startswith("fluxpathsim_gui.qt_") or m == "fluxpathsim_gui.app"]:
        sys.modules.pop(m, None)
    import importlib
    yield importlib.import_module("fluxpathsim_gui.app")
    for m in [m for m in sys.modules if m.startswith("fluxpathsim_gui.qt_") or m == "fluxpathsim_gui.app"]:
        sys.modules.pop(m, None)


def test_splash_finishes_on_the_window_and_timing_is_written(app_module, tmp_path):
    sp, timer = _Splash(), S.StartupTimer(enabled=True)
    app_module.main(["fluxpathsim"], splash=sp, timer=timer)
    assert sp.finished is not None and sp.closed is None
    assert [s for s, _ in timer.stages][-1] == "window shown"
    assert (tmp_path / S.TIMING_FILE).is_file()


def test_splash_closes_before_a_start_up_error(app_module, monkeypatch):
    sp = _Splash()

    def boom(*a, **k):
        raise RuntimeError("window failed")
    monkeypatch.setattr(app_module, "MainWindow", boom)
    with pytest.raises(RuntimeError):
        app_module.main(["fluxpathsim"], splash=sp)
    assert sp.closed and sp.finished is None


def test_launcher_closes_the_splash_if_an_import_fails(monkeypatch):
    from fluxpathsim_gui import launcher
    sp = _Splash()
    monkeypatch.setattr(S, "show", lambda argv: (None, sp))
    monkeypatch.setattr(S, "message", lambda splash, stage: None)
    real_import = __builtins__["__import__"] if isinstance(__builtins__, dict) else __builtins__.__import__

    def imp(name, *a, **k):
        if name == "fluxpathsim_gui.app":
            raise ImportError("broken install")
        return real_import(name, *a, **k)
    monkeypatch.setattr("builtins.__import__", imp)
    with pytest.raises(ImportError):
        launcher.start_gui(["fluxpathsim"])
    assert sp.closed
