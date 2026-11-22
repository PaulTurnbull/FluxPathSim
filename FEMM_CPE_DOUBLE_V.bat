@echo off
rem CP-E double-V FEMM check (WP35, D122; docs\FEMM_GUIDE.md section 8b): Ref-W, normal mesh, bars lumped per slot.
rem No load at 24 positions, MTPA at 3 positions (27 solves), envelope at 8 speeds x 3 positions (24 solves).
rem Watch the first solve time: over about 3 minutes, close this window and run it again as
rem     FEMM_CPE_DOUBLE_V.bat coarse-lumped
rem (delete femm_runs\ref_w_doublev first: a CSV keeps its mesh). Run it again after an interruption: it resumes.
cd /d "%~dp0"
set MESH=gap-half-lumped
if not "%1"=="" set MESH=%1
.venv\Scripts\python -m benchmarks.femm.batch run --set cp-e --stages noload,mtpa,envelope --mtpa-positions 3 --mesh %MESH% --hide
if errorlevel 1 goto failed
echo.
echo Done. Reports: femm_runs\ref_w_doublev\*_compare.md and femm_runs\accuracy\accuracy_report.md
pause
exit /b 0
:failed
echo.
echo The batch stopped with an error (see above and femm_runs\batch_log.txt).
pause
exit /b 1
