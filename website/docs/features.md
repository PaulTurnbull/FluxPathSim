# Features

FluxPathSim models three-phase permanent-magnet synchronous motors with an inner rotor. Everything below is in
version 1.1.1; the [user guide](guide/index.md) describes each input and result in full. Screenshots are in the
[gallery](gallery.md).

## Rotors

| Topology | Inputs and notes |
|---|---|
| Bar ("I") | One flat magnet per pole; pocket ends rise to bridges of uniform thickness |
| V | Two magnets per pole at an angle, optional centre post |
| Double V | Two V layers per pole, each defined like the single V; shared or separate bridge thickness and magnet fill |
| Surface magnets (SPM) | Arc magnets, radial or parallel magnetization, optional non-magnetic retaining sleeve |
| Synchronous reluctance | Any interior rotor with magnet fill 0 (empty magnet slots) |

The cross-section redraws to scale as you type, coloured by material, by MEC region or by flux density after a
run. Clicking a region jumps to the input that sets it. Bridges, centre posts and the double-V channel are checked
against 3 × the lamination thickness, below which stamping becomes unreliable.

![The 2004 Prius reference motor (Ref-V), full cross-section](img/prius-cross-section.png){ width="480" }

![Single-V rotor parameter definitions](guide/S4_rotor_parameters.png)

## Stators and windings

- **Round wire:** distributed or fractional-slot tooth-coil windings, single or double layer, any pitch;
  trapezoidal slots with parallel-sided teeth. Wire chosen in AWG sizes with strands in hand, or set by hand.
- **Hairpin bars:** 1-6 hairpin layers (up to 12 bars per slot) in parallel-sided slots, hairpin end turns and
  end-winding leakage, and the AC resistance of the bars (Dowell) in the voltage equation and the losses. The
  connection scheme and the winding diagram, with both ends of the hairpins, are generated for you.
- **Winding wizard:** series turns from coils, turns, parallel paths and wire or bars; nearby valid choices with
  their back-EMF constant, current density and resistance; an optional back-EMF target.

## Results

- **Flux maps** λd and λq over (id, iq), averaged over rotor positions, with apparent and incremental inductances.
- **Operation:** MTPA or id = 0 control, flux weakening and MTPV under a current limit and a DC-bus voltage;
  base speed, maximum power, the rated (corner) point and a typical part-load traction point.
- **Efficiency and loss maps** filled to the torque-speed envelope: a 20 × 20 map in under a second, a 50 × 50 map
  in under two. Copper loss (with hairpin AC loss), stator and rotor iron loss, friction and windage.
- **Design checks** with coloured lights: tooth and yoke saturation, unsaturated bridges, magnet demagnetization,
  back-EMF at maximum speed against the bus, reluctance-torque share, rotor surface speed and more.
- **Masses** of stator steel, rotor steel, winding and magnets.
- **MEC network view:** the solved circuit drawn over the geometry, branches coloured by flux density and sized by
  flux, at no load, the rated point or any point on the envelope. It shows *why* a design behaves as it does.

![Torque and power envelope of the Prius reference motor: MTPA to base speed, then MTPV](img/prius-torque-speed.png)

![Efficiency and loss maps of the Prius reference motor](img/prius-efficiency-map.png)

## Tools and exports

| Tool | What it does |
|---|---|
| Compare designs | Up to four designs on one torque-speed plot, 21 headline quantities side by side, and the inputs that differ |
| Parameter sweep | Any numeric input over a range, up to three outputs plotted |
| Reports | One-page PDF, JSON and CSV |
| FEMM export | The design as a ready-to-solve FEMM 4.2 model (`.fem`) at any operating point, with the MEC's own values alongside for comparison |
| DXF export | Lamination outlines in millimetres for CAD, full machine or one segment |
| Python API | `api.load`, `api.run`, `api.sweep`; every result as numbers |

```python
from fluxpathsim import api, report
d = api.load("my_motor.ipm.json")
res = api.run(d, api.RunOptions(efficiency_map=True))
report.to_pdf(res, "my_motor.pdf")
```

## Speed

| Task | Typical time (development laptop; the Windows executable can take up to about 3 times longer) |
|---|---|
| Redraw after an input change | about 60 ms |
| Flux maps, 21 × 21 currents × 5 rotor positions | 6-8 s |
| Envelope at 50 speeds, from the flux maps | about 1 s |
| Efficiency and loss maps, 20 × 20 | under 1 s |
| Surface-magnet design, whole run | about 2 s |

Flux maps are the one-off cost per geometry; changing the bus voltage, current limit or speed range reuses them.

What FluxPathSim does not model is on the [limitations](limitations.md) page.
