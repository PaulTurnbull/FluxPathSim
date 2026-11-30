# Building the FluxPathSim executable (Windows)

This page turns the code folder into a program that runs on any 64-bit Windows 10 or 11 PC **without Python**:
a folder with `FluxPathSim.exe` in it, zipped to hand on. It uses [PyInstaller](https://pyinstaller.org), which
copies Python, the libraries and the program's data files next to a small launcher.

The build runs on a Windows PC (PyInstaller builds for the system it runs on). Everything it
needs is in the source folder (`BUILD_EXE.bat`, `packaging/`).

| | |
|---|---|
| Time | 5-10 minutes (about 2 of them downloading PyInstaller the first time) |
| Disk | about 2 GB free while building (the `build` and `dist` folders); the finished program folder is a few hundred MB, the zip roughly half that |
| Needs | `SETUP.bat` already run once (the `.venv` folder exists and the program starts from `FluxPathSim.bat`); internet for the first build |
| Result | `dist\FluxPathSim\FluxPathSim.exe` and `dist\FluxPathSim-<version>-win64.zip` |

---

## 1. The quick way

1. Close the program if it is running (Windows will not let the build replace files that are in use).
2. In File Explorer, open the folder that holds the source (the one with `pyproject.toml`) and
   **double-click `BUILD_EXE.bat`**. A black window shows five steps:

   | Step | What it does | Time |
   |---|---|---|
   | 1/5 Installing or updating PyInstaller | `pip install pyinstaller pyinstaller-hooks-contrib` into the program's `.venv` | 1-2 min first time, seconds later |
   | 2/5 Checking the program from the source folder | `python -m fluxpathsim_gui --self-test`: proves the source installation works before building, so a problem there is not mistaken for a build problem | about 15 s |
   | 3/5 Building with PyInstaller | runs `packaging\FluxPathSim.spec`; output in `dist\FluxPathSim` | 3-6 min |
   | 4/5 Checking the built program | runs `dist\FluxPathSim\FluxPathSim-console.exe --self-test`: the same eight checks, now on the built program | about 20 s |
   | 5/5 Making the zip file | `dist\FluxPathSim-<version>-win64.zip` | 1-2 min |

3. It ends with **"Build finished."** and waits for a key. If it stops early it says **"Build did not finish"**;
   the details are at the end of `build_log.txt` in the source folder.

`build_log.txt` holds everything, including both self-test reports. A good self-test report looks like this
(times and versions will differ):

```
FluxPathSim 0.0.1 self-test
  Python 3.13.x (64bit), Windows-11-...
  Executable build: <source folder>\dist\FluxPathSim\FluxPathSim-console.exe
  PASS  Python packages (0.3 s): NumPy 2.x, SciPy 1.x, Pydantic 2.x, Matplotlib 3.x
  PASS  Materials library (0.0 s): 4 steels, 4 magnets (library.json)
  PASS  Design templates (0.0 s): ref_i_oilpump.ipm.json, ref_v_prius2004.ipm.json
  PASS  Engine run (flux map, envelope, losses) (2.5 s): Ref-I rated shaft torque 4.37 N m at 2444 rpm (coarse map, not for use)
  PASS  Report and plot export (1.0 s): 7 files (PDF, JSON, CSV report; PNG, SVG, PDF plot)
  PASS  Qt window (1.5 s): Qt 6.x, platform 'windows', window '...' built (not shown)
Self-test passed.
```

The engine step uses a deliberately coarse flux map (11 x 11 grid, one rotor position) so it is quick; its torque
figure only shows that every stage ran and is not a result to use.

## 2. Try the program

1. Open `dist\FluxPathSim` and double-click **`FluxPathSim.exe`**. The first start can take 10-20 s (Windows scans the
   new files and Matplotlib builds its font list once); later starts take a few seconds.
2. Do the five-minute check from CP10: File > New from template > Traction motor, **Run** (F5), look at the
   Torque-speed tab, File > Export report... as PDF.
3. `FluxPathSim-console.exe` is the same program with a console window. Use it when something goes wrong: any error
   message stays on screen. It also takes `--self-test` and `--version`.

The program keeps its settings in `%APPDATA%\FluxPathSim\settings.json`, the same file the source version uses, so
both share the length unit, run settings and recent files.

## 3. Hand it on

Send `dist\FluxPathSim-<version>-win64.zip` (or put it on a shared drive). The recipient:

1. Right-clicks the zip > **Extract All...** to any folder they can write to (Desktop, Documents, a USB stick).
   Running from inside the zip without extracting does not work.
2. Double-clicks `FluxPathSim\FluxPathSim.exe`. If Windows shows **"Windows protected your PC"**, they click
   **More info > Run anyway**. The message appears because the program is not code-signed (signing needs a paid
   certificate); it is not a sign of a problem.
3. Reads `README.txt` in the folder; the user guide and theory manual are in `Documentation\`.

Requirements on the recipient's PC: 64-bit Windows 10 or 11. Nothing to install; Python, Qt and the Microsoft
runtime DLLs they need are inside the folder. Uninstall = delete the folder.

What is in the folder:

```
FluxPathSim\
  FluxPathSim.exe            the program (no console)
  FluxPathSim-console.exe    the same with a console: errors, --self-test, --version
  _internal\             Python, NumPy, SciPy, Pydantic, Matplotlib, Qt and the data files
  Documentation\         USER_GUIDE.md, THEORY_MANUAL.md, INSTALL.md, two sample PDF reports, rotor sketch
  Example designs\       ref_v_prius2004.ipm.json, ref_i_oilpump.ipm.json
  README.txt
```

## 4. The single-file variant

```
BUILD_EXE.bat onefile
```

(from a Command Prompt in the code folder) builds one self-contained `dist\FluxPathSim.exe` instead. It is easier to
e-mail but has drawbacks, which is why the folder build is the default (D91):

- It unpacks itself into a temporary folder on **every** start: 10-20 s each time instead of a few seconds.
- Antivirus programs flag self-unpacking executables more often.
- There is no console variant and no documentation folder next to it.

## 5. Doing it by hand (PowerShell)

The same steps without the batch file, for reference or to see the output directly:

```
cd "<source folder>"
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade "pyinstaller>=6.10" pyinstaller-hooks-contrib
python -m fluxpathsim_gui --self-test                      # source check: must end "Self-test passed."
python -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging\FluxPathSim.spec
.\dist\FluxPathSim\FluxPathSim-console.exe --self-test         # build check
Compress-Archive -Path dist\FluxPathSim -DestinationPath dist\FluxPathSim-0.0.1-win64.zip -Force
```

Single file: `$env:FLUXPATHSIM_ONEFILE = "1"` before the PyInstaller line (`Remove-Item Env:FLUXPATHSIM_ONEFILE` to go back).

`pip install -e ".[build]"` also installs PyInstaller (the `build` extra in `pyproject.toml`).

## 6. What the build specification does

`packaging\FluxPathSim.spec` is a Python file read by PyInstaller. In order:

| Part | Why |
|---|---|
| Entry script `packaging\fluxpathsim_main.py` -> `fluxpathsim_gui.launcher.main` | The launcher handles `--self-test`, `--version`, `--help` before Qt is imported, then opens the window (with a design file if one is given). Same entry as `python -m fluxpathsim_gui` and the `fluxpathsim` command. |
| `pathex` = the code folder | Analyses the source files directly (the `.venv` holds an editable install, whose import hook PyInstaller does not follow reliably). |
| Data files | `fluxpathsim\materials\library.json` (steels, magnets), `fluxpathsim_gui\templates\*.ipm.json` (File > New from template), `fluxpathsim_gui\resources\*.png` (window icon). The code finds them next to its own modules, which PyInstaller reproduces under `_internal`. |
| Hidden imports | Every `fluxpathsim` and `fluxpathsim_gui` module (some are imported inside functions) and the four Matplotlib backends used: QtAgg (window), Agg, PDF, SVG (reports and plot export). |
| Excludes | Other Qt bindings (PyQt5/6, PySide2), unused Qt modules (WebEngine, Quick/QML, 3D, Multimedia, Charts), Tk, pytest, IPython, and the FEMM tools (`pyfemm`, `pywin32`, `benchmarks`, `tests`), which are development-only. Keeps the folder smaller and avoids pulling in what is not needed. |
| Two executables, one `_internal` | `FluxPathSim.exe` (windowed) and `FluxPathSim-console.exe` (console) share the same libraries, so the console version costs almost nothing. |
| No UPX | UPX compression breaks Qt DLLs and upsets antivirus programs. |
| Icon and file properties | `packaging\fluxpathsim.ico` (drawn by `packaging\make_icon.py`); version, product name and description shown in Explorer > Properties > Details, taken from `fluxpathsim.__version__`. |
| Extras | After the build, copies `Documentation\`, `Example designs\` and `README.txt` (`packaging\README_dist.txt`) into `dist\FluxPathSim`. |

## 7. Version number for a release

The version comes from one place, `__version__` in `fluxpathsim\__init__.py` (also `version` in `pyproject.toml` and
`CITATION.cff`; keep them the same). It appears in Help > About, `--version`, the self-test, the exe's file
properties and the zip name. Public releases are built by GitHub Actions from a version tag, not with this script:
see [RELEASING.md](RELEASING.md). `BUILD_EXE.bat` remains for trying a build on your own PC.

## 8. Troubleshooting

| Symptom (screen or end of `build_log.txt`) | Cause and fix |
|---|---|
| "The .venv folder is missing" | Run `SETUP.bat` first (`docs\INSTALL.md`). |
| Step 1 fails, pip cannot reach the internet | Check the connection (or a company proxy). Once PyInstaller is installed, later builds work offline. |
| Step 2 fails (source self-test) | The source installation is broken, not the build: run `SETUP.bat` again, then `BUILD_EXE.bat`. |
| Step 3: `PermissionError` / "Access is denied" on `dist\FluxPathSim` | The program (or an Explorer window previewing a file) still has the folder open. Close it and run again. |
| Step 3: an error mentioning `VSVersionInfo` or "version" | Only the cosmetic file properties failed. In a Command Prompt: `set FLUXPATHSIM_NO_VERSIONINFO=1` then `BUILD_EXE.bat`, and report the error. |
| Step 4: `ModuleNotFoundError: No module named '...'` | PyInstaller missed a module that is imported indirectly. Add its name to `hiddenimports` in `packaging\FluxPathSim.spec` (the name is in the log) and build again. |
| Step 4: `FileNotFoundError` for a `.json` or `.png` | A data file is missing from `datas` in the spec (a new data file was added to the code but not to the spec). |
| Step 4: "Could not find the Qt platform plugin 'windows'" | Usually an old PyInstaller with a newer PySide6: step 1 updates it, so run again; otherwise `python -m pip install --upgrade pyinstaller pyinstaller-hooks-contrib PySide6`. |
| Windows Defender quarantines `FluxPathSim.exe` or deletes files from `dist` | A false positive, more common for unsigned PyInstaller programs (and the single-file variant). Restore it from Windows Security > Protection history, or add the `dist` folder as an exclusion while building. |
| The program starts slowly the first time | Normal: Windows scans the new files and Matplotlib builds its font cache (`%USERPROFILE%\.matplotlib`). Later starts are quick (except the single-file variant). The start-up image and splash show meanwhile; `FluxPathSim.exe --startup-timing` writes the time of each stage to `startup_timing.txt` in the settings folder. |
| Step 3: an error about the splash or Tcl/Tk | The start-up image (PyInstaller's bootloader splash, `packaging\splash.png`) needs Tcl/Tk in the building Python. The spec skips it with a message if it cannot be made; to leave it out on purpose, `set FLUXPATHSIM_NO_SPLASH=1` before `BUILD_EXE.bat`. The Qt splash still shows. |
| Double-clicking `FluxPathSim.exe` does nothing visible | Start `FluxPathSim-console.exe` instead: the console shows the error. Then `FluxPathSim-console.exe --self-test`. |
| An error dialog appears while using the program | "Show Details..." holds the full message; copy it for Claude. Errors after start-up never close the window. |

## 9. Housekeeping

- `build\` (PyInstaller's working files), `dist\` and `build_log.txt` are ignored by the history (`.gitignore`) and
  never copied by Claude. Delete them whenever you like; the next build recreates them.
- Rebuild after every code update you want in the executable; the executable does not follow the code folder the way
  `FluxPathSim.bat` does.
- `FluxPathSim.bat` (source version, for development) and the built program can be used side by side.

## 10. macOS and Linux (not tested)

The spec has a macOS branch (an `FluxPathSim.app` bundle, windowed) and builds a plain folder on Linux, following
PyInstaller's documented patterns; neither has been built. On a Mac with Python 3.13: create a virtual environment,
`pip install -e ".[gui,build]"`, `python -m fluxpathsim_gui --self-test`, then
`python -m PyInstaller --noconfirm --clean packaging/FluxPathSim.spec`. PyInstaller builds only for the system it runs
on (no cross-building), the `.ico` icon is Windows-only (a Mac icon would need an `.icns` file), and an unsigned app
must be opened with right-click > Open the first time.
