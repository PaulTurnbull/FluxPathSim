@echo off
rem Build the FluxPathSim executable (WP27). Double-click this file. Guide: docs\BUILD.md. Details go to build_log.txt.
rem   BUILD_EXE.bat            folder build: dist\FluxPathSim\FluxPathSim.exe plus dist\FluxPathSim-VERSION-win64.zip (recommended)
rem   BUILD_EXE.bat onefile    single file:  dist\FluxPathSim.exe
setlocal
cd /d "%~dp0"
set "LOG=%~dp0build_log.txt"
set "PY=%~dp0.venv\Scripts\python.exe"
echo FluxPathSim build log > "%LOG%"
echo.
echo  FluxPathSim executable build - about 5 to 10 minutes. Details go to build_log.txt.
echo.

if not exist "%PY%" (
  echo  The .venv folder is missing. Double-click SETUP.bat first - see docs\INSTALL.md.
  goto :fail
)
set "MODE=folder"
set "FLUXPATHSIM_ONEFILE="
if /i "%~1"=="onefile" set "MODE=onefile"
if "%MODE%"=="onefile" set "FLUXPATHSIM_ONEFILE=1"
echo  Build type: %MODE%
echo Build type: %MODE% >> "%LOG%"

rem ---- 1. PyInstaller into the program's .venv ----
echo  [1/5] Installing or updating PyInstaller in the .venv folder.
"%PY%" -m pip install --upgrade "pyinstaller>=6.10" pyinstaller-hooks-contrib >> "%LOG%" 2>&1
if errorlevel 1 (
  echo  Installing PyInstaller failed - see build_log.txt. Is the computer online?
  goto :fail
)
"%PY%" -m PyInstaller --version >> "%LOG%" 2>&1

rem ---- 2. Self-test from the source, so a problem there is not mistaken for a build problem ----
echo  [2/5] Checking the program from the source folder - about 15 seconds.
echo. >> "%LOG%"
echo ==== Self-test from source ==== >> "%LOG%"
"%PY%" -m fluxpathsim_gui --self-test >> "%LOG%" 2>&1
if errorlevel 1 (
  echo  The self-test failed before building - see the end of build_log.txt.
  echo  Fix the installation first: run SETUP.bat again.
  goto :fail
)
for /f "usebackq delims=" %%v in (`call "%PY%" -c "import fluxpathsim; print(fluxpathsim.__version__)"`) do set "VER=%%v"
echo  Version %VER%.

rem ---- 3. Build ----
echo  [3/5] Building with PyInstaller - the slow step, several minutes.
echo. >> "%LOG%"
echo ==== PyInstaller ==== >> "%LOG%"
if exist "dist\FluxPathSim" rmdir /s /q "dist\FluxPathSim"
if exist "dist\FluxPathSim.exe" del /q "dist\FluxPathSim.exe"
"%PY%" -m PyInstaller --noconfirm --clean --distpath dist --workpath build packaging\FluxPathSim.spec >> "%LOG%" 2>&1
if errorlevel 1 (
  echo  PyInstaller failed - see the end of build_log.txt.
  goto :fail
)

rem ---- 4. Self-test of the built program ----
echo  [4/5] Checking the built program - about 20 seconds.
echo. >> "%LOG%"
echo ==== Self-test of the build ==== >> "%LOG%"
if "%MODE%"=="onefile" (
  start "" /wait "dist\FluxPathSim.exe" --self-test
) else (
  "dist\FluxPathSim\FluxPathSim-console.exe" --self-test >> "%LOG%" 2>&1
)
if errorlevel 1 (
  echo  The built program failed its self-test - see the end of build_log.txt.
  goto :fail
)

rem ---- 5. Zip the folder to hand on ----
if "%MODE%"=="onefile" (
  echo  [5/5] Single file: nothing to zip.
  echo.
  echo  Done: dist\FluxPathSim.exe
  goto :done
)
echo  [5/5] Making the zip file to hand on - a minute or two.
set "ZIP=dist\FluxPathSim-%VER%-win64.zip"
if exist "%ZIP%" del /q "%ZIP%"
powershell -NoProfile -Command "Compress-Archive -Path 'dist\FluxPathSim' -DestinationPath '%ZIP%' -Force" >> "%LOG%" 2>&1
if errorlevel 1 (
  echo  Zipping failed - the program in dist\FluxPathSim is fine; zip that folder by hand.
) else (
  echo  Zip file: %ZIP%
)
echo.
echo  Done. The program is dist\FluxPathSim\FluxPathSim.exe - double-click it to try it.

:done
echo.
echo  Build finished.
echo.
pause
exit /b 0

:fail
echo.
echo  Build did not finish. The details are in build_log.txt in this folder: attach it if you report the problem.
echo.
pause
exit /b 1
