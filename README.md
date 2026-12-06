# FluxPathSim — permanent-magnet motor design aid

**[fluxpathsim.com](https://fluxpathsim.com)** · formerly IPM-MEC

FluxPathSim predicts the time-averaged torque, power and efficiency of a **permanent magnet synchronous motor** over its
whole torque-speed range from about 30 inputs, in seconds. It builds a nonlinear **magnetic equivalent circuit
(MEC)** of the smallest repeating sector of the machine, solves it for the d- and q-axis flux linkages over a grid
of currents, and derives every performance number from those flux maps and the current and voltage limits.

It is meant for early sizing and for comparing alternatives, between hand calculations and finite-element analysis
(FEA). A final design should still be checked with FEA; the program can export each design as a ready-to-solve FEMM
model for that.

> **Status: 1.1.1.** Released first to a small group of reviewers; 1.1.1 carries the fixes from their
> feedback. The model is validated against 2-D FEA on six designs (below); behaviour on designs far
> from those is less certain. Comments, bug reports and validation cases are welcome (see
> [Support](#support-and-contributions)).

![Cross-section of the 2004 Prius reference motor](docs/cross_section_ref_v.png)

## What it covers

- **Rotors** (inner rotor): one flat magnet per pole (bar), a V of two magnets, two V layers (double V), from
  synchronous reluctance (empty magnet slots) to full IPM; and surface magnets (radial or parallel magnetization,
  optional retaining sleeve).
- **Stators and windings:** three-phase, distributed or fractional-slot tooth-coil windings in round wire
  (trapezoidal slots), or bar (hairpin) windings with 1-6 hairpin layers (parallel-sided slots), including the
  hairpins' AC resistance.
- **Operation:** MTPA or id = 0, flux weakening and MTPV under a current limit and a DC-bus voltage; efficiency and
  loss maps (copper, stator and rotor iron, friction and windage).
- **Tools:** live, to-scale cross-section; winding wizard (series turns from coils, turns, paths and wire or bars,
  with the winding diagram); design comparison; parameter sweeps; MEC network viewer; reports (PDF, JSON, CSV);
  export to FEMM (`.fem`) and DXF.

Not covered: torque ripple and cogging, transients and short circuits, temperatures, mechanical stress, outer-rotor
machines, magnet eddy-current loss and round-wire AC copper loss. See the theory manual's
[known limits](docs/THEORY_MANUAL.md).

## Accuracy

Against 2-D nonlinear FEA (FEMM) on the same geometry, with no correction factor (details:
[theory manual §9](docs/THEORY_MANUAL.md), [`docs/accuracy_report_cp11.md`](docs/accuracy_report_cp11.md)):

| Quantity | Accuracy statement |
|---|---|
| Magnet flux linkage ψm | within 5 % |
| Apparent Ld / Lq on the MTPA line | within 16 % / 13 % |
| MTPA torque | within 8 % |
| Envelope torque above base speed | within 12 % |
| Maximum power / base speed | within 10 % / 6 % |
| Efficiency at the rated point | within 1.5 points |

Validated designs: the 2004 Toyota Prius motor (from published ORNL dimensions), a 9-slot / 6-pole tooth-coil
motor, a double-V hairpin traction motor and a surface-magnet servo (full or MTPA stage), and two further hairpin
and V-rotor motors (MTPA stage). Only the Prius has published dimensions; the others are made-up, estimated or
the author's own designs. A typical traction-motor run takes about 10 s and
a surface-magnet run about 2 s; the efficiency and loss maps add about a second.

## Getting started

**With Python** (Windows, macOS or Linux, Python 3.11-3.14), from PyPI:

```
pip install "fluxpathsim[gui]"
fluxpathsim                           # the window; fluxpathsim --self-test checks the installation
```

**Windows executable (no Python needed).** Download `FluxPathSim-<version>-win64.zip` from the Releases page, unzip it
and double-click `FluxPathSim.exe`. `FluxPathSim-console.exe --self-test` checks the installation. See *Installing
and verifying* below for checking the download and the Windows warning.

**From source** (Windows, macOS or Linux, Python 3.11-3.14):

```
pip install -e ".[gui]"
python -m fluxpathsim_gui             # the window; --self-test checks the installation
```

On Windows, `SETUP.bat` then `FluxPathSim.bat` do the same (see [`docs/INSTALL.md`](docs/INSTALL.md)).

**First run:** the program opens on the Prius template. Press **Run** (F5): the results page shows the rated point,
the torque-speed envelope, flux maps and losses. *File > New from template* offers five reference designs. The
[user guide](docs/USER_GUIDE.md) walks through the window, every input and the results.

**From a script:**

```python
from fluxpathsim import api, report
d = api.load("benchmarks/ref_i_oilpump.ipm.json")
res = api.run(d, api.RunOptions(efficiency_map=True))   # flux maps, envelope, losses, design checks
report.to_pdf(res, "ref_i.pdf")                          # also report.to_json / report.to_csv
```

## Installing and verifying

A program downloaded from the internet is a possible route for malware, so FluxPathSim's releases are made so that
you can check where they came from:

- **Built from the public source, on GitHub's machines.** Every release file (the Windows zip, the Python wheel and
  the source archive) is built by the `release` workflow in `.github/workflows` from a version tag of this
  repository, not on anyone's personal computer.
- **Signed build provenance.** Each file has an attestation, signed through GitHub and the public Sigstore log, that
  names the repository, the commit and the workflow that built it. Check a download with the
  [GitHub CLI](https://cli.github.com) (`<version>` as in the file name):

  ```
  gh attestation verify FluxPathSim-<version>-win64.zip -R PaulTurnbull/FluxPathSim
  ```

  A file that was altered after the build fails this check. Attestations start with the first release made after
  the repository became public; 1.1.0 and 1.1.1 were built the same way while it was private, and carry the
  checksums below only.
- **Checksums.** `SHA256SUMS.txt` on the release page lists the SHA-256 of every file; on Windows,
  `Get-FileHash FluxPathSim-<version>-win64.zip` in PowerShell shows the file's.
- **PyPI.** `pip install "fluxpathsim[gui]"` installs the same release as Python source, published from the same
  workflow by PyPI's trusted publishing (no password or token stored anywhere), with PyPI's own attestations.

**The Windows warning.** The executable is not code-signed, so Windows SmartScreen shows *Windows protected your
PC* on the first run (*More info > Run anyway*). Signing alone would not remove the warning for a new program: since
2024 every new file has to build reputation with Microsoft, whatever the certificate. A Microsoft Store version,
which Microsoft signs, is planned, and free open-source code signing is being considered; until then the checks above, or installing with `pip`, are the way to be sure of
what you run. Organisations that do not allow downloaded executables can use the `pip` route or build from source
(`docs/BUILD.md`).

## Documentation

| Document | For |
|---|---|
| [`docs/USER_GUIDE.md`](docs/USER_GUIDE.md) (also on [fluxpathsim.com](https://fluxpathsim.com/guide/)) | Using the program: window, inputs, running, results, tools, files, scripting, troubleshooting |
| [`docs/THEORY_MANUAL.md`](docs/THEORY_MANUAL.md) (also on [fluxpathsim.com](https://fluxpathsim.com/theory/)) | How the model works, verification, validation against FEA, accuracy and known limits |
| [`docs/INSTALL.md`](docs/INSTALL.md), [`docs/BUILD.md`](docs/BUILD.md) | Running from source on Windows; building the executable |
| [`docs/FEMM_GUIDE.md`](docs/FEMM_GUIDE.md) | Cross-checking designs with FEMM |
| [`docs/DEVELOPING.md`](docs/DEVELOPING.md), [`CONTRIBUTING.md`](CONTRIBUTING.md) | Tests and contributing |
| [`DECISIONS.md`](DECISIONS.md), [`FUTURE.md`](FUTURE.md), [`CHANGELOG.md`](CHANGELOG.md) | Design decisions (the D-numbers in code and docs), ideas for later, release history |

## Repository layout

| Path | Contents |
|---|---|
| `fluxpathsim/` | The engine (no GUI dependency): input model, geometry, materials, winding, MEC builder and solver, flux maps, performance, losses, API, reports, FEMM and DXF export |
| `fluxpathsim_gui/` | The desktop application: a Qt-free view-model and plots, and the PySide6 window |
| `benchmarks/` | Reference and benchmark designs, published Prius data, FEMM comparison harness |
| `tests/` | The test suite (pytest), about 1200 tests, with a golden-value regression guard |
| `examples/` | Scripts that produced the review reports in `docs/` |
| `packaging/`, `tools/` | Executable build (PyInstaller) and developer tools |

## Authorship

FluxPathSim was conceived, specified and directed by **Paul Turnbull**, who also reviewed every stage and ran the
finite-element validation. Most of the code and documentation was written by
**Anthropic's Claude** AI model working under his direction, through a sequence of planned work packages and
checkpoints; [`DECISIONS.md`](DECISIONS.md) records each design decision and who made it.

If you use FluxPathSim in published work, please cite it (GitHub's *Cite this repository* button, from
[`CITATION.cff`](CITATION.cff)).

## License

Apache License 2.0 — see [`LICENSE`](LICENSE) and [`NOTICE`](NOTICE). You may use, modify and redistribute it,
commercially or not, provided you keep the copyright and license notices and the `NOTICE` file and mark files you
change. It comes **without warranty**: results are estimates, to be verified independently before they are relied on
for hardware, safety or commercial decisions. Third-party components and data sources:
[`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

## Support and contributions

This is a personal project maintained in spare time, with no guaranteed response or support. Questions and
discussion: GitHub Discussions. Bug reports: Issues, with the design file and the steps to reproduce. See
[`SUPPORT.md`](SUPPORT.md), [`CONTRIBUTING.md`](CONTRIBUTING.md) and [`SECURITY.md`](SECURITY.md).

## Acknowledgements

This work stands on the shoulders of proverbial giants in the field of electric motors, including Charles Steinmetz
and Philip L. Alger.

- **Roy Schultz** (Ford, GE) — the nonlinear MEC solver uses a mesh (loop-flux) formulation on his
  advice. In the mid-1990s he found that nodal (scalar-potential) MEC networks become stiff near
  saturation and some solvers fail to converge; his observations, shared with Paul Turnbull at
  the time, predate the published comparisons (Derbas, Williams, Koenig and Pekarek, IEEE Trans.
  Energy Conversion 24(2), 2009; Bash, Williams and Pekarek, ibid. 25(2), 2010). See decision D38.
- Oak Ridge National Laboratory, for the published 2004 Prius motor reports used for the Ref-V reference design.
- David Meeker, for FEMM, used for every validation run.
