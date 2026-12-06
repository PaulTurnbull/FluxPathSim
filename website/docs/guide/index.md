# FluxPathSim user guide

!!! note "Same text as the repository"
    This page is generated from [`docs/USER_GUIDE.md`](https://github.com/PaulTurnbull/FluxPathSim/blob/main/docs/USER_GUIDE.md) in the source repository, which is the
    master copy (version 1.1.1).

FluxPathSim is a design aid for **permanent magnet synchronous motors** with interior (IPM) or surface (SPM) magnets on
an inner rotor. From about 30 inputs it
predicts the time-averaged torque, power and efficiency of a motor over its whole torque-speed range, in seconds,
with a nonlinear magnetic equivalent circuit (MEC). This guide covers using the program. How the model works,
how accurate it is and where its limits are: [theory manual](../theory/index.md). Building the executable:
[BUILD.md](https://github.com/PaulTurnbull/FluxPathSim/blob/main/docs/BUILD.md).

Contents: Acronyms and abbreviations · 1 What it is for · 2 Installing and starting · 3 A first run in five minutes · 4 The window ·
5 Entering a design · 6 Running · 7 Reading the results · 8 Tools · 9 Files · 10 Materials · 11 Scripting ·
12 Accuracy in brief · 13 Troubleshooting · 14 Glossary

---

## Acronyms and abbreviations

This guide assumes no background in electromagnetics or motor design. The acronyms and abbreviations it uses are explained here in plain terms; section 14 (Glossary) defines further terms such as base speed, saliency and the symbols for flux linkage and inductance.

**Motors and how they are driven**

| Abbreviation | Meaning |
|---|---|
| PM | **Permanent magnet.** A magnet that stays magnetized on its own, with no current needed. |
| PMSM | **Permanent magnet synchronous motor.** The rotor carries permanent magnets and turns exactly in step ("in synchronism") with the rotating magnetic field set up by the currents in the stator windings. |
| IPM, IPMSM | **Interior permanent magnet (synchronous motor).** The magnets are buried in slots inside the rotor's steel rather than glued to its surface. The steel around them lets the rotor produce extra *reluctance torque* (see Saliency in section 14) on top of the magnet torque. |
| SPM | **Surface permanent magnet.** The magnets sit on the outside surface of the rotor, often held by a sleeve. Simpler than IPM, with little or no reluctance torque. |
| d, q (d-axis, q-axis); id, iq; dq | **Direct and quadrature axes.** Two reference directions that turn with the rotor: d points along the magnets' flux (the centre of a pole), q lies 90 electrical degrees away (between poles). Describing the three AC phase currents by their d and q parts (id, iq) turns them into two steady numbers, which makes the motor much easier to analyse and control. λd, λq (or lambda_d, lambda_q) are the flux linkages along the two axes. |
| MTPA | **Maximum torque per ampere.** For a given current size, the split between id and iq (the current angle) that gives the most torque. A drive follows this at low and medium speed because it delivers the torque with the least current, so the least heating in the windings. |
| FW | **Flux weakening** (also field weakening). As speed rises, the voltage the magnets induce in the windings (the back-EMF) rises with it, until it reaches what the supply can deliver. Beyond that *base speed* the drive adds negative id, which opposes the magnets' flux and holds the voltage down, trading torque for more speed. |
| MTPV | **Maximum torque per volt.** At very high speed the available voltage, not the current, is what limits torque. The drive then chooses the current that gives the most torque for the voltage it has, and the current falls below its maximum. |
| EMF, back-EMF | **Electromotive force,** i.e. an induced voltage. The *back-EMF* is the voltage the spinning magnets generate in the motor's own windings. It grows in proportion to speed and pushes back against the supply, which is why a motor runs out of voltage at high speed. |
| EM torque | **Electromagnetic torque:** the torque produced magnetically inside the motor, before friction, windage and iron losses are subtracted to give the shaft torque. |
| AC | **Alternating current:** current (or voltage) that reverses direction many times a second, as in a motor's phase windings. *AC copper loss* is extra heating in the conductors that appears only at frequency, because the current crowds into parts of the conductor instead of spreading evenly. |
| DC, DC bus | **Direct current:** current that flows one way only. The *DC bus* is the battery or rectified supply that feeds the inverter; its voltage (Vdc) caps the voltage the motor can be given. A *DC B-H curve* is a steel's magnetization curve measured with a slowly changing field. |
| PWM | **Pulse-width modulation.** The inverter builds the AC phase voltages by switching the DC bus on and off thousands of times a second and varying the width of the pulses. The switching ripple adds some extra iron loss in the motor. |
| SVPWM | **Space-vector pulse-width modulation,** the usual PWM scheme for three-phase inverters. In its *linear range* the output voltage follows the command exactly, up to a peak phase voltage of Vdc / √3; beyond that (*overmodulation*, *six-step*) it does not, and FluxPathSim does not model those modes. |
| rms | **Root mean square:** the *effective* value of an alternating quantity, the DC value that would cause the same heating. For a sine wave, rms = peak / √2 (about 0.707 × peak). |
| rpm | **Revolutions per minute,** the speed unit used throughout. |

**Magnetics and analysis**

| Abbreviation | Meaning |
|---|---|
| MMF | **Magnetomotive force:** the "push" that drives magnetic flux around a path, as voltage drives current around an electric circuit. A coil makes an MMF equal to its turns × its current (ampere-turns); a permanent magnet behaves like a built-in MMF source. The MMF *drop* across a piece of steel or air is how much of that push it uses up. |
| MEC | **Magnetic equivalent circuit,** the method at the heart of FluxPathSim. The motor's magnetic paths are drawn as a circuit: lumps of steel and air become *reluctances* (magnetic resistances), magnets and coils become MMF sources, and magnetic flux plays the part of current. Solving this network takes milliseconds, against minutes for FEA, at some cost in detail. |
| B-H curve | Not an acronym: a material's magnetization curve, flux density B (in tesla) against magnetizing field H. It shows how easily a steel carries flux and where it *saturates* (stops accepting much more flux). |
| FEA | **Finite element analysis:** a detailed computer method that divides the motor's cross-section into many thousands of small triangles and solves the magnetic field in each. Accurate but slow (minutes per operating point); used here as the reference that FluxPathSim is checked against. |
| FEMM | **Finite Element Method Magnetics,** a free FEA program by David Meeker (femm.info). FluxPathSim can export a design as a FEMM model. |
| AGE | FEMM's **air-gap element,** which lets the rotor be turned to any angle without redrawing the mesh. |

**Materials**

| Abbreviation | Meaning |
|---|---|
| NdFeB | **Neodymium-iron-boron,** the strongest common permanent-magnet material ("rare-earth" magnets). |
| AISI, EN, NO | Steel-grade naming: **AISI** = American Iron and Steel Institute (grade M19-29G); **EN** = European Norm, the European standard (grade M270-35A); **NO** = non-oriented electrical steel, magnetically the same in every direction in the sheet, as motors need (grades NO27-1450H, NO20-1200H). |
| N42SH, N38UH, N28EH, Y30BH | Magnet grade codes. For NdFeB, N + number is the strength class and the letters the temperature class (SH, UH, EH: higher letters tolerate more heat). Y30BH is a ferrite (ceramic) grade: cheaper and weaker. |

**Files and software**

| Abbreviation | Meaning |
|---|---|
| CAD | **Computer-aided design:** drawing and 3-D modelling software (AutoCAD, SolidWorks, Fusion and so on). |
| DXF | **Drawing Exchange Format,** AutoCAD's plain-text file format for 2-D drawings, readable by nearly all CAD programs and laser or waterjet cutting services. |
| R12, ASCII | **AutoCAD Release 12,** an old DXF version that every CAD program reads; **ASCII** (American Standard Code for Information Interchange) means the file is plain text. |
| JSON | **JavaScript Object Notation,** a plain-text data format. Design files (`*.ipm.json`) and one report type use it. |
| CSV | **Comma-separated values,** a plain-text table that any spreadsheet opens. |
| PDF, PNG, SVG | File formats: **Portable Document Format** (reports), **Portable Network Graphics** (images), **Scalable Vector Graphics** (images that stay sharp at any size). |
| API | **Application programming interface:** the set of Python functions (`fluxpathsim.api`) that scripts use to drive the program. |
| %APPDATA% | The Windows folder for each user's program settings (usually `AppData\Roaming` inside your user folder). |
| `$INSUNITS` | The setting inside a DXF file that states its drawing units. |
| SI | **International System of Units** (metre, kilogram, second, ampere, tesla, ...). |

**Names and labels**

| Abbreviation | Meaning |
|---|---|
| Ref-V, Ref-I, Ref-H, Ref-W, Ref-S | Names of the built-in reference designs (templates), not acronyms; section 9 describes each. |
| CP8, CP11, CP-E; D124 and similar | Project bookkeeping. **CP** = checkpoint, a numbered development milestone at which the program was tested; **D** numbers are entries in the design decisions log (`DECISIONS.md`). You do not need them to use the program. |

**Units**

| Unit | Meaning |
|---|---|
| A | ampere, unit of current |
| V | volt, unit of voltage |
| W | watt, unit of power (1 kW = 1000 W) |
| N m | newton-metre, unit of torque |
| T | tesla, unit of magnetic flux density B (how concentrated the flux is). Motor steel saturates at about 1.8-2 T |
| Wb, mWb | weber (milliweber), unit of magnetic flux and of flux linkage |
| H, mH, μH | henry (milli-, micro-), unit of inductance |
| Hz | hertz, cycles per second (frequency) |
| ohm | unit of resistance |
| degC | degrees Celsius |

## 1. What it is for

Use it to size a motor and compare alternatives early in a design: how much torque a rotor and stator of given
dimensions deliver at a current, where the torque-speed envelope falls at a bus voltage, how a change to the
magnets, bridges, turns or air gap moves torque, power, base speed and efficiency, and whether teeth, bridges or
magnets are pushed too hard.

It covers:

- Rotors with one flat magnet per pole (**bar**, "I"), a **V** of two magnets per pole or two V layers
  (**double V**), from synchronous reluctance (empty magnet slots) to a full IPM; and **surface magnets** (arc
  magnets, radial or parallel magnetization, optional retaining sleeve). Inner rotors only.
- Three-phase stators with distributed integral-slot windings or fractional-slot tooth-coil windings in round wire
  (one or two coil sides per slot, parallel-sided teeth, flat-bottom slots), or bar (hairpin) windings of 1-6 hairpin
  layers in parallel-sided slots with tapered teeth.
- Steady sinusoidal operation: MTPA (or id = 0), flux weakening and MTPV under a current limit and one DC-bus
  voltage.
- Export of a design as a FEMM model (`.fem`) for finite-element checks and of its lamination outlines as DXF
  for CAD, and a winding wizard that works out the series turns from coils, turns, paths and wire or bars.
- Losses: copper, stator iron, rotor iron (approximate), friction and windage.

It does not predict torque ripple or cogging, transients, short circuits, temperatures, stresses (a rotor
surface-speed rule of thumb warns at high speed, section 7.2) or noise; magnet eddy-current loss and the AC copper loss of round wire are left out (bar windings include theirs); and it does not model overmodulation, six-step
operation or a bus voltage that changes with the operating point. A final design should still be checked with
finite-element analysis (FEA). Accuracy on the designs validated so far is summarised in section 12.

## 2. Installing and starting

**With Python, from PyPI.** `pip install "fluxpathsim[gui]"`, then `fluxpathsim` starts the window (any system with
Python 3.11 or later).

**The executable (no Python needed).** Unzip `FluxPathSim-<version>-win64.zip` anywhere and double-click
`FluxPathSim\FluxPathSim.exe`. If Windows says "Windows protected your PC", click **More info > Run anyway** (the program
is not code-signed; every release lists SHA-256 checksums, releases made since the repository became public also
carry signed build-provenance attestations, and the README's *Installing and verifying* shows how to check that a
download is the published build). A start-up window with a status line appears at once; the first start can take 10-20 s while Windows
checks the new files, later starts are quicker. `--startup-timing` writes the time of each start-up stage to
`startup_timing.txt` in the settings folder (useful when reporting a slow start). `FluxPathSim-console.exe` is the same program with a console
window that keeps error messages visible; `FluxPathSim-console.exe --self-test` checks the installation in about
20 s and ends with "Self-test passed.".

**From the source folder (development).** Run `SETUP.bat` once, then double-click `FluxPathSim.bat`
([INSTALL.md](https://github.com/PaulTurnbull/FluxPathSim/blob/main/docs/INSTALL.md) has the details and the manual steps). `python -m fluxpathsim_gui --self-test` checks the
installation the same way.

Either way, a design file can be given on the command line or dropped onto the program:
`FluxPathSim.exe "my motor.ipm.json"`.

## 3. A first run in five minutes

1. Start the program. It opens on the **traction motor template** (Ref-V, the 2004 Toyota Prius motor).
2. Look at the **Design** page: inputs on the left in five tabs (Rotor first: it holds the pole count, which both
   drawings need), the cross-section on the right. Hover over the
   drawing: it names the region and the input that sets it. Click a magnet: the Rotor tab opens on the magnet
   inputs.
3. Press **Run** (toolbar, or F5). A progress bar shows the flux maps being computed, about 10 s. The
   **Results** page opens.
4. **Summary** tab: the rated point (corner point: MTPA at the maximum current, at base speed), a typical
   traction point, base speed, maximum power, machine parameters and the design checks with coloured lights.
5. **Torque-speed** tab: maximum torque and power against speed, with the flux-weakening and MTPV ranges shaded.
6. Go back to the Design page (Ctrl+1), change the magnet thickness on the Rotor tab, and press F5 again. The
   new results replace the old; while the inputs differ from the last run the Results page shows an
   "out of date" banner.
7. **File > Export report...** saves a one-page PDF (or JSON, CSV).

To start your own design, **File > New from template** and edit, or **File > New blank design** and fill every
field marked as required.

## 4. The window

The window has two pages, chosen by the tabs at the top (or Ctrl+1 / Ctrl+2):

- **Design**: the inputs (left) and the live cross-section (right).
- **Results**: Summary, Torque-speed, Flux maps, Losses and MEC network tabs. It opens by itself after a run.

**Toolbar:** New (the arrow gives the templates), Open, Save, Run, Cancel, Export report, Compare, Sweep, and the
**Units** box (mm or inch for lengths; everything else is SI).

**Menus:** File (New blank design, New from template, Open, Open recent, Save, Save As, Export report, Exit),
Run (Run, Cancel run), View (Design, Results, MEC network, Errors and warnings), Tools (Compare designs, Parameter
sweep), Help (About).

**Keyboard:** Ctrl+N new, Ctrl+O open, Ctrl+S save, F5 run, Esc cancel, Ctrl+1 Design,
Ctrl+2 Results, Ctrl+3 MEC network.

**Status bar:** whether the inputs are valid (or how many errors), the number of warnings, whether this design's
flux maps are already cached (a re-run then takes about 2 s), the last run time, and "results out of date" when
the inputs have changed since the last run. **Click it** to open the **Errors and warnings** panel, which lists
every issue; double-click an issue to go to its input.

**Title bar:** the design name, with an asterisk while there are unsaved changes. Closing, opening or starting a
new design with unsaved changes asks whether to save.

**Geometry pane** (Design page): *View* = One pole, Modelled sector (the part of the motor the MEC solves) or
Full motor; *Colour* = Material, MEC regions, B at no load, B at rated point (the last two after a run, with a
flux-density colour bar). It redraws a fraction of a second after every valid change. The small toolbar above
the drawing zooms, pans and saves the picture; zoom and pan are kept while you type. Hover shows the region and
its input; a click selects that input.

**When part of the motor is not drawn** (a rotor that no longer fits a new bore, a slot too shallow for the bars),
the drawing says which part is missing, and a list under it gives each problem with links to **every input that can
fix it** — the input the error is on first, in bold, then the others, most likely first. Click a link to go to that
input. See *Getting a design to draw* in section 5.2.

## 5. Entering a design

### 5.1 Conventions

- **Lengths** in mm (or inch with the Units box; the file always stores mm). Angles in degrees.
- **Currents are entered and shown as rms** phase current. The design file stores them as **peak** values
  (x sqrt 2), and the engine works in peak values throughout; reports and the Summary give both where it
  matters.
- **Temperatures** in degC. Voltage: the DC-bus voltage in V.
- The current angle gamma is measured from the +q axis towards -d: id = -I sin gamma, iq = I cos gamma.
  Positive torque is motoring.

### 5.2 How fields behave

- Each input shows its symbol and unit; the tooltip gives its definition and a typical range. Fields and units sit
  at the same place on every tab, so nothing moves when you switch tabs; rows are shaded alternately, and the row
  you are editing is highlighted with its label in bold (D136).
- **Red outline** = error, with a one-line reason under the field ("magnet pocket intersects shaft"). Errors
  block **Run** but never block typing: you can pass through invalid states while editing.
- **Amber outline** = warning: the run is allowed, but have a look (for example wire fill above 75 %).
- **Getting a design to draw.** An error that stops the stator, the rotor or the bars from being drawn is shown
  on its input in red as above, with a second line *Also adjustable: ...* naming the other inputs that can fix
  it. Those other inputs get a **dashed red-violet outline** and a **▸ marker** on their label, with a short line
  *Can fix the drawing problem on ...*; the tooltip gives the full message. A tab holding such inputs (and no
  errors of its own) shows an **information badge**. The usual case: change the bore and a rotor from a template
  no longer fits; the Rotor tab then marks the magnet depth, V angle, slot width and thickness to adjust. If the
  input the error is on is a derived default (empty tooth width, yoke height or shaft diameter), the message says
  so: tick Override to set it yourself.
- Text that is not a number is kept as typed and marked, so a slip of the finger does not lose the value.
- **Derived values** are shown greyed under each tab (slot depth, winding factor, wire gauge, Rs, current
  density, Carter coefficient, magnet Br at temperature and more). Some have an **Override** check box: tick it to
  enter your own value, untick to go back to the derived one. Inputs that may be left **empty** (tooth width,
  yoke height, shaft diameter, coil pitch) show their default.

### 5.3 The inputs

The rotor parameters are easiest to read from the sketch below (`S4_rotor_parameters.png`), drawn by the program
for a V rotor; a bar rotor is the same with the two magnets merged into one flat magnet (V angle 180 deg).

![Rotor parameter definitions](S4_rotor_parameters.png)

The tabs are in the order Rotor, Stator, Winding, Materials, Operating. The **pole count** is on the Rotor tab,
right after the topology, so the cross-section draws correctly from the start; it is stored with the winding in
the design file.

Within the Rotor and Stator tabs the inputs that decide whether the cross-section can be drawn come first. **Rotor
tab:** topology, pole count, the **rotor outer diameter Dr** and the air gap g (calculated, see below), then each
magnet layer from the rotor surface inwards — depth
dm, V angle, slot width wm, thickness lm — then bridge, center post and shaft; the fill fractions and the
magnetization, which do not change the outline, come last. A double V lists the outer layer, then the inner layer.
**Stator tab:** Dso, Dsi, g (calculated), Q, the slot choice, then yoke height, tooth width (or slot width for bars), tooth tip
and slot opening; liner and stack length last. The tables below keep the grouping by topic.

**Stator**

| Input | Symbol | Meaning and guidance |
|---|---|---|
| Stator outer diameter | Dso | mm |
| Stator bore diameter | Dsi | mm. Changing it keeps the rotor diameter Dr and changes the gap |
| Stack length | L | mm, active iron length |
| Number of slots | Q | must suit the pole count and a balanced 3-phase winding (checked) |
| Air-gap length | g | mm, typical 0.3-1. **Calculated**, shown greyed on the Stator and Rotor tabs: g = (Dsi - Dr) / 2. Set it by changing Dr (Rotor tab) or Dsi |
| Tooth width | wt | mm, parallel-sided teeth. **Empty** = sized for about 1.6 T in the tooth at no load |
| Stator yoke height | hy | mm, measured at the slot centre. **Empty** = sized for about 1.4 T at no load |
| Slot opening | bso | mm, typical 1.5-4; default 2.5 |
| Tooth-tip height | hto | mm, typical 0.5-2; default 1.0. The slot wedge then runs at 30 deg to the tooth sides |
| Slot and conductor | | **Round wire** (trapezoidal slot, parallel teeth; default) or **Bar / hairpin** (parallel-sided slot, tapered teeth) |
| Slot width (bar slots) | bs | mm, parallel slot width. **Empty** = the round-wire slot's width at the tip level with the default tooth width |
| Slot liner thickness (bar slots) | tl | mm, default 0.25; on both slot walls, the bottom and the top of the bar stack |
| Carter coefficient (override) | kc | derived exactly from the slot opening and gap |

**Round wire:** parallel-sided teeth, the slot opening down to the tip height, 30 deg wedges, a trapezoidal winding
area and a flat bottom. **Bar / hairpin:** the same opening, tip and 30 deg wedge, then a parallel-sided slot of
width bs to a flat bottom, so the teeth taper outwards; the tooth width input is not used (the derived values give
the narrowest tooth width, at the top of the slot, and the width at the slot bottom). The sketch below
(`S5_bar_slot_parameters.png`) shows the bar-slot inputs. Round-bottom slots are not modelled.

![Bar-slot parameter definitions](S5_bar_slot_parameters.png)

The *Slot and conductor* choice is also the first row of the Winding tab, so you can switch between round
wire and bars from either tab. Going back to round wire restores the Nph you had before switching to bars.

**Rotor diameter and air gap.** The window asks for the stator bore Dsi (Stator tab) and the rotor outer
diameter Dr (Rotor tab), as they appear on a drawing, and calculates the air gap g = (Dsi - Dr) / 2, shown greyed
on both tabs. Changing the bore keeps the rotor, so a rotor never changes size because the stator did. The design
file still stores Dsi and g (older files open unchanged), and scripts set g as before; the parameter sweep offers g
(the bore held, the rotor follows) and Dsi (the gap held), not Dr.

**Rotor**

| Input | Symbol | Meaning and guidance |
|---|---|---|
| Rotor topology | | **Bar (I)**: one flat magnet per pole. **V**: two magnets per pole in a V opening towards the air gap. **Double V**: two V layers per pole (below). **Surface magnets (SPM)**: arc magnets on the rotor surface (below) |
| Pole count | 2p | even; one magnet (bar) or one V per pole. Also sets the winding layout |
| Rotor outer diameter | Dr | mm; must be smaller than the stator bore Dsi. The air gap follows: g = (Dsi - Dr) / 2. Surface magnets: the diameter over the magnets, or over the sleeve if there is one |
| Magnet thickness | lm | mm, in the magnetisation direction |
| Magnet slot width | wm | mm, per magnet piece (V: each of the two). The magnet is fill x wm wide, centred in its slot |
| Magnet fill fraction | kmf | 0-1, default 1 (slot full). Less than 1 leaves air at both ends of the slot; **0 = synchronous reluctance** (empty slots; then enter wt and hy, which are otherwise sized from the magnet flux) |
| V angle (V only) | alpha | deg between the two magnets' long axes, opening towards the gap, typical 110-160; 180 = flat |
| Magnet depth | dm | mm from the rotor surface to the magnet's **outer top corner** (the end of the magnet face nearest the gap); at least the bridge thickness tb (dm = tb is allowed and often best) |
| Bridge thickness | tb | mm, iron between the end air pocket and the rotor surface, typical 0.5-1.5. Thin bridges leak less magnet flux but are weaker mechanically (stress is not checked) |
| Centre post width (V only) | tc | mm, iron post on the d-axis between the two magnets' inner corners; 0 = no post (the magnets meet) |
| Shaft diameter | Dsh | mm. **Empty** = 0.3 x rotor diameter |

The end air pocket of each magnet runs from the magnet's end face radially up to the bridge. The program checks
that pockets do not overlap each other or the shaft, and that the bridges, post, q-axis rib and the iron under
the pockets are at least 0.3 mm. A **warning** (not an error) appears when a bridge, a centre post or the double-V
channel is thinner than 3 x the lamination thickness of the chosen steel (1.08 mm for 0.36 mm M19): stamping a
section that thin becomes unreliable, so plan on laser or wire cutting or a thicker section.

**Double V.** Topology *Double V* puts two V layers in each pole, each defined
exactly like the single V above (sketch `S6_double_v_parameters.png`, after this paragraph). The outer layer (nearer the gap) uses
the single V's inputs lm1, wm1, alpha1, dm1, tc1; the inner layer has its own lm2, wm2, alpha2, dm2, tc2. dm2 is
the depth of the *inner* layer's outer top corner below the surface, so each layer's end pockets rise to their own
bridges. The bridge thickness tb and the magnet fill are shared; tb2 and kmf2 (empty = the same as the outer layer)
set them separately for the inner layer. The inner layer must reach the surface outside the outer layer's bridges,
and the iron channel between the layers must be at least 0.3 mm everywhere (the Rotor tab shows its thinnest
point). Switching from a V keeps your V as the outer layer and starts the inner layer as a guess to adjust.  A
double-V design runs like any other (template *Traction motor, hairpin, double V (Ref-W)*); against FEMM it met
all the accuracy bands at CP-E (D124).

![Double-V rotor parameter definitions](S6_double_v_parameters.png)

**Surface magnets (SPM).** Topology *Surface magnets (SPM)* puts one arc magnet per pole on the surface of the rotor
lamination, under an optional non-magnetic retaining sleeve (template *Small SPM servo (Ref-S)*). Its inputs replace
the interior-magnet ones:

| Input | Symbol | Meaning and guidance |
|---|---|---|
| Magnet thickness (radial) | hm | mm, radial thickness of each arc magnet, typical 2-8 |
| Magnet pole-arc fraction | alpha_p | magnet arc / pole pitch, typical 0.65-0.9; 1 = the magnets touch (a closed ring). A warning appears when neighbouring magnets are less than 0.5 mm apart |
| Magnetization | | **Radial**: along the radius at every point of the arc. **Parallel**: along the pole axis (typical of loaf-shaped and many pressed arc magnets; slightly less flux, a more sinusoidal field) |
| Retaining sleeve thickness | ts | mm, glass or carbon fibre, or stainless steel, over the magnets; 0 = none (bonded magnets). It is non-magnetic, so it adds to the magnetic gap |
| Shaft diameter | Dsh | as above |

The air gap g is the mechanical clearance to the sleeve (or to the magnets without one): enter the rotor outer
diameter Dr over the sleeve (or the magnets), and g = (Dsi - Dr) / 2. The lamination ends under the magnets, at Dsi - 2 (g + ts + hm); the DXF export draws
that circle and the magnets. The magnets sit in the gap, so the stator sees a magnetic gap of g + ts + hm / mu_r and
the Carter coefficient is worked out for it (the Rotor tab shows both). Ld and Lq are nearly equal by design, so
the reluctance torque is small and the MTPA line lies close to id = 0; the flux maps of an SPM design therefore
reach id = +0.1 Imax, and the reluctance-torque check is information rather than a warning. Magnet eddy-current
loss, still not modelled, matters more here: the magnets face the slot harmonics directly, so high-speed efficiency
reads high (a design check says so).

**Winding**

| Input | Symbol | Meaning and guidance |
|---|---|---|
| Series turns per phase | Nph | Nph x a must be a multiple of the coils per phase (checked). Bar windings: set automatically, Nph = Q x 2 x hairpin layers / (6 a), and shown greyed |
| Coil sides per slot (round wire) | | 1 (single layer) or 2 (double layer; default). In a tooth-coil winding the two coil sides in a slot often belong to two phases |
| Hairpin layers (bar slots) | Lh | rows of hairpins, 1-6 (default 2): each layer puts 2 bars in every slot, so conductors per slot = 2 x layers, whatever their phases |
| Bar width / height (bar slots) | wb, hb | mm, copper size. **Empty** = width: slot width less liner and enamel; height: the bars fill the slot depth below the wedge |
| Bar enamel per side (bar slots) | te | mm, default 0.12 |
| Hairpin straight leg out of the core (bar slots) | lext | mm, each end, before the legs twist. **Empty** = 2 x insulated bar width + 2 mm |
| Weld-end allowance per hairpin (bar slots) | lweld | mm, default 10: the two stripped leg ends and the welded joint |
| Coil pitch | y | in slots. **Empty** = the best pitch for Q and 2p (1 for a tooth-coil winding; full pitch for bar windings, so each slot holds one phase). A shorter pitch on a bar winding puts two phases in some slots and gives a warning |
| Parallel paths | a | default 1; must divide the coils per phase |
| Slot fill factor | kfill | copper area / winding area, typical 0.3-0.55, default 0.40. The upper limit for the wire choice (round wire only) |
| End-turn length (override) | lend | mm per side, derived from the coil span (bars: the mean of the crown and weld ends) |
| End-winding leakage coefficient (override) | lambda_e | empty = 0.3 for round wire, 0.12 for hairpins; L_end is proportional to it |
| Phase resistance (override) | Rs | ohm at the winding temperature, derived from the wire |
| Wire size per strand (override) | AWG | whole or half AWG size 10-40; empty = chosen from kfill |
| Strands in hand (override) | n_s | strands forming one conductor (turn), 1-200; empty = chosen from kfill |

**Bar (hairpin) windings:** each hairpin is one turn; its two legs sit in the two bars of one hairpin layer, in
slots one coil pitch apart, joined by the crown at one end of the stack. Every hairpin layer repeats the double-layer
pattern (the same coil pitch for all layers), so the winding factors are those of a double-layer winding. The bars
sit on the slot bottom, position 1 nearest the opening; the derived values show the bar size, the radial build
against the slot depth, the copper fill, Rs and the current density. Errors name the input when the bars do not fit.
**End turns:** at both ends the legs leave the core straight (lext), then twist by half the coil span each at the
angle that keeps neighbouring legs one bar width plus 1 mm apart; the crown end adds the U-turn, the weld end the
weld allowance. The derived values show the end length per hairpin at each end, the twist angles and the axial
height of each end winding beyond the core. **AC copper loss:** at speed the bars carry eddy currents from the slot
leakage field, worst in the bars nearest the slot opening. The program raises the in-slot resistance by Dowell's
factor at the electrical frequency (end turns at DC), so copper loss, voltage drop, efficiency and the envelope
include it; the derived values show the factor at maximum speed, and a run reports it among the design checks.
More, thinner hairpin layers lower it. The winding wizard (section 8) has a bar-winding mode with a diagram of both
ends, and the FEMM export draws each bar as its own block.

The winding layout is laid out automatically (star of slots, 60 deg phase belts). The wire is chosen from round
magnet wire in AWG sizes 10-40, up to 20 strands in hand, none thicker than AWG 14, filling at least 90 % of the
copper area the fill factor allows. The derived values show the gauge, strands, achieved fill, current density at
Imax and Rs. **To use the wire as wound**, tick the wire size and / or strands overrides (or set them in the winding
wizard): given one, the program picks the other to fit kfill; given both, the wire is used as entered. kfill then
becomes a check: a warning when the copper fill exceeds it, an error when the insulated wire cannot fit in the
slot. The **Winding wizard...** button at the top of the Winding tab opens the wizard (section 8).

**Materials**

| Input | Symbol | Meaning and guidance |
|---|---|---|
| Lamination grade | | M19-29G, NO27-1450H, NO20-1200H, M270-35A (section 10) |
| Stacking factor | kst | typical 0.92-0.98, default 0.96 |
| Magnet grade | | N42SH, N38UH, N28EH, Y30BH (ferrite) |
| Magnet temperature | Tm | degC, default 100. Br and the coercivity follow the grade's temperature coefficients |
| Conductor | | copper or aluminium |
| Winding temperature | Tw | degC, default 120, for Rs |
| Iron-loss harmonic factor | kh_fe | multiplies the stator iron loss for PWM and slotting harmonics; typical 1.2-2, default 1.5 |
| Friction and windage coefficient (override) | k_mech | W per (1000 rpm)^2: P = k (n / 1000)^2. Empty = scaled from the rotor size (fitted to the Prius) |

**Operating**

| Input | Symbol | Meaning and guidance |
|---|---|---|
| DC-bus voltage | Vdc | V |
| Max phase current | Imax | **A rms** (stored as peak). Sets the current limit and the flux-map range (1.2 x Imax) |
| Max modulation index | mmax | fraction of the SVPWM linear limit, default 0.95. The peak phase voltage limit is Vmax = mmax Vdc / sqrt 3 |
| Maximum speed | nmax | rpm |
| Speed points | Nn | points from 0 to nmax on the torque-speed curve, default 50 (the efficiency and loss maps have their own resolution, below) |
| Explicit speed list | n_list | rpm, comma-separated; replaces the range when given |
| Control mode | | **Envelope** (MTPA + flux weakening + MTPV: the maximum torque at each speed), **id = 0, field weakening above base speed** (iq only up to base speed, then just enough -id to hold the voltage; the usual surface-magnet drive, D127) or **Fixed current and angle** |
| Fixed current, angle | I, gamma | for the fixed mode: A rms and degrees from +q |

**Run settings** (also on the Operating tab; kept in your preferences, not in the design file):

| Setting | Choices | Meaning |
|---|---|---|
| Flux-map grid | 11, 15, 21, 31, 41 | points in id and in iq; default 21. Finer is slower (time grows with the square) |
| Rotor positions | 1, 3, 5, 7 | positions averaged over the ripple period; default 5. Odd counts only (even counts alias the slot ripple) |
| Small flux map for surface magnets | on / off | surface-magnet rotors only: a 5 x 7 grid in place of the grid above (about 1 s; within 0.1 % of 21 x 21 on Ref-S, D127); default on |
| Efficiency and loss maps | on / off | default on; the maps over the whole region under the torque-speed curve (D135) |
| Map resolution | Coarse (20 x 20), Fine (50 x 50) | speeds x torque levels; coarse under a second, fine a few seconds |
| Back-EMF speed | rpm | speed at which the no-load back-EMF is reported, default 1000 |

The defaults (21 x 21, 5 positions) change torque by under 1 % when refined further; 15 x 15 with 3 positions is
about three times faster and good for quick exploration (1-2 % coarser).

**Name, description, source** at the top of the input pane are free text, shown in the title bar and reports.
Use "source" to record where the data came from.

## 6. Running

**Run** (F5) is enabled when the inputs have no errors. A run:

1. computes the **flux maps**: the MEC is solved at every grid current (id, iq) and rotor position, about
   2200 nonlinear solves at the defaults, typically 6-8 s;
2. computes the no-load back-EMF, the torque-speed envelope (or the fixed points), the losses and the design
   checks, about 1-2 s;
3. the efficiency and loss maps (on by default; under a second at the coarse resolution).

**Cancel** (Esc) stops the flux maps between solves; the envelope and efficiency-map stages finish first.

**Caching.** Flux maps are kept for the session, keyed by everything that changes them. Changing only the
operating inputs other than Imax (bus voltage, modulation index, speeds, control mode), the two loss inputs
(harmonic factor, friction and windage) or the name re-uses them, and a run takes about 2 s; the status bar says
"Flux maps cached". Anything else (geometry, winding, materials and temperatures, the Carter, end-turn and Rs
overrides, Imax, the map settings) recomputes them.

While the inputs differ from the last run, the Results page shows an **out-of-date** banner and keeps the old
results for comparison until you run again.

## 7. Reading the results

### 7.1 Summary

| Block | Contents |
|---|---|
| Rated point | The **corner point: MTPA at Imax, at base speed**. Speed, shaft and EM torque, shaft power, current rms / peak, current angle, id / iq, line-line voltage (rms), power factor, efficiency |
| Typical point | A part-load traction point: the MTPA torque at Imax / 3, at 1/3 of the maximum speed, reached at minimum current: speed, torque, power, current, angle, region, voltage, power factor, efficiency |
| Envelope | Base speed (the highest speed at which the rated torque is still available), maximum power and the speed where it occurs (usually above base speed, in flux weakening, so higher than the rated point's shaft power), peak efficiency (with the efficiency map) |
| Machine parameters | psi_m (magnet flux linkage at no load), psi_d0 at the rated iq (magnet flux linkage under q-axis load), apparent Ld / Lq at the rated point, saliency Lq / Ld, small-current Ld, characteristic current psi_m / Ld, Rs, end-winding leakage inductance |
| Back-EMF | No-load line-line back-EMF at the back-EMF speed: fundamental and waveform rms, waveform peak |
| Mass (active parts) | Stator steel (teeth + yoke), rotor steel (lamination less pockets and shaft bore), winding conductor (copper or aluminium, including end turns), magnets, and the total. Laminations include the stacking factor; insulation, slot liners, leads, shaft, housing and bearings are not included. Also in the PDF / JSON / CSV reports, Compare and the sweep outputs |

**Shaft vs EM torque:** EM torque comes from the flux linkages; shaft torque subtracts the iron and mechanical
losses as a drag (P_iron + P_mech) / omega. Efficiency = shaft power / electrical input when motoring.

### 7.2 Design checks

Shown under the Summary with traffic lights: amber = warning, grey/blue = information, green = no issue. They are
flags, not errors.

| Check | When it appears | What to do |
|---|---|---|
| Saturation | Stator tooth or yoke peak B above 1.9 T at the rated point | Widen the teeth or yoke, or accept lower torque per amp and higher iron loss |
| Bridge | A bridge or the centre post below 1.8 T at no load: not saturated, so more magnet flux leaks through it than the model assumes | Thinner bridge, or check with FEA |
| Demagnetization | Lowest magnet flux density at id = -Imax (iq = 0) below the knee at the magnet temperature (warning), or within 0.1 T of it (information: the MEC gives the average over a magnet; its corners see more field) | Thicker magnet, higher-coercivity grade, lower Imax or temperature |
| Characteristic current | psi_m / Ld compared with Imax (information): below Imax means an MTPV region and in principle unlimited speed at constant power; above means a limited constant-power range | Design intent |
| Back-EMF | No-load line-line back-EMF peak at maximum speed above the bus voltage: if the inverter trips at speed, the motor generates uncontrolled into the bus | Fewer turns, less magnet, or protect the inverter |
| Reluctance torque | Reluctance torque below 5 % of the MTPA torque at Imax: the q axis is saturated, so torque hardly depends on the current angle and the MTPA angle is poorly defined (the MTPA line may wander or reach id = 0). Surface-magnet rotors: information only, giving the share and the MTPA angle (low saliency is by design) | Widen the q-axis path (rotor yoke under the magnets, q-axis rib), or lower Imax |
| Magnet eddy current (SPM) | Surface-magnet rotors (information): the excluded magnet eddy-current loss can be a large share at high speed | Segment the magnets, or check with a loss model or FEA |
| Loss notes | Iron flux density above the steel's loss table (loss extrapolated); losses left out of the model (magnet eddy current; round-wire AC copper) | Information |
| AC copper (bar windings) | The bars' in-slot AC resistance factor and the resulting phase resistance at maximum speed | Information: more hairpin layers (thinner bars) lower it |
| Rotor surface speed | The rotor surface speed at maximum speed, π × Dr × nmax / 60, above **100 m/s**: fatigue of the rotor laminations becomes a concern (warning). Above **120 m/s**: the rotor is at risk of structural failure (warning). A rule of thumb only, as the program does not calculate stresses | Above 100 m/s: add fillets (rounded corners) in the magnet slots and check the rotor with a structural FEA. Above 120 m/s: a structural FEA is required; consider a lower maximum speed or a smaller rotor. Surface magnets: the same limits apply to the sleeve and the magnet retention |

Input checks (geometry conflicts, winding divisibility, wire fill) appear on the fields themselves and in the
Errors and warnings panel before a run.

### 7.3 Torque-speed

Maximum shaft torque (and EM torque) and shaft power against speed, with the flux-weakening (FW) and MTPV ranges
as shaded bands, the base speed, the rated and typical points marked. In fixed mode the plot shows the fixed (I, gamma) points with current- and voltage-limit flags instead.

### 7.4 Flux maps

Contour plots of lambda_d and lambda_q over the (id, iq) plane, with torque contours, the MTPA trajectory, the
current limit and voltage-limit ellipses at chosen speeds, and the apparent Ld and Lq along the MTPA line. They
show the saturation and cross-coupling the envelope is built from.

### 7.5 Losses

Needs **Efficiency and loss maps** ticked in the run settings (the default). Left: a **loss map**, lines of
constant loss over the torque-speed plane inside the envelope (the **Loss shown** box picks total, copper, iron or
friction and windage), with the value at the rated point. Right: the **efficiency map** over the same plane, each
point run at minimum current, with the peak marked. Both use shaft torque and fill the whole region under the
torque-speed curve: at each speed the torque levels run from zero to that speed's maximum, and the speeds start at
standstill. Efficiency below 50 % (towards zero torque or zero speed, where it falls to zero) is grey. The map is
solved speed by speed (D135): at the coarse resolution it takes under a second, and agrees with a point-by-point
minimum-current search to within 0.04 points of efficiency.

### 7.6 MEC network

The magnetic circuit itself, drawn over the cross-section of the modelled sector: every branch coloured by flux
density |B| (same scale as the geometry colouring) or by type (iron, magnet, air leakage, bridge/post, air gap),
with line width proportional to its flux. Hover a branch for its flux, MMF drop, B, length and area. Choose the
operating point (no load, rated point, typical point, any envelope point by speed, or the demagnetization check)
and the rotor position. No load works before a run. A branch that joins the two edges of the modelled sector (the
sector repeats round the machine) is drawn as two pieces, each ending at an edge, so nothing is drawn outside the
modelled sector. This view is how to see *why* a design behaves as it does:
which teeth saturate, how much flux the bridges carry, where the q-axis flux goes.

### 7.7 Plot tools

Every plot has **Save plot...** (PNG, SVG or PDF) and **Copy data** (the numbers behind the plot as CSV, ready to
paste into a spreadsheet), plus Matplotlib's zoom and pan.

## 8. Tools

**Export report** (File menu or toolbar): **PDF** (one page, A4 landscape: rated point, envelope, machine
parameters, design checks, torque and power against speed, and the efficiency map when computed), **JSON**
(everything in the results object) or **CSV** (`_points.csv` the operating points, `_summary.csv` the headline
numbers, `_efficiency.csv` the efficiency map with its losses). Samples: `report_ref_v.pdf`, `report_ref_i.pdf`.

**Export FEMM model** (File menu): writes the design as a FEMM 4.2 magnetics model (`.fem`), ready to mesh and solve
in FEMM, to refine a design or to check a result by finite elements. FEMM itself is not needed to export. Choose:

- the **operating point**: no load; the rated point (MTPA at Imax: from the current results, or computed from the
  flux map); the typical traction point; given currents in A rms (id and iq, or I and gamma from the q-axis); or the
  demagnetization check (id = -Imax);
- the **rotor angle** in mechanical degrees (blank: pole 0's d-axis on the phase-A axis, the middle of the flux-map
  averaging positions). The phase currents are the instantaneous values at that angle;
- the **mesh**: coarse (quick look), normal, or fine (the validation mesh of the accuracy statement: about 108,000
  nodes and 2 minutes a solve on the Prius).

The model is the full machine, with the rotor drawn at angle 0 and turned by FEMM's air-gap element `AGE` to the
angle chosen. A side note `<name>.export.txt` beside the file records the point, currents, angle, mesh and versions,
says how to solve and how to read flux linkage and torque (and the sign conventions), and lists the MEC's own flux
linkages and torque at the same angle and currents for comparison. In FEMM: open the file, Analysis > Analyze (FEMM
meshes it first), then View Results. Bar (hairpin) stators are exported with each bar as its own copper block in its
phase circuit (one turn, sign by its direction), and the liner and the space round the bars as slot air; the thin
gaps between bars make the mesh finer in the slots, so solves take longer than for round wire.

**Export DXF** (File menu): writes the lamination outlines as a DXF drawing, to import the design into a CAD
program (extrude the profiles into stacks there) or to send laminations to a laser or waterjet cutter. ASCII DXF
with AutoCAD R12 entities only (LINE, ARC, CIRCLE), units mm, scale 1:1, so any CAD program or cutting service reads
it. Choose:

- the **parts**, each on its own layer: `STATOR_LAMINATION` (outer circle; bore and slots as one closed outline),
  `ROTOR_LAMINATION` (outer circle, magnet pockets as inner outlines, shaft bore), `MAGNETS`, and optionally
  `WINDING` (the coil-side areas) and `AXES` (lines along the d-axis of pole 0 and the phase-A axis);
- the **view**: the full machine, or one segment for a polar array in CAD: the stator over one slot pitch (tooth
  centreline to tooth centreline; array it Q times) and the rotor over one pole pitch (q-axis to q-axis; array it
  2p times);
- the **rotor angle** in mechanical degrees (default 0: pole 0's d-axis on +y, the same frame as the cross-section).

Every outline is closed and the outlines of a layer do not overlap, so they extrude directly. Arcs are true arcs:
the program stores outlines as finely sampled points, and the export fits circles back to them within 1 um, so the
bore, the outer edges and the bridges are not faceted. A side note `<name>.dxf.txt` lists the layers and the key
dimensions. **The outline is the magnetic design as modelled, not a manufacturing drawing**: corners are sharp where
tooling needs radii, and there is no keyway, interlock, rivet hole, weld groove, tolerance or kerf allowance; the
magnets are drawn at their nominal size, without clearance to the pocket. Add these in CAD before cutting.

**Winding wizard** (Tools menu, or the button on the Winding tab): works out the series turns per phase from classical winding data. Choose 1 or 2
coil sides per slot, the coil pitch in slots (blank: the default pitch), the turns per coil Nc and the parallel paths a; the
wizard shows, as you type, the coils per phase, the conductors per slot z, **Nph = coils per phase x Nc / a**, the
winding factors for the 1st, 5th and 7th harmonics, the wire the program chooses from the fill factor, the copper and
insulated fill, the current density at Imax and Rs, with the same divisibility rules as the error list (a must divide
the coils per phase). You may type the conductors per slot z instead of Nc (Nc = z for a single layer, z / 2 for a
double layer). A current density above 45 A/mm2 rms at Imax gives a warning: the maximum current can then be held for
only a few seconds.

- **Wire as wound**: enter the wire size per strand (AWG) and / or the strands in hand; blank = chosen from the fill
  factor. Apply writes them to the wire overrides (section 5.3), so kfill becomes a check.
- **Back-EMF constant Ke**: line-line rms volts per 1000 rpm (fundamental) for each choice, from one MEC no-load solve
  of the layout (about 0.2 s; at no load the flux linkage is exactly proportional to the turns, so every row follows).
  It agrees with a full run's back-EMF to about 0.2 %. Enter a **back-EMF target** to centre the first table on the
  Nph that meets it; the summary shows that Nph.

Two tables on the **Choices** tab list valid choices; double-click a row to use it:

- **Same series turns per phase** (or **nearest the back-EMF target**): other (Nc, a) pairs with about the design's
  Nph (or the target's), with Ke.
- **Same conductors per slot, different Nph** (reverse engineering): for z and z +- one turn per coil, every
  parallel-path count a, with Nph = Q z / (6 a), the torque-per-amp and back-EMF ratio to the current choice, J at Imax
  and Rs. When you measure an unfamiliar motor you can usually count the conductors in a slot but not see how the
  coils are connected; these rows have very different torque-speed curves (base speed roughly proportional to 1 / Nph),
  so compare their Ke with a measured back-EMF. Strands in hand count as one conductor.

The **Winding diagram** tab draws the winding: the star of slots (each slot's electrical angle, coloured by phase,
dashed for return sides, with the slot numbers on each spoke) and the developed winding over one repeating section
(each slot's conductor positions by phase and direction, the coils as arcs from go to return side, and how the coils
of a phase are connected: a parallel paths of coils per phase / a coils in series).

**Apply** writes Nph, layers, coil pitch, a and the wire to the Winding tab (the program stores Nph; Nc follows from
it).

**Bar (hairpin) windings.** For a design with bar slots the wizard opens in its bar mode. One hairpin is one turn, so
the choices are the **hairpin layers** (1-6, two bars per slot each), the **coil pitch** (blank: full pitch, one phase
per slot) and the **parallel paths a**, with the bar size (blank: the bars fill the slot) and an optional back-EMF
target. It shows z = 2 x layers, **Nph = Q x layers / (3 a)**, the winding factors, the bar, the copper fill, J at
Imax, Rs (DC at the winding temperature), the **AC factor** R_ac / R_dc of the in-slot length at base speed and at
maximum speed, Ke, whether the generated connection gives every parallel path the same EMF, and the pins it needs per
phase (standard, special with their number of shapes, I-pins) and the welds. The base speed is the
last run's, scaled to the chosen Nph (base speed goes roughly as 1 / Nph), when the results are up to date; otherwise
the wizard uses the speed at which the no-load back-EMF reaches the voltage limit, which lies above the base speed
(the label says which). The **Choices** table lists every (layers, a) for the pitch, nearest the design's Nph (or the
back-EMF target), with bar size, J, Rs, the AC factor at maximum speed, the paths and the special pins: more, thinner bars lower the AC
factor at the cost of fill. **Apply** writes the hairpin layers, pitch, a and the bar size (Nph follows).

The **Winding diagram (both ends)** tab draws phase A over the whole machine: each slot's bars side by side (position 1,
nearest the opening, on the left; solid = +, dashed = -; other phases grey), coloured by parallel path. The scheme
follows how hairpin stators are made: the twisting machine twists every leg of one slot position by the same amount
(neighbouring positions in opposite directions), so at the **weld end** (below) every weld of a hairpin layer has the
same span, w = Q / p - y slots (each leg twisted w / 2). Everything else happens at the **crown end** (above):
**standard pins** (thin arcs, span y), **special pins** (thick dashed, lettered: **S** a step to the next slot of the
phase belt, span y +- 1; **L** a layer change between neighbouring hairpin layers; **J** the jumper that reverses the
wave) and the **I-pins** (single-sided pins whose free ends are the phase leads A1, A2, ... and the star-point ends N).
The connection is a wave the program generates: on the hairpins of one direction from the slot bottom up through the
layers, the jumper at the opening, then back down; each path takes the same share of every slot of a phase belt, so
the paths' EMFs are equal when a allows it (the table says when not). When a does not divide twice the hairpin layers,
some wave loops are shared between paths and more special pins, some long, are needed; the summary gives the special
pins per phase and the number of different special-pin shapes. It is one valid scheme, not a manufacturer's
drawing.

**Compare designs** (Tools menu): up to four designs, the current one and saved `.ipm.json` files, run with the
Operating-tab run settings and shown on one torque-speed plot, a table of the headline quantities side by side (including the masses),
and a list of the inputs that differ.

**Parameter sweep** (Tools menu): choose any numeric input (by group, then input), a range in display units and
2-41 steps, and up to three outputs to plot against it. Each value is a full run (about 2-3 s each when only
operating inputs change, longer when the flux maps must be recomputed). Cancel stops between values and keeps the
values done so far.

## 9. Files

| File | What it is |
|---|---|
| `*.ipm.json` | A design: the inputs only (no results), plain JSON with a format version. Lengths in mm, currents peak. Readable and diff-able; old files load in newer versions |
| Templates | Traction motor (Ref-V, 2004 Prius), small industrial motor (Ref-I, 48 V oil pump) and hairpin traction motor (Ref-H, made-up, 48 slots, 6 hairpin layers) and its double-V version (Ref-W, made-up, same stator), and a small surface-magnet servo (Ref-S, made-up, 12 slots / 10 poles) under File > New from template; the executable also has copies in `Example designs\` |
| `%APPDATA%\FluxPathSim\settings.json` | Your preferences: length unit, run settings, recent files, window layout. Delete to reset |
| Reports | Wherever you export them |
| `*.fem`, `*.export.txt` | FEMM model of a design and its side note (File > Export FEMM model) |
| `*.dxf`, `*.dxf.txt` | Lamination outlines for CAD and cutting, and their side note (File > Export DXF) |

Flux maps are cached in memory only, so the first run of a design after starting the program takes the full time.

## 10. Materials

| Steel | Description |
|---|---|
| M19-29G | AISI M-19, 0.36 mm, DC B-H curve (equivalent to M270-35A) |
| M270-35A | EN 0.35 mm, 50 Hz B-H curve |
| NO27-1450H | 0.27 mm thin grade (traction motors), 50 Hz B-H curve |
| NO20-1200H | 0.20 mm thin grade, 50 Hz B-H curve |

| Magnet | Description |
|---|---|
| N42SH | sintered NdFeB, 150 degC class |
| N38UH | sintered NdFeB, 180 degC class |
| N28EH | sintered NdFeB, 200 degC class (used for the Prius) |
| Y30BH | sintered ferrite |

Each grade carries its B-H curve (steel), loss table at several frequencies (steel), and Br, coercivities,
recoil permeability and temperature coefficients (magnet), all typical datasheet values with their source in
`fluxpathsim\materials\library.json`. Note that the thin grades have 50 Hz peak B-H curves and M19 a DC curve, which
are noticeably different around 1.5 T (the DC curve is more permeable).

**Your own grades** can be used from scripts (not yet from the window): write a JSON file in the same format as
`library.json` with only your grades, then

```python
from fluxpathsim import materials, api
materials.library().add_file("my_materials.json")     # before loading or running designs
d = api.load("my_motor.ipm.json"); d.materials.steel = "MY-STEEL"
```

## 11. Scripting

Everything the window does is available from Python through `fluxpathsim.api` (stable since CP8):

```python
from fluxpathsim import api, report
d = api.load("benchmarks/ref_i_oilpump.ipm.json")   # a MotorDesign
d.stator.L_mm = 35.0                                 # change any input (lengths mm, currents PEAK)
issues = api.validate(d)                             # list of errors / warnings; never raises
res = api.run(d, api.RunOptions(efficiency_map=True))
print(res.rated.T_shaft, res.rated.rpm, [f.message for f in res.flags])
report.to_pdf(res, "my_motor.pdf")                   # also report.to_json, report.to_csv
api.save(d, "my_motor")                              # writes my_motor.ipm.json
sw = api.sweep(d, "rotor.tb_mm", [0.6, 0.8, 1.0])    # one input over values
for row in sw.table():
    print(row["rotor.tb_mm"], row.get("rated_T_shaft_Nm"))
```

A FEMM model from a script (no FEMM needed to write it):

```python
from fluxpathsim.femm.export import export_femm
r = export_femm(d, "my_motor_rated.fem", point="rated", mesh="normal")        # or point="current",
print(r.fem_path, r.note_path, r.i_abc_A, r.mec["torque_Nm"])                # I_A_rms=..., gamma_deg=...
```

Lamination outlines as DXF from a script:

```python
from fluxpathsim.geometry.dxf import export_dxf
r = export_dxf(d, "my_motor.dxf", parts=("stator", "rotor", "magnets"), view="full", rotor_angle_deg=0)
print(r.dxf_path, r.counts)                         # entities per layer
```

`api.RunOptions` sets the flux-map grid (`map_settings=fluxmap.FluxMapSettings(n_id=21, n_iq=21, n_theta=5)`; left out,
the design's default: 21 x 21 x 5, or 5 x 7 x 5 for surface magnets, `fluxmap.default_settings`),
the efficiency map and the cache (`cache=fluxmap.FluxMapCache(folder)` keeps maps on disk between sessions).
Scripting needs the source installation (Python); the executable does not include a Python prompt.
`examples\run_ref_motors.py` runs both reference motors end to end.

## 12. Accuracy in brief

Against 2-D nonlinear FEA (FEMM) with identical inputs and no tuning factors (alpha statement, CP11): set on the
2004 Prius and the Ref-I motor, and confirmed in v1.1 on three more (a hairpin V rotor, the Ref-W double V and the
Ref-S surface-magnet servo):

| Quantity | Error band |
|---|---|
| Magnet flux linkage psi_m | within 5 % |
| Apparent Ld / Lq on the MTPA line | within 16 % / 13 % (tends to read high) |
| Torque on the MTPA line | within 8 % (tends to read low) |
| Envelope torque above base speed | within 12 % |
| Maximum power | within 10 % |
| Base speed | within 6 % |
| Efficiency at the rated point | within 1.5 points |

Five motors is a small validation set, so treat these as indicative. The model compares like with like (2-D, no end
effects other than end-winding leakage), so differences between the program and a test bench include 3-D effects
and input uncertainty (magnet grade, steel data) as well. The theory manual (section 9) gives the details and the
known limits; the most important are:

- **Rotor and stator shapes are idealised:** parallel-sided teeth, flat-bottom slots, rectangular magnets, the
  barrier shape set by a rule. Real punchings with rounded or swept barriers differ.
- **Tooth-coil (fractional-slot) windings** read Ld increasingly high with current (+16 % at Imax on Ref-I) and
  lambda_q high in deep flux weakening, so their high-speed power reads low.
- **Losses** are estimates: iron loss from peak flux density with a harmonic factor, rotor iron loss approximate,
  no magnet eddy loss; AC copper loss for bar windings only (Dowell's slot-field model).
- **No torque ripple**, and the time average assumes sinusoidal currents within the SVPWM linear range.
- To tune the model to a measured motor, the end-winding leakage coefficient (or the end-turn length override, which
  also changes Rs unless Rs is overridden) is the sanctioned knob: it scales the end-winding leakage.

## 13. Troubleshooting

| Problem | What to do |
|---|---|
| Run is greyed out | An input has an error: the status bar says how many. Click it for the list; double-click to jump to the field |
| The rotor (or stator, or the bars) is not drawn | Read the list under the drawing: each problem links to the inputs that can fix it, the most likely first. The inputs are also marked on their tabs (dashed outline, ▸ on the label). A rotor that no longer fits after a bore change: adjust Dr on the Rotor tab |
| A field shows an error you do not understand | Hover for the tooltip; most geometry errors name the two parts that clash ("magnet pocket intersects shaft", "bridge thinner than 0.3 mm") |
| The run fails with a convergence message | Very rare. Reduce Imax or check for nearly-closed iron paths (a very thin rotor yoke or q-axis rib) |
| The MTPA line wanders, or torque hardly changes with current angle | See the reluctance-torque check (section 7.2): the q axis saturates |
| Results look stale | The out-of-date banner: press F5 |
| A run takes long every time | Normal for geometry changes (new flux maps). For exploration use a 15 x 15 grid with 3 positions |
| A DXF opens 25.4 times too large or small | The file is in mm (`$INSUNITS` = 4); some programs ignore that and ask: import it as millimetres |
| The CAD program will not extrude a DXF profile | Extrude one layer at a time (stator or rotor); the outlines of different layers overlap by design (magnets inside pockets) |
| Reset the window layout, unit and run settings | Close the program and delete `%APPDATA%\FluxPathSim\settings.json` |
| An "Unexpected error" dialog | Click **Show Details...**, copy the text and report it with the design file. The window stays open; save your work |
| The executable does not start | Start `FluxPathSim-console.exe` to see the message, then run `FluxPathSim-console.exe --self-test` |

## 14. Glossary

| Term | Meaning |
|---|---|
| d-axis, q-axis | Rotor reference frame: d along the magnet flux (pole centre), q 90 electrical degrees ahead, between poles |
| id, iq | Phase current resolved on the d and q axes (amplitude-invariant transform, peak values) |
| gamma | Current angle from +q towards -d |
| lambda_d, lambda_q | d- and q-axis flux linkages; the flux maps give them as functions of (id, iq) |
| psi_m | Magnet flux linkage at no load, lambda_d(0, 0) |
| Ld, Lq (apparent) | Ld = (lambda_d - lambda_d(0, iq)) / id, Lq = lambda_q / iq |
| Saliency | Lq / Ld; reluctance torque comes from the difference Lq - Ld |
| MTPA | Maximum torque per ampere: the current angle giving the most torque at a current magnitude |
| FW | Flux weakening: above base speed, negative id keeps the voltage within the limit at full current |
| MTPV | Maximum torque per volt: at high speed, the voltage alone limits torque; the current falls below Imax |
| Base speed | The speed above which full torque is no longer available (voltage limit reached) |
| Rated point | Here: MTPA at Imax at base speed (the corner point) |
| Characteristic current | psi_m / Ld: the current that cancels the magnet flux; below Imax gives an MTPV region |
| MEC | Magnetic equivalent circuit: the motor's iron, magnets and air as a network of reluctances and sources |
| Sector | The smallest part of the motor that repeats (one pole for most distributed windings) |
| Bridge, post, rib | Thin iron between the end air pocket and the rotor surface; iron between the two magnets of a V on the d-axis; iron between poles on the q-axis |
