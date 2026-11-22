@echo off
rem Start the FluxPathSim window (WP22). Keeps a console open so any error message stays visible.
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo The virtual environment is missing: see docs\INSTALL.md steps 2, 3 and 6.
  pause
  exit /b 1
)
.venv\Scripts\python.exe -m fluxpathsim_gui %*
if errorlevel 1 pause
