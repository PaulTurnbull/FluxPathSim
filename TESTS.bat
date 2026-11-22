@echo off
rem Run the tests with the program's own Python (.venv). See docs\DEVELOPING.md.
rem   TESTS.bat            quick impact set for your uncommitted changes (T1)
rem   TESTS.bat golden     the v1 golden guard only (about 5 s)
rem   TESTS.bat full       the whole suite (T2, about 6-8 minutes)
rem   TESTS.bat fast       the whole suite without the slow tests (about 3-4 minutes)
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo The .venv folder is missing: double-click SETUP.bat first.
  pause
  exit /b 1
)
set "PY=.venv\Scripts\python.exe"
if /i "%~1"=="golden" (
  %PY% -m pytest -q -p no:cacheprovider tests\test_golden_v1.py
) else if /i "%~1"=="full" (
  %PY% -m pytest -q -p no:cacheprovider
) else if /i "%~1"=="fast" (
  %PY% -m pytest -q -p no:cacheprovider -m "not slow"
) else (
  %PY% tools\impact_tests.py --run -- -p no:cacheprovider
)
echo.
pause
