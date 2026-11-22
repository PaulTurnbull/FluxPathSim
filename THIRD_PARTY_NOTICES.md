# Third-party notices

FluxPathSim itself is licensed under the Apache License 2.0 (`LICENSE`, `NOTICE`). It uses the open-source packages
below, which keep their own licenses. Installing from source downloads them from PyPI; the Windows executable
bundles them in its `_internal` folder.

## Packages

| Package | Used for | License |
|---|---|---|
| Python | the language and standard library (bundled in the executable) | Python Software Foundation License |
| NumPy | arrays and linear algebra | BSD-3-Clause (with some MIT / zlib / 0BSD / CC0 parts) |
| SciPy | sparse solvers, interpolation, optimisation | BSD-3-Clause |
| Pydantic, pydantic-core, annotated-types, typing-inspection | input model and validation | MIT |
| Matplotlib | drawings and plots | Matplotlib License (PSF-based, BSD-compatible) |
| contourpy, cycler, kiwisolver | Matplotlib dependencies | BSD-3-Clause |
| fonttools, pyparsing, six | Matplotlib dependencies | MIT |
| Pillow | Matplotlib dependency (images) | MIT-CMU (HPND) |
| python-dateutil | Matplotlib dependency | Apache-2.0 / BSD-3-Clause (dual) |
| packaging | Matplotlib dependency | Apache-2.0 or BSD-2-Clause |
| typing_extensions | Pydantic dependency | PSF-2.0 |
| **PySide6 / Shiboken6 (Qt for Python) and Qt 6** | the desktop window (optional: the engine runs without it) | **LGPL-3.0** (also available under GPL and commercial terms) |
| PyInstaller (bootloader in the executable) | building the Windows executable | GPL-2.0 with the PyInstaller bootloader exception, which allows distributing programs built with it under any license |
| pytest | the test suite (development only, not distributed) | MIT |

### Qt and PySide6 (LGPL-3.0)

The Windows executable contains the Qt 6 and PySide6 libraries as separate, dynamically loaded files in
`_internal\PySide6` (unmodified, as distributed on PyPI). Under the LGPL you may replace them with other versions
of the same libraries, built yourself or downloaded, and the program will use those. The texts of the LGPL-3.0 and
of the GPL-3.0 it refers to are in `packaging/licenses/` (in the executable: `licenses\`). The source code of Qt is
available from https://download.qt.io and https://code.qt.io, and that of PySide6 from https://code.qt.io/pyside
and from PyPI (`pip download --no-binary :all: PySide6`).

## Data sources

| Data | Source |
|---|---|
| Electrical-steel B-H and loss data | M19-29G: AK Steel Di-Max M-19 typical data (*Lamination Steels*, 3rd ed., EMERF 2007, as excerpted in MIT OpenCourseWare 6.685); NO27-1450H and NO20-1200H: Tata Steel Hi-Lite data sheets. Typical values |
| Magnet data | N42SH, N38UH: Arnold Magnetic Technologies NdFeB catalogue; N28EH: IEC 60404-8-1:2015 grade values; Y30BH ferrite: mid-range of supplier tables. Typical values |
| 2004 Toyota Prius motor (reference design Ref-V) | Oak Ridge National Laboratory reports ORNL/TM-2004/185 and ORNL/TM-2005/33 (dimensions read from the published figures; the reports are not redistributed here) |
| Other benchmark designs (Ref-I, Ref-H, Ref-W, Ref-S, Bench-I4, Bench-V10) | Made up for this program, chosen to be plausible; they do not describe any product |

Material values are typical datasheet values, not guaranteed properties. The product name is used only to identify
the design the Prius reference motor approximates; no endorsement by its owner is implied.

## Tools the program writes files for

FluxPathSim writes model files for **FEMM** (Finite Element Method Magnetics, David Meeker, https://www.femm.info) and
DXF drawings. It does not include or call FEMM itself; the optional FEMM comparison scripts under `benchmarks/femm/`
drive a separately installed FEMM through `pyfemm`.
