# FluxPathSim — permanent-magnet motor design aid

FluxPathSim predicts the time-averaged torque, power and efficiency of a **permanent magnet synchronous motor** over
its whole torque-speed range from about 30 inputs, in seconds. It builds a nonlinear **magnetic equivalent circuit
(MEC)** of the smallest repeating sector of the machine, solves it for the d- and q-axis flux linkages over a grid of
currents, and derives every performance number from those flux maps and the current and voltage limits.

It is meant for early sizing and for comparing alternatives, between hand calculations and finite-element analysis
(FEA). A final design should still be checked with FEA; the program can export each design as a ready-to-solve FEMM
model for that.

## What it covers

- **Rotors** (inner rotor): one flat magnet per pole (bar), a V of two magnets, two V layers (double V), from
  synchronous reluctance (empty magnet slots) to full IPM; and surface magnets (radial or parallel magnetization,
  optional retaining sleeve).
- **Stators and windings:** three-phase, distributed or fractional-slot tooth-coil windings in round wire, or bar
  (hairpin) windings with 1-6 hairpin layers, including the hairpins' AC resistance.
- **Operation:** MTPA or id = 0, flux weakening and MTPV under a current limit and a DC-bus voltage; efficiency and
  loss maps (copper, stator and rotor iron, friction and windage) in about a second.
- **Tools:** live, to-scale cross-section; winding wizard; design comparison; parameter sweeps; MEC network viewer;
  reports (PDF, JSON, CSV); export to FEMM (`.fem`) and DXF.

Not covered: torque ripple and cogging, transients and short circuits, temperatures, mechanical stress, outer-rotor
machines, magnet eddy-current loss and round-wire AC copper loss.

## Accuracy

Against 2-D nonlinear FEA (FEMM) on the same geometry, with no correction factor:

| Quantity | Accuracy statement |
|---|---|
| Magnet flux linkage ψm | within 5 % |
| Apparent Ld / Lq on the MTPA line | within 16 % / 13 % |
| MTPA torque | within 8 % |
| Envelope torque above base speed | within 12 % |
| Maximum power / base speed | within 10 % / 6 % |
| Efficiency at the rated point | within 1.5 points |

Validated on six designs, among them the 2004 Toyota Prius motor (from published ORNL dimensions); behaviour on
designs far from those is less certain.

## Installing and starting

Python 3.11 or later, on Windows, macOS or Linux:

```
pip install "fluxpathsim[gui]"
fluxpathsim                  # opens the window; fluxpathsim --self-test checks the installation
```

The program opens on the Prius template: press **Run** (F5). *File > New from template* offers five reference
designs. Without the `[gui]` extra, the engine can be used from scripts:

```python
from fluxpathsim import api, report
d = api.load("my_motor.ipm.json")                         # a design saved from the window
res = api.run(d, api.RunOptions(efficiency_map=True))    # flux maps, envelope, losses, design checks
report.to_pdf(res, "my_motor.pdf")                        # also report.to_json / report.to_csv
```

A Windows executable that needs no Python, with SHA-256 checksums, is on the project's GitHub Releases page.

## Documentation

The user guide and the theory manual (how the model works, its validation against FEA and its known limits) are
on the project website, **fluxpathsim.com**, under *Docs*; the links on this page lead to them and to the source.

## License

Apache License 2.0. Results are estimates, provided **without warranty**: verify them independently before relying
on them for hardware, safety or commercial decisions. Created by Paul Turnbull.
