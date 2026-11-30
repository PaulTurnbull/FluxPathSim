"""WP27: launcher, installation self-test, PyInstaller spec (run against stand-ins for PyInstaller's objects, since
PyInstaller cannot be installed here; Paul builds the executable locally), build script and documentation."""

import ast
import glob
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "packaging" / "FluxPathSim.spec"


# ---- launcher ---------------------------------------------------------------------------------------------------

def test_launcher_version_and_help(capsys):
    from fluxpathsim import __version__
    from fluxpathsim_gui import launcher
    assert launcher.main(["fluxpathsim", "--version"]) == 0
    assert capsys.readouterr().out.strip() == f"FluxPathSim {__version__}"
    assert launcher.main(["fluxpathsim", "--help"]) == 0
    out = capsys.readouterr().out
    assert "--self-test" in out and "--version" in out


def test_launcher_does_not_import_qt_for_options():
    code = ("import sys; from fluxpathsim_gui import launcher; launcher.main(['x', '--version']); "
            "print('PySide6' in sys.modules, 'fluxpathsim_gui.app' in sys.modules)")
    out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    assert out.strip().splitlines()[-1] == "False False"


@pytest.mark.slow
def test_module_entry_runs_self_test_without_gui():
    r = subprocess.run([sys.executable, "-m", "fluxpathsim_gui", "--self-test", "--no-gui"], cwd=ROOT,
                       capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.count("PASS") == 7 and "SKIP  Qt window" in r.stdout     # 8 steps since WP39
    assert r.stdout.strip().endswith("Self-test passed.")


# ---- self-test ----------------------------------------------------------------------------------------------------

def test_selftest_reports_failures_and_keeps_going(monkeypatch):
    from fluxpathsim_gui import selftest

    def boom(ctx):
        raise RuntimeError("missing library.json")

    steps = [("Python packages", selftest._step_imports), ("Broken", boom),
             ("Materials library", selftest._step_materials)]
    monkeypatch.setattr(selftest, "STEPS", steps)
    lines = []
    assert selftest.run_selftest(out=lines.append, gui=False) == 1
    text = "\n".join(lines)
    assert "FAIL  Broken" in text and "missing library.json" in text
    assert "PASS  Materials library" in text            # later steps still run
    assert text.rstrip().endswith("Self-test FAILED: 1 step(s).")


def test_selftest_survives_missing_console():
    from fluxpathsim_gui import selftest

    def no_console(text):
        raise AttributeError("'NoneType' object has no attribute 'write'")

    selftest._say(no_console, "hello")                  # windowed executable: printing must not raise


def test_selftest_steps_cover_the_build_risks():
    from fluxpathsim_gui import selftest
    names = [n for n, _ in selftest.STEPS]
    assert names == ["Python packages", "Materials library", "Design templates",
                     "Engine run (flux map, envelope, losses)", "Report and plot export",
                     "Surface-magnet and double-V runs", "FEMM and DXF export", "Qt window"]          # WP39


# ---- PyInstaller spec, executed against stand-ins -----------------------------------------------------------------

class _Recorder:
    calls: list = []

    def __init__(self, *args, **kw):
        self.args, self.kw = args, kw
        self.pure = self.scripts = self.binaries = self.datas = ()       # Analysis outputs
        _Recorder.calls.append((type(self).__name__, args, kw))


def _run_spec(tmp_path, monkeypatch, onefile: bool, platform: str = "win32"):
    classes = {n: type(n, (_Recorder,), {}) for n in ("Analysis", "PYZ", "EXE", "COLLECT", "BUNDLE", "Splash")}
    _Recorder.calls = []
    hooks = types.ModuleType("PyInstaller.utils.hooks")
    hooks.collect_submodules = lambda pkg: [f"{pkg}.fake_submodule"]
    for mod in ("PyInstaller", "PyInstaller.utils"):
        monkeypatch.setitem(sys.modules, mod, types.ModuleType(mod))
    monkeypatch.setitem(sys.modules, "PyInstaller.utils.hooks", hooks)
    monkeypatch.setitem(sys.modules, "PyInstaller.utils.win32", None)    # version resource import fails -> skipped
    monkeypatch.setattr(sys, "platform", platform)
    monkeypatch.setenv("FLUXPATHSIM_ONEFILE", "1" if onefile else "0")
    g = {"__name__": "__main__", "__file__": str(SPEC), "SPECPATH": str(SPEC.parent),
         "DISTPATH": str(tmp_path / "dist"), **classes}
    path_before = list(sys.path)
    try:
        exec(compile(SPEC.read_text(encoding="utf-8"), str(SPEC), "exec"), g)
    finally:
        sys.path[:] = path_before
    return g, _Recorder.calls


def test_spec_is_valid_python():
    ast.parse(SPEC.read_text(encoding="utf-8"))


def test_spec_folder_build(tmp_path, monkeypatch):
    g, calls = _run_spec(tmp_path, monkeypatch, onefile=False)
    kinds = [c[0] for c in calls]
    assert kinds == ["Analysis", "PYZ", "Splash", "EXE", "EXE", "COLLECT"]          # bootloader splash (WP43)
    sp = calls[2]
    assert Path(sp[1][0]).name == "splash.png" and Path(sp[1][0]).is_file() and sp[2]["always_on_top"]
    an = calls[0]
    assert Path(an[1][0][0]).name == "fluxpathsim_main.py" and Path(an[1][0][0]).is_file()
    assert an[2]["pathex"] == [str(ROOT)]
    exes = [c for c in calls if c[0] == "EXE"]
    assert [(e[2]["name"], e[2]["console"]) for e in exes] == [("FluxPathSim", False), ("FluxPathSim-console", True)]
    assert all(e[2]["exclude_binaries"] and e[2]["upx"] is False for e in exes)
    assert all(Path(e[2]["icon"]).is_file() for e in exes)
    assert exes[0][1][2] is g["splash"] and g["splash"] not in exes[1][1]           # the windowed program only
    coll = calls[-1]
    assert coll[2]["name"] == "FluxPathSim" and len(coll[1]) == 5      # two exes, binaries, datas, splash files
    # extras next to the executables
    out = tmp_path / "dist" / "FluxPathSim"
    for f in ("Documentation/USER_GUIDE.md", "Documentation/THEORY_MANUAL.md", "Documentation/INSTALL.md",
              "Documentation/report_ref_v.pdf", "Documentation/S4_rotor_parameters.png",
              "Example designs/ref_v_prius2004.ipm.json", "Example designs/ref_i_oilpump.ipm.json",
              "Documentation/S6_double_v_parameters.png", "Example designs/ref_s_servo.ipm.json",
              "LICENSE.txt", "NOTICE.txt", "THIRD_PARTY_NOTICES.md",          # WP39: license and notices
              "licenses/LGPL-3.0.txt", "licenses/GPL-3.0.txt"):
        assert (out / f).is_file(), f
    from fluxpathsim import __version__
    readme = (out / "README.txt").read_text(encoding="utf-8")
    assert f"FluxPathSim {__version__}" in readme and "{VERSION}" not in readme


def test_spec_onefile_build(tmp_path, monkeypatch):
    g, calls = _run_spec(tmp_path, monkeypatch, onefile=True)
    assert [c[0] for c in calls] == ["Analysis", "PYZ", "Splash", "EXE"]
    exe = calls[-1]
    assert exe[2]["name"] == "FluxPathSim" and exe[2]["console"] is False and len(exe[1]) == 7   # + splash, its files


def test_spec_without_splash(tmp_path, monkeypatch):
    """FLUXPATHSIM_NO_SPLASH=1 builds without the bootloader image (as before WP43)."""
    monkeypatch.setenv("FLUXPATHSIM_NO_SPLASH", "1")
    g, calls = _run_spec(tmp_path, monkeypatch, onefile=False)
    assert [c[0] for c in calls] == ["Analysis", "PYZ", "EXE", "EXE", "COLLECT"] and len(calls[-1][1]) == 4


def test_spec_macos_bundle(tmp_path, monkeypatch):
    g, calls = _run_spec(tmp_path, monkeypatch, onefile=False, platform="darwin")
    assert [c[0] for c in calls] == ["Analysis", "PYZ", "EXE", "EXE", "COLLECT", "BUNDLE"]
    assert calls[-1][2]["name"] == "FluxPathSim.app" and calls[-2][2]["name"] == "FluxPathSim"


def test_spec_data_files_cover_every_package_data_file(tmp_path, monkeypatch):
    """Every non-Python file the packages ship (what pyproject's package-data and git track) is in the spec's
    datas, at the folder the code looks for it in (relative to its module's __file__)."""
    g, calls = _run_spec(tmp_path, monkeypatch, onefile=False)
    datas = calls[0][2]["datas"]
    shipped = {}
    for src, dest in datas:
        matches = glob.glob(src)
        assert matches, f"no file matches {src}"
        for m in matches:
            shipped[Path(dest) / Path(m).name] = m
    tracked = subprocess.run(["git", "ls-files", "fluxpathsim", "fluxpathsim_gui"], cwd=ROOT, capture_output=True,
                             text=True).stdout.split()
    if not tracked:                                     # not a git checkout: fall back to the folders
        tracked = [str(p.relative_to(ROOT)) for pkg in ("fluxpathsim", "fluxpathsim_gui") for p in (ROOT / pkg).rglob("*")
                   if p.is_file() and "__pycache__" not in p.parts]
    data_files = {Path(t) for t in tracked if not t.endswith(".py")}
    data_files |= {p.relative_to(ROOT) for p in (ROOT / "fluxpathsim_gui" / "resources").glob("*.png")}
    missing = sorted(str(f) for f in data_files if f not in shipped)
    assert not missing, f"package data not in the spec: {missing}"
    # the code's own lookups land on those destinations
    from fluxpathsim import materials
    from fluxpathsim_gui.document import TEMPLATE_DIR
    assert materials.BUILTIN_PATH.relative_to(ROOT) in shipped
    assert TEMPLATE_DIR.relative_to(ROOT) / "ref_v_prius2004.ipm.json" in shipped


def test_spec_hidden_imports_and_excludes(tmp_path, monkeypatch):
    g, calls = _run_spec(tmp_path, monkeypatch, onefile=False)
    monkeypatch.undo()                                  # real sys.platform and modules for the imports below
    kw = calls[0][2]
    import importlib
    for mod in [m for m in kw["hiddenimports"] if m.startswith("matplotlib.backends")]:
        if mod.endswith("qtagg"):
            continue                                    # needs PySide6
        importlib.import_module(mod)
    for needed in ("numpy", "scipy", "pydantic", "matplotlib", "PySide6", "fluxpathsim", "fluxpathsim_gui"):
        assert needed not in kw["excludes"]
    assert {"PyQt5", "PyQt6", "tkinter", "pytest", "pyfemm", "benchmarks"} <= set(kw["excludes"])
    # nothing the program imports is excluded
    used = set()
    for py in list((ROOT / "fluxpathsim").rglob("*.py")) + list((ROOT / "fluxpathsim_gui").rglob("*.py")):
        for node in ast.walk(ast.parse(py.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                used |= {a.name for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                used.add(node.module)
    clash = sorted(u for u in used for e in kw["excludes"] if u == e or u.startswith(e + "."))
    assert not clash, clash


def test_entry_script_and_icon():
    src = (ROOT / "packaging" / "fluxpathsim_main.py").read_text(encoding="utf-8")
    assert "from fluxpathsim_gui.launcher import main" in src
    from PIL import Image
    with Image.open(ROOT / "packaging" / "fluxpathsim.ico") as ico:
        assert (256, 256) in ico.info.get("sizes", {ico.size})
    with Image.open(ROOT / "fluxpathsim_gui" / "resources" / "fluxpathsim.png") as png:
        assert png.size == (256, 256)


# ---- build script, project metadata, documentation ---------------------------------------------------------------

def test_build_script():
    raw = (ROOT / "BUILD_EXE.bat").read_bytes()
    assert b"\r\n" in raw and raw.count(b"\n") == raw.count(b"\r\n"), "Windows line endings"
    text = raw.decode("ascii")
    assert r"packaging\FluxPathSim.spec" in text
    assert "--self-test" in text and "FluxPathSim-console.exe" in text
    assert "onefile" in text and "FLUXPATHSIM_ONEFILE=1" in text
    assert "goto :fail" in text and ":fail" in text and ":done" in text
    # cmd strips the first and last quote of a for /f command that starts with one: the call prefix avoids it
    assert re.search(r"for /f .* in \(`call \"%PY%\"", text)
    assert "build_log.txt" in (ROOT / ".gitignore").read_text()


def test_pyproject_entry_point_and_data():
    import tomllib
    cfg = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert cfg["project"]["gui-scripts"]["fluxpathsim"] == "fluxpathsim_gui.launcher:main"
    assert "resources/*.png" in cfg["tool"]["setuptools"]["package-data"]["fluxpathsim_gui"]
    assert any(d.startswith("pyinstaller") for d in cfg["project"]["optional-dependencies"]["build"])
    from fluxpathsim import __version__
    assert cfg["project"]["version"] == __version__     # one version everywhere (BUILD.md section 7)


@pytest.mark.parametrize("name, needles", [
    ("USER_GUIDE.md", ["## 3. A first run in five minutes", "## 5. Entering a design", "### 7.2 Design checks",
                       "## 11. Scripting", "## 12. Accuracy in brief", "S4_rotor_parameters.png"]),
    ("THEORY_MANUAL.md", ["## 4. The magnetic equivalent circuit", "## 5. Nonlinear solution",
                          "## 9. Verification, validation and known limits", "### 9.4 Known limits",
                          "Alpha accuracy statement", "WP26"]),
    ("BUILD.md", ["BUILD_EXE.bat", "FluxPathSim-console.exe --self-test", "## 8. Troubleshooting",
                  "FLUXPATHSIM_NO_VERSIONINFO", "## 7. Version number"]),
])
def test_documentation_present(name, needles):
    text = (ROOT / "docs" / name).read_text(encoding="utf-8")
    for n in needles:
        assert n in text, f"{name}: {n}"
    for link in re.findall(r"\]\(([^)#:]+)\)", text):         # relative links resolve
        assert (ROOT / "docs" / link).exists(), f"{name}: broken link {link}"


def test_selftest_gui_step(monkeypatch, tmp_path):
    """The Qt step builds the main window with throw-away settings (real Qt offscreen where PySide6 is installed,
    the permissive stand-in otherwise) and never touches the user's settings file."""
    from fluxpathsim_gui import prefs as P
    from fluxpathsim_gui import selftest
    try:
        import PySide6  # noqa: F401
        monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    except ImportError:
        from tests import _fake_qt
        _fake_qt.install(monkeypatch)
        import matplotlib
        monkeypatch.setattr(matplotlib, "use", lambda *a, **k: None)
        monkeypatch.delitem(sys.modules, "fluxpathsim_gui.app", raising=False)
    user_settings = tmp_path / "user" / "settings.json"
    monkeypatch.setattr(P, "config_dir", lambda: user_settings.parent)
    info = selftest._step_gui({"tmp": str(tmp_path)})
    assert "built (not shown)" in info
    assert not user_settings.exists()
    sys.modules.pop("fluxpathsim_gui.app", None)
