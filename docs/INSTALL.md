# Installing and running fluxpathsim on Windows

## The easy way (recommended)

1. **Python 3.13** is needed. Python 3.15 is too new: several packages the program uses (NumPy, SciPy, Pydantic,
   PySide6) do not yet install on it. Having 3.15 as well does no harm; `SETUP.bat` installs 3.13 next to it
   if needed (it asks first).
2. In File Explorer, open the folder that holds the source (the one with `pyproject.toml`) and
   **double-click `SETUP.bat`**. A black window shows four steps; the third (downloading packages, about 300 MB)
   takes several minutes. It ends with "Setup finished" and waits for a key.
3. **Double-click `FluxPathSim.bat`** to start the program, any time after that.

If anything goes wrong, the details are in `setup_log.txt` in the same folder (attach it if you report a problem).

*What is the `.venv` folder?* A private copy of the packages for this program only (a "virtual environment"), so
it cannot clash with anything else on the computer. `SETUP.bat` creates it; `FluxPathSim.bat` uses it. Deleting it
and running `SETUP.bat` again rebuilds it from scratch.

---

The rest of this page is the same thing done by hand in PowerShell, for reference.

## 1. Install Python 3.13 (3.11-3.14 work; 3.15 is too new for the packages)

Either from python.org (Windows installer, 64-bit) — tick **"Add python.exe to PATH"** on the first screen — or
from a terminal:

```
winget install Python.Python.3.13
```

Open a new **PowerShell** window and check:

```
py --version
```

## 2. Create a virtual environment in the code folder

```
cd "<source folder>"
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If PowerShell refuses to run the activation script, allow local scripts once for your user:

```
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

The prompt now starts with `(.venv)`. `.venv` is in `.gitignore`; Claude never copies it.

## 3. Install the package and its dependencies

```
python -m pip install --upgrade pip
python -m pip install -e ".[dev]"
```

This installs NumPy, SciPy, Pydantic, Matplotlib and pytest, and links `fluxpathsim` to the folder, so code
updates written back by Claude take effect without reinstalling.

## 4. Run the tests

```
python -m pytest -q
```

Expect all tests (about 1200) to pass in 10-15 minutes. For quicker checks after a change see
`DEVELOPING.md`.

## 5. Run the reference motors

```
python examples\run_ref_motors.py
```

Writes `examples\out\ref_v_prius2004.pdf` and `ref_i_oilpump.pdf` (one-page reports) plus `.json` and `_*.csv`
files. About a minute: flux maps 6-8 s per motor, efficiency maps about 20 s each.

From your own script or a Python prompt:

```python
from fluxpathsim import api, report
d = api.load(r"benchmarks\ref_i_oilpump.ipm.json")
d.stator.L_mm = 35.0                       # change any input
res = api.run(d, api.RunOptions(efficiency_map=True))
print(res.summary()["max_power_W"], [f.message for f in res.flags])
report.to_pdf(res, "my_motor.pdf")
api.save(d, "my_motor")                    # writes my_motor.ipm.json
sw = api.sweep(d, "rotor.tb_mm", [0.6, 0.8, 1.0])
for row in sw.table():
    print(row["rotor.tb_mm"], row.get("rated_T_shaft_Nm"))
```

Flux maps are cached in memory for the session. To keep them between sessions:
`api.RunOptions(cache=fluxpathsim.fluxmap.FluxMapCache(r"C:\temp\ipm_cache"))`.

## 6. The GUI (P4, from WP22)

With the virtual environment active (step 2):

```
python -m pip install -e ".[gui,dev]"      # adds PySide6 (about 100 MB, once)
python -m fluxpathsim_gui                       # or: fluxpathsim, or double-click FluxPathSim.bat
python -m fluxpathsim_gui benchmarks\ref_i_oilpump.ipm.json     # open a design directly
```

The window opens on the Prius template (Ref-V). Inputs on the left (five tabs; derived values greyed under each
tab with Override check boxes), the cross-section in the centre (redraws as you type; hover names the region and its
input, click jumps to that input; zoom and pan with the small toolbar), results on the right: press **Run** (F5) for the Summary, Torque-speed, Flux maps and Losses tabs (about
10 s for the Prius; Cancel with Esc; File > Export report for a PDF).
The status bar shows validity (click it for the list of errors and warnings), the flux-map cache state and the
last run time. Your length unit, run settings, recent files and window layout are kept in
`%APPDATA%\FluxPathSim\settings.json` (delete that file to reset).

Then run the tests once more: with PySide6 installed, `tests/test_wp22_gui.py` builds the real window offscreen.

```
python -m pytest -q tests\test_wp22_gui.py
```

## 7. Later (P5): FEMM

Install FEMM 4.2 from https://www.femm.info and `python -m pip install pyfemm`; notes come with WP07.
