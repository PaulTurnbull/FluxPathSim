# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller build specification for FluxPathSim (WP27).

Normally run by BUILD_EXE.bat in the code folder (step-by-step guide: docs/BUILD.md). By hand, from the code
folder with the virtual environment active:

    python -m PyInstaller --noconfirm --clean packaging/FluxPathSim.spec

Default output: one folder, ``dist/FluxPathSim/``, holding
    FluxPathSim.exe            the program (no console window)
    FluxPathSim-console.exe    the same program with a console: error messages stay visible; ``--self-test`` prints here
    _internal/             Python, the packages and the data files, shared by both executables
    Example designs/, Documentation/, README.txt
Zip the folder to hand it on; the user unzips it anywhere and double-clicks FluxPathSim.exe. No Python needed.

Set the environment variable FLUXPATHSIM_ONEFILE=1 for a single self-contained ``dist/FluxPathSim.exe`` instead (windowed
only). It unpacks itself to a temporary folder on every start, so it starts several seconds slower and is more often
flagged by antivirus programs; the folder build is recommended (DECISIONS.md D91).

Windows is the tested platform. The macOS branch (an .app bundle) and the Linux branch follow PyInstaller's
documented patterns but have not been built (no Mac in the project).
"""

import os
import re
import shutil
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_submodules

SPEC_DIR = Path(SPECPATH).resolve()                       # noqa: F821 (SPECPATH is defined by PyInstaller)
ROOT = SPEC_DIR.parent                                    # the code folder
sys.path.insert(0, str(ROOT))                             # analyse the source tree, not an editable-install finder

VERSION = re.search(r'__version__\s*=\s*"([^"]+)"', (ROOT / "fluxpathsim" / "__init__.py").read_text()).group(1)
ONEFILE = os.environ.get("FLUXPATHSIM_ONEFILE", "").strip() == "1"
APP = "FluxPathSim"
ICON = SPEC_DIR / "fluxpathsim.ico"

# ---- data files read at run time (paths relative to each module's __file__) ------------------------------------
datas = [
    (str(ROOT / "fluxpathsim" / "materials" / "library.json"), "fluxpathsim/materials"),
    (str(ROOT / "fluxpathsim_gui" / "templates" / "*.ipm.json"), "fluxpathsim_gui/templates"),
    (str(ROOT / "fluxpathsim_gui" / "resources" / "*.png"), "fluxpathsim_gui/resources"),
]

# ---- modules ------------------------------------------------------------------------------------------------------
hiddenimports = (
    collect_submodules("fluxpathsim")                         # registries (rotor topologies, machine types) and lazy imports
    + collect_submodules("fluxpathsim_gui")
    + [
        "matplotlib.backends.backend_qtagg",              # plots in the window
        "matplotlib.backends.backend_agg",                # PDF report and plot export
        "matplotlib.backends.backend_pdf",
        "matplotlib.backends.backend_svg",
    ]
)

excludes = [
    # other Qt bindings matplotlib would try; only PySide6 is used
    "PyQt5", "PyQt6", "PySide2",
    # Qt modules the program does not use (large)
    "PySide6.QtWebEngineCore", "PySide6.QtWebEngineWidgets", "PySide6.QtWebEngineQuick", "PySide6.QtQuick",
    "PySide6.QtQuick3D", "PySide6.QtQml", "PySide6.Qt3DCore", "PySide6.Qt3DRender", "PySide6.QtMultimedia",
    "PySide6.QtCharts", "PySide6.QtDataVisualization", "PySide6.QtGraphs", "PySide6.QtDesigner",
    # development and validation tools (FEMM, tests), never imported by the program
    "tkinter", "_tkinter", "matplotlib.backends.backend_tkagg", "matplotlib.backends._backend_tk",
    "matplotlib.backends.backend_webagg", "IPython", "jupyter", "notebook", "pytest", "_pytest",
    "femm", "pyfemm", "win32com", "pythoncom", "pywintypes", "benchmarks", "tests", "examples",
]

a = Analysis(                                             # noqa: F821 (PyInstaller spec globals)
    [str(SPEC_DIR / "fluxpathsim_main.py")],
    pathex=[str(ROOT)],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={"matplotlib": {"backends": ["QtAgg", "Agg", "PDF", "SVG"]}},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,                                           # keep docstrings and asserts (pydantic reads annotations)
)
pyz = PYZ(a.pure)                                         # noqa: F821

# ---- Windows file properties (Explorer > Properties > Details) ---------------------------------------------------
version_info = None
if sys.platform == "win32" and os.environ.get("FLUXPATHSIM_NO_VERSIONINFO", "").strip() != "1":
    try:
        from PyInstaller.utils.win32.versioninfo import (FixedFileInfo, StringFileInfo, StringStruct, StringTable,
                                                         VarFileInfo, VarStruct, VSVersionInfo)
        nums = tuple((list(int(x) for x in re.findall(r"\d+", VERSION)) + [0, 0, 0, 0])[:4])
        version_info = VSVersionInfo(
            ffi=FixedFileInfo(filevers=nums, prodvers=nums),
            kids=[StringFileInfo([StringTable("040904B0", [
                StringStruct("CompanyName", "Paul Turnbull"),
                StringStruct("FileDescription", "FluxPathSim: IPMSM design aid (magnetic equivalent circuit)"),
                StringStruct("FileVersion", VERSION),
                StringStruct("InternalName", APP),
                StringStruct("OriginalFilename", f"{APP}.exe"),
                StringStruct("ProductName", APP),
                StringStruct("ProductVersion", VERSION)])]),
                  VarFileInfo([VarStruct("Translation", [1033, 1200])])])
    except Exception as e:                                # file properties are cosmetic: never fail the build on them
        print(f"FluxPathSim spec: no version resource ({e})")
        version_info = None

icon = str(ICON) if ICON.is_file() and sys.platform == "win32" else None
common = dict(bootloader_ignore_signals=False, strip=False, upx=False,   # UPX breaks Qt DLLs and upsets antivirus
              disable_windowed_traceback=False, argv_emulation=False, target_arch=None,
              codesign_identity=None, entitlements_file=None, icon=icon, version=version_info)

# ---- start-up image before Python starts (WP43, reviewer issue 1): PyInstaller's bootloader splash, Windows only
# (not supported on macOS), on the windowed program; the Qt splash replaces it (fluxpathsim_gui/splash.py). Skipped
# with FLUXPATHSIM_NO_SPLASH=1, and never allowed to fail the build (it needs Tcl/Tk in the building Python).
SPLASH_PNG = SPEC_DIR / "splash.png"
splash = None
if sys.platform == "win32" and SPLASH_PNG.is_file() and os.environ.get("FLUXPATHSIM_NO_SPLASH", "").strip() != "1":
    try:
        splash = Splash(str(SPLASH_PNG), binaries=a.binaries, datas=a.datas,   # noqa: F821
                        text_pos=None, minify_script=True, always_on_top=True)
    except Exception as e:
        print(f"FluxPathSim spec: no bootloader splash ({e}); the Qt splash still shows")
        splash = None
splash_exe = [splash] if splash is not None else []
splash_bin = [splash.binaries] if splash is not None else []

if ONEFILE:
    exe = EXE(pyz, a.scripts, *splash_exe, *splash_bin, a.binaries, a.datas, [],    # noqa: F821
              name=APP, debug=False, console=False, runtime_tmpdir=None, **common)
else:
    exe_gui = EXE(pyz, a.scripts, *splash_exe, [], exclude_binaries=True,     # noqa: F821
                  name=APP, debug=False, console=False, **common)
    exe_con = EXE(pyz, a.scripts, [], exclude_binaries=True,     # noqa: F821
                  name=f"{APP}-console", debug=False, console=True, **common)
    if sys.platform == "darwin":                          # untested: an .app bundle around the windowed program
        coll = COLLECT(exe_gui, a.binaries, a.datas, strip=False, upx=False, name=APP)   # noqa: F821
        app = BUNDLE(coll, name=f"{APP}.app", icon=None,  # noqa: F821
                     bundle_identifier="com.fluxpathsim.app",
                     info_plist={"CFBundleShortVersionString": VERSION, "NSHighResolutionCapable": True})
    else:
        coll = COLLECT(exe_gui, exe_con, a.binaries, a.datas, *splash_bin,   # noqa: F821
                       strip=False, upx=False, name=APP)

        # ---- extras next to the executables: documentation, example designs, a short README -------------------
        out = Path(DISTPATH) / APP                        # noqa: F821 (DISTPATH is defined by PyInstaller)
        docs = out / "Documentation"
        docs.mkdir(parents=True, exist_ok=True)
        for name in ("USER_GUIDE.md", "THEORY_MANUAL.md", "INSTALL.md"):
            src = ROOT / "docs" / name
            if src.is_file():
                shutil.copy2(src, docs / name)
        for name in ("report_ref_v.pdf", "report_ref_i.pdf",      # sample reports
                     "S4_rotor_parameters.png", "S5_bar_slot_parameters.png",
                     "S6_double_v_parameters.png"):                # input sketches shown in the user guide
            src = ROOT / "docs" / name
            if src.is_file():
                shutil.copy2(src, docs / name)
        examples = out / "Example designs"
        examples.mkdir(exist_ok=True)
        for src in sorted((ROOT / "fluxpathsim_gui" / "templates").glob("*.ipm.json")):
            shutil.copy2(src, examples / src.name)
        # license, attribution and third-party notices (Apache-2.0; Qt / PySide6 are LGPL-3.0: WP39)
        for name in ("LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md"):
            src = ROOT / name
            if src.is_file():
                shutil.copy2(src, out / (name + ".txt" if "." not in name else name))
        lic = out / "licenses"
        lic.mkdir(exist_ok=True)
        for src in sorted((SPEC_DIR / "licenses").glob("*.txt")):
            shutil.copy2(src, lic / src.name)
        readme = SPEC_DIR / "README_dist.txt"
        if readme.is_file():
            (out / "README.txt").write_text(readme.read_text(encoding="utf-8").replace("{VERSION}", VERSION),
                                            encoding="utf-8")
