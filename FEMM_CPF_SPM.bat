@echo off
rem CP-F surface-magnet FEMM check (WP36, docs\FEMM_GUIDE.md section 8c): Ref-S, baseline mesh.
rem No load at 24 positions, MTPA at 3 positions (27 solves): 51 solves.
rem Watch the first solve time: over about 2 minutes, close this window and run it again as
rem     FEMM_CPF_SPM.bat gap-half
rem (delete femm_runs\ref_s_servo first: a CSV keeps its mesh). Run it again after an interruption: it resumes.
cd /d "%~dp0"
set MESH=baseline
if not "%1"=="" set MESH=%1
.venv\Scripts\python -m benchmarks.femm.batch run --set cp-f --stages noload,mtpa --mtpa-positions 3 --mesh %MESH% --hide
if errorlevel 1 goto failed
echo.
echo Done. Reports: femm_runs\ref_s_servo\*_compare.md and femm_runs\accuracy\accuracy_report.md
pause
exit /b 0
:failed
echo.
echo The batch stopped with an error (see above and femm_runs\batch_log.txt).
pause
exit /b 1
