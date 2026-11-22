FluxPathSim {VERSION} - permanent-magnet motor design aid
=====================================================

Predicts the time-averaged torque, power and efficiency of a permanent magnet synchronous
motor (interior or surface magnets, inner rotor) from about 30 inputs, using a nonlinear
magnetic equivalent circuit (MEC). No Python installation is needed.

Starting
--------
  Double-click FluxPathSim.exe.

  The first start after unzipping can take 10-20 seconds (Windows checks the files and
  Matplotlib builds its font list once); later starts take a few seconds.

  If Windows shows "Windows protected your PC", click "More info", then "Run anyway".
  The program is not code-signed; that is the only reason for the message.

  To open a design directly:  FluxPathSim.exe "Example designs\ref_i_oilpump.ipm.json"
  (or drag a .ipm.json file onto FluxPathSim.exe).

If something goes wrong
-----------------------
  FluxPathSim-console.exe is the same program with a console window, so any error message
  stays visible. To check the installation:

      FluxPathSim-console.exe --self-test

  It runs eight checks (packages, materials, templates, a short engine run, report export,
  surface-magnet and double-V runs, FEMM and DXF export, the window) and ends with
  "Self-test passed." in about 20 seconds.

  Your settings (length unit, run settings, recent files, window layout) are kept in
  %APPDATA%\FluxPathSim\settings.json. Delete that file to reset them.

Contents
--------
  FluxPathSim.exe            the program
  FluxPathSim-console.exe    the same, with a console (error messages, --self-test, --version)
  _internal\             Python and the libraries the program uses; do not move or edit
  Documentation\         User guide, theory manual (Markdown: open with any text editor or
                         VS Code), two sample reports (PDF), input sketches
  Example designs\       the five reference designs (also under File > New from template)
  LICENSE.txt, NOTICE.txt  Apache License 2.0 and attribution
  THIRD_PARTY_NOTICES.md the bundled open-source components and their licenses
  licenses\              LGPL-3.0 and GPL-3.0 texts (Qt / PySide6)

Keep the folder together: the executables need the _internal folder next to them. To
uninstall, delete the folder (and %APPDATA%\FluxPathSim if you want the settings gone).

Accuracy (against 2-D finite-element analysis, see Documentation\THEORY_MANUAL.md
section 9): magnet flux linkage within 5 %, torque on the MTPA line within 8 %, envelope
torque within 12 %, maximum power within 10 %, rated efficiency within 1.5 points, on the
designs validated so far. It is a design aid for early sizing and comparison, not a
replacement for finite-element analysis of a final design.

License: Apache License 2.0, without warranty (LICENSE.txt). Source code, issues and
discussions: see the project's GitHub page.
