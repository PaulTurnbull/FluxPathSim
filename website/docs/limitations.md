# Limitations

FluxPathSim is a fast estimate for early design, not a replacement for finite-element analysis. This page lists
what it leaves out and where it is less accurate, so you can judge when its numbers are good enough. **Check a
final design with FEA**; File > Export FEMM model writes a ready-to-solve FEMM model of any design to make that
easy.

## Not modelled

- Torque ripple and cogging torque: results are averages over rotor position.
- Transients, short circuits and fault currents.
- Temperatures: winding and magnet temperatures are inputs, not results.
- Mechanical stress in bridges and posts at speed. Only a rule-of-thumb check on rotor surface speed is made.
- Noise and vibration.
- Magnet eddy-current loss, and AC copper loss in round wire (hairpin AC loss is modelled).
- Overmodulation and six-step operation: currents are sinusoidal within the linear modulation range, at one bus
  voltage.
- Outer-rotor (outrunner) machines. Planned for a later version.
- Axial effects beyond the end-winding leakage: magnet segmentation, end fringing, skew.

## Simplified geometry

- Slots have flat bottoms: parallel-sided teeth with trapezoidal slots for round wire, parallel-sided slots with
  tapered teeth for bars. Round-bottom slots are not modelled.
- Magnets are rectangular (interior) or arcs of constant thickness (surface), centred in their slots.
- The barrier at each pocket end follows a fixed rule (radial end, uniform bridge). Real punchings with swept or
  rounded barriers can differ, notably in the bridge span and the q-axis rib.

## Where accuracy is weaker

- **Tooth-coil (fractional-slot) windings** read apparent Ld increasingly high with current (+16 % at full current
  on the validated example) and λq high in deep flux weakening, so their high-speed torque and power read low, by up
  to about 11 %.
- **Flux-weakening voltage reads high** (7-19 % at the points checked), so the envelope above base speed is
  conservative.
- **Losses are estimates:** iron loss from the peak flux density in each region with a fixed harmonic factor,
  approximate rotor iron loss, and mechanical loss scaled from one motor. With magnet eddy loss left out,
  efficiencies are upper estimates, more so at high speed and for surface magnets.
- **Field quantities are lumped:** one flux density per circuit branch. Local corner fields (demagnetization at
  magnet corners, peak bridge flux density) are higher than the branch average.
- **Material data matters most.** Library B-H curves are typical datasheet curves, and an unknown magnet grade is
  the largest single input uncertainty: on the Prius, two plausible grades moved the flux linkage by about 17 %.

## Validation scope

The [accuracy statement](accuracy.md) rests on five motors, only one of which (the 2004 Prius) is a production
motor. Every rotor topology and winding type is covered at least once. Designs far from these (very thin or very
thick bridges, deep magnets, ferrite magnets, very high pole counts, heavily saturated q axes) are less certain.
A systematic ±20 % sweep of each input has not yet been done.

## The Windows executable is not code-signed

Windows SmartScreen warns on first start (*More info > Run anyway*). Each release lists SHA-256 checksums, and
releases built since the repository became public carry signed build-provenance attestations; the
[download page](download.md#checking-a-download) shows how to check a download. Installing with `pip` avoids the
executable altogether.

The complete list, with the reasons, is in the
[theory manual, section 9.4](theory/index.md#94-known-limits).
