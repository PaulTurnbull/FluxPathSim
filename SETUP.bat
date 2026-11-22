@echo off
rem FluxPathSim one-time setup. Double-click this file. Details are written to setup_log.txt.
setlocal
cd /d "%~dp0"
set "LOG=%~dp0setup_log.txt"
echo FluxPathSim setup log > "%LOG%"
echo.
echo  FluxPathSim one-time setup - about 5 to 10 minutes. Details go to setup_log.txt.
echo.

rem ---- 1. Find Python 3.13, 3.12 or 3.14; otherwise install 3.13 next to any other Python ----
set "PYVER="
for %%V in (3.13 3.12 3.14) do (
  if not defined PYVER (
    py -%%V -c "import sys" >nul 2>&1 && set "PYVER=%%V"
  )
)
if not defined PYVER (
  echo  [1/4] Installing Python 3.13 next to your other Python. Answer any questions it asks.
  py install 3.13
  py -3.13 -c "import sys" >nul 2>&1 && set "PYVER=3.13"
)
if not defined PYVER (
  echo  Could not find or install Python 3.13.
  echo  Please install it from https://www.python.org/downloads/ - Windows installer 64-bit, version 3.13 -
  echo  then double-click SETUP.bat again.
  goto :fail
)
echo  [1/4] Using Python %PYVER%.
py -%PYVER% --version >> "%LOG%" 2>&1

rem ---- 2. Private package folder .venv for this program, made with that Python ----
if exist ".venv\Scripts\python.exe" (
  .venv\Scripts\python.exe -c "import sys; sys.exit(0 if '%%d.%%d' %% sys.version_info[:2] == '%PYVER%' else 1)" >nul 2>&1
  if errorlevel 1 (
    echo  [2/4] Replacing the old .venv folder - it was made with a different Python.
    rmdir /s /q .venv
  )
)
if not exist ".venv\Scripts\python.exe" (
  echo  [2/4] Creating the .venv folder.
  py -%PYVER% -m venv .venv >> "%LOG%" 2>&1
)
if not exist ".venv\Scripts\python.exe" (
  echo  Creating the .venv folder failed - see setup_log.txt.
  goto :fail
)

rem ---- 3. Packages ----
echo  [3/4] Downloading and installing NumPy, SciPy, Pydantic, Matplotlib, PySide6 and pytest.
echo        This is the slow step - several minutes, about 300 MB.
.venv\Scripts\python.exe -m pip install --upgrade pip >> "%LOG%" 2>&1
rem    the program was called IPM-MEC before 1.1.0 (D131): remove that older installation if it is there
.venv\Scripts\python.exe -m pip uninstall -y ipm-mec >> "%LOG%" 2>&1
.venv\Scripts\python.exe -m pip install -e ".[gui,dev]" >> "%LOG%" 2>&1
if errorlevel 1 (
  echo  Installing the packages failed - see setup_log.txt.
  goto :fail
)

rem ---- 4. Tests ----
echo  [4/4] Running the tests - about 10 to 15 minutes.
.venv\Scripts\python.exe -m pytest -q -p no:cacheprovider >> "%LOG%" 2>&1
if errorlevel 1 (
  echo  Some tests failed - see the end of setup_log.txt. The program may still start.
) else (
  echo  All tests passed.
)
echo.
echo  Setup finished. Start the program by double-clicking FluxPathSim.bat.
echo.
pause
exit /b 0

:fail
echo.
echo  Setup did not finish. The details are in setup_log.txt in this folder: attach it if you report the problem.
echo.
pause
exit /b 1
