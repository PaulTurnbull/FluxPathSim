# FluxPathSim theory manual

!!! note "Same text as the repository"
    This page is generated from [`docs/THEORY_MANUAL.md`](https://github.com/PaulTurnbull/FluxPathSim/blob/main/docs/THEORY_MANUAL.md) in the source repository, which is the
    master copy (version 1.1.1).

How FluxPathSim turns about 30 inputs into torque, power and efficiency, what has been checked, how accurate it is and
where its limits are. Version 1.1 (code 1.1.1, Nov 2026): v1 as validated at CP11 (Nov 16, 2026), plus bar (hairpin) windings, double-V and
surface-magnet rotors and their FEMM checks (CP-D to CP-F); 1.1.1 adds the fast efficiency-map solver of §7 (D135).
The physics and the accuracy statement are unchanged from 1.1.0.

Using the program: [user guide](../guide/index.md). The design decisions (D-numbers below) are in
[`DECISIONS.md`](https://github.com/PaulTurnbull/FluxPathSim/blob/main/DECISIONS.md) at the top of the source folder; references to "the specification" are to the
project's original specification (Rev 2), whose content this manual and the decisions log carry. Evidence reports
for every stage are in `docs/` and are cited by name.

Contents: Acronyms and abbreviations · 1 Overview · 2 Conventions · 3 From inputs to geometry, winding and materials · 4 The magnetic
equivalent circuit · 5 Nonlinear solution · 6 Flux maps and machine parameters · 7 Operating points, envelope and
efficiency · 8 Losses and design checks · 9 Verification, validation and known limits · 10 Speed ·
11 Software structure and extension · 12 References

---

## Acronyms and abbreviations

This manual is written for engineers, but the acronyms and abbreviations it uses are explained here in plain terms for readers new to electromagnetics or motor design. The user guide's glossary (USER_GUIDE.md, section 14) defines further terms such as base speed, saliency and apparent inductance.

**Motors and how they are driven**

| Abbreviation | Meaning |
|---|---|
| PM | **Permanent magnet.** A magnet that stays magnetized on its own, with no current needed. |
| PMSM | **Permanent magnet synchronous motor.** The rotor carries permanent magnets and turns exactly in step ("in synchronism") with the rotating magnetic field set up by the currents in the stator windings. |
| IPM, IPMSM | **Interior permanent magnet (synchronous motor).** The magnets are buried in slots inside the rotor's steel rather than glued to its surface. The steel around them lets the rotor produce extra *reluctance torque* (torque from the rotor's preference to line its easiest magnetic path up with the field) on top of the magnet torque. |
| d, q (d-axis, q-axis); id, iq; dq | **Direct and quadrature axes.** Two reference directions that turn with the rotor: d points along the magnets' flux (the centre of a pole), q lies 90 electrical degrees away (between poles). Describing the three AC phase currents by their d and q parts (id, iq) turns them into two steady numbers, which makes the motor much easier to analyse and control. λd, λq (or lambda_d, lambda_q) are the flux linkages along the two axes. |
| MTPA | **Maximum torque per ampere.** For a given current size, the split between id and iq (the current angle) that gives the most torque. A drive follows this at low and medium speed because it delivers the torque with the least current, so the least heating in the windings. |
| FW | **Flux weakening** (also field weakening). As speed rises, the voltage the magnets induce in the windings (the back-EMF) rises with it, until it reaches what the supply can deliver. Beyond that *base speed* the drive adds negative id, which opposes the magnets' flux and holds the voltage down, trading torque for more speed. |
| MTPV | **Maximum torque per volt.** At very high speed the available voltage, not the current, is what limits torque. The drive then chooses the current that gives the most torque for the voltage it has, and the current falls below its maximum. |
| EMF, back-EMF | **Electromotive force,** i.e. an induced voltage. The *back-EMF* is the voltage the spinning magnets generate in the motor's own windings. It grows in proportion to speed and pushes back against the supply, which is why a motor runs out of voltage at high speed. |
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
| PCHIP | **Piecewise cubic Hermite interpolating polynomial:** a way of drawing a smooth curve through tabulated points that never overshoots between them, so a B-H curve stays steadily rising. |
| SLSQP | **Sequential least-squares quadratic programming,** a general-purpose numerical optimization method (tried for the envelope search and kept only for generating-mode requests). |
| SHA-256 | **Secure Hash Algorithm (256-bit):** turns a block of data into a short fingerprint. Used to recognise when a design's flux maps have already been computed and can be reused. |
| gcd, lcm | **Greatest common divisor** and **least common multiple** (ordinary arithmetic). |

**Files and software**

| Abbreviation | Meaning |
|---|---|
| DXF | **Drawing Exchange Format,** AutoCAD's plain-text file format for 2-D drawings, readable by nearly all CAD programs and laser or waterjet cutting services. |
| JSON | **JavaScript Object Notation,** a plain-text data format. Design files (`*.ipm.json`) and one report type use it. |
| CSV | **Comma-separated values,** a plain-text table that any spreadsheet opens. |
| PDF | **Portable Document Format** (reports). |
| GUI | **Graphical user interface:** the program's window, as opposed to the calculation engine. |
| SI | **International System of Units** (metre, kilogram, second, ampere, tesla, ...). |

**Organisations and references**

| Abbreviation | Meaning |
|---|---|
| ORNL, TM | **Oak Ridge National Laboratory** (US Department of Energy), which tested the 2004 Prius motor; **TM** = Technical Memorandum, its report series. |
| IEEE, IEE | **Institute of Electrical and Electronics Engineers;** the **IEE** (Institution of Electrical Engineers, UK) is now the IET. Publishers of the cited papers. |
| GE | **General Electric.** |

**Project labels**

| Abbreviation | Meaning |
|---|---|
| CP, WP, P5, D, Q, S3, T3 (as in CP11, WP32, D89) | Project bookkeeping, not physics. **CP** = checkpoint (a tested milestone), **WP** = work package (a unit of development work), **P** = project phase, **D** = an entry in the design decisions log `DECISIONS.md`; Q, S and T numbers are items in the decisions log and execution plan. They point to where a choice is recorded; the physics can be followed without them. |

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

## 1. Overview

The motor is reduced to a **nonlinear magnetic equivalent circuit (MEC)**: a network of reluctances (iron, air),
magnet MMF sources and coil MMFs over the smallest repeating sector of the machine. For a given d- and q-axis
current (id, iq) and rotor position, the network is solved for the flux in every branch; the flux through the
stator teeth gives the phase flux linkages, which a Park transform turns into λd and λq. Averaging over a few
rotor positions and repeating over a grid of currents gives the **flux maps** λd(id, iq) and λq(id, iq).

Everything else follows from the flux maps plus the current and voltage limits: torque
T = 3/2 p (λd iq − λq id), voltages, the MTPA line, the torque-speed envelope with flux weakening and MTPV, the
efficiency map. Saturation (teeth, yoke, bridges, rotor q path) and d-q cross-coupling are therefore captured
directly, without separate models for ψm, Ld and Lq.

Why a MEC: it solves in milliseconds (a few thousand solves for a full flux map in under 10 s), yet with saturable
branches on real B-H curves it captures the three effects that dominate IPM torque error in simpler models:
q-axis saturation, bridge leakage of magnet flux, and cross-saturation. Slotting and harmonic effects mainly
affect torque ripple, which v1 does not predict.

```
inputs -> geometry, winding, materials -> MEC network (per rotor angle) -> nonlinear solve (mesh Newton)
       -> flux maps λd, λq (id, iq), averaged over rotor positions -> performance (MTPA, envelope, efficiency)
       -> losses, design checks, report
```

## 2. Conventions

- **Units:** SI inside the engine; lengths in mm in the inputs. **Currents and voltages are peak values**
  throughout the engine and the design file (D12); the window shows currents as rms (D69).
- **Park transform:** amplitude-invariant. Electrical angle θe = p (θr − φA), φA the phase-A magnetic axis, so the
  rotor d-axis lines up with phase A at θe = 0 (D39). Phases B and C lie 120° and 240° electrical ahead of A in
  the direction of increasing angle (positive sequence for a rotor turning towards +angle).
- **Current angle** γ from the +q axis towards −d: id = −I sin γ, iq = I cos γ; IPM MTPA angles lie in 0-90°
  (D61). Positive torque is motoring.
- **Voltage:** vd = Rs id − ωe λq, vq = Rs iq + ωe λd (steady state, time-averaged flux linkages);
  |v| ≤ Vmax = mmax · Vdc / √3, the peak phase voltage at the top of the SVPWM linear range (mmax is a fraction
  of that range). Overmodulation and six-step are not modelled.
- **Losses as drag:** T_shaft = T_em − (P_iron + P_mech) / ωm, so the terminal power 3/2 (vd id + vq iq) equals
  P_shaft plus all losses. Efficiency = P_shaft / P_in motoring, P_in / P_shaft generating.
- **Rated point** = the corner point: MTPA at Imax, at base speed (D64).

## 3. From inputs to geometry, winding and materials

### 3.1 Machine sector (D4)

The MEC covers the smallest repeating sector, from gcd(Q, p): one pole pair or one pole for most integral-slot
windings, more for fractional-slot windings (Ref-I, 9 slots / 6 poles: 3 slots and 2 poles). Its edges are
periodic, or anti-periodic (flux sign reversed) when the sector spans an odd number of poles. Flux linkages are
scaled from the sector to the whole machine. The sector model reproduces the full-machine model to 1e-9.

### 3.2 Stator (D5, D21-D24)

Parallel-sided teeth of width wt; the slot opening bso runs from the bore to the tip height Ri + hto; 30° wedge
faces lead from the opening edge to the tooth sides; the winding region is a trapezoid down to a flat bottom at
Ro − hy. Copper area = kfill × winding region (wedge excluded). Where the slot at tip level is narrower than bso,
the slot sides run straight to the bore (open slot). The Carter coefficient uses the exact conformal-map form for
the slot opening and gap (D22). The yoke branch width is the exact 1-D equivalent of the flat-bottom yoke (D23).

**Default tooth width and yoke height (S3 rule, D13, D51).** Left empty, wt and hy are sized from the magnet flux
per pole into a Carter-corrected gap,
Φm = Br Am / (1 + μr kc g Am / (lm Ag)), less leakage:
Φ = 0.95 Φm − 2.0 T × (2 tb + tc) L kst (5 % end-barrier allowance; bridges and post saturated at 2.0 T).
wt gives about 1.6 T in the tooth at no load (with the pole-arc ratio), hy about 1.4 T for half the pole flux in
the yoke. The MEC then reports the real flux densities.

**Bar (hairpin) slot (WP31, D108).** The same opening, tip and 30° wedge, then a parallel-sided slot of width bs to
the flat bottom, so the teeth taper outwards. The tooth width where the slot side is at height y (slot frame) is
2 y sin(τ/2) − bs cos(τ/2); the narrowest point is the top of the tooth body (the wedge corner). Default bs: the
round-wire slot's width at the tip level with the default wt. The tapered tooth body's equivalent width is the exact
1-D series value l / ∫ ds / w(s) along the tooth centreline; in the MEC the body is three series branches of equal
length, each with its own equivalent width, so that the narrow top saturates first (they share the region key
`stator.tooth_body[j]`; the coil MMF stays on the first, `body{j}`).

### 3.3 Rotor (D27, D28, D30)

Pole frame: +y along the d-axis. Each magnet is an lm × wm rectangle (its slot); the magnet itself is
fill × wm wide, centred, with air at both ends. **V rotor:** each magnet tilted by θ = (180° − α)/2, the inner top
corners at x = ±tc/2 (tc = 0: the magnets meet). **Bar rotor:** the V with θ = 0 and one piece. dm is the depth of
the magnet's outer top corner below the rotor surface. The **pocket** is the magnet slot plus an end air barrier
bounded by the end face and radial lines from the outer corners up to r = Rr − tb, which leaves a bridge of uniform
thickness tb; a V also has the air triangle between the inner end faces and the post line.

The geometry is divided into named regions (D28): magnet, slot air, pole cap (radial and tangential), bridges,
barriers, q-axis rib between poles, centre post, rotor yoke. Each region's area, mass, mean path length and
section feed the network and the loss model; their polygons draw the cross-section and colour it. Geometric
validation rejects overlapping pockets, a pocket into the shaft, and bridge, post, rib or iron under the pocket
thinner than 0.3 mm, with a message naming the field. Bridges, posts and the double-V channel thinner than 3 lamination thicknesses get a
stamping warning (D121).

Magnet fill 0 gives a synchronous reluctance rotor with the same barriers.

**Double V (D120, WP34; network D122, WP35).** Two V layers per pole, each built by the rule above with its own lm,
wm, α, dm (to its own outer top corner) and tc; tb and the fill are shared unless the inner layer's are given. The
outer layer is exactly the single V of its inputs. The inner layer reaches the surface outside the outer layer's
bridges, and the iron **channel** between the layers - from the d-axis up both sides to the surface between the two
bridge spans - must be at least 0.3 mm everywhere (exact smallest distance between the pocket outlines, and the
channel height on the d-axis). Regions: the outer layer's as the single V; the channel, as a radial branch (d flux
from the inner to the outer layer; length = mean thickness = area / mean path from the d-axis to the surface) and a
tangential branch per side (q flux along it to the surface); the inner layer's magnets, slot air, bridges,
barriers and post; q-axis rib and rotor yoke from the inner layer. The partition of the pole remains exact.

**Surface magnets (D125, WP36).** One arc magnet per pole on the rotor lamination: from the outside in, the
non-magnetic sleeve (Rr down to Rm = Rr − ts), the magnet over ±θm = ±αp π / 2p (Rm down to Rbi = Rm − hm), air
between the magnets (θm to the q-axis on each side), and the back iron from Rbi to the shaft. g is the clearance to
the sleeve (Dr = Dsi − 2g as for the IPM rotors). Magnetization radial (along the radius everywhere) or parallel
(along the pole axis). Regions: magnet, air between magnets, back iron (key `rotor_yoke`, for loss and mass) and
sleeve; the lamination is a plain disc of radius Rbi, so there are no stamping webs. Checks: back iron at least
0.3 mm; a warning when neighbouring magnets are under 0.5 mm apart (but not touching).

### 3.4 Winding (D26, D35, D36)

**Layout:** star of slots with 60° phase belts, in exact integer arithmetic; double layer puts one coil side per
layer per slot (radial top/bottom for distributed windings, side by side for tooth coils). The layout must be
balanced and repeat with the sector, otherwise it is rejected. Default coil pitch: the best for Q and 2p.
Winding, pitch and distribution factors are computed for any harmonic.

**Tooth turns:** the zero-mean winding function at each tooth divided by the parallel paths a. For a current set
i_m, tooth j carries the MMF F_j = Σm N[m, j] i_m on its body branch.

**Wire:** target copper area per conductor = kfill × winding area / conductors per slot. Round heavy-build
magnet wire, AWG whole and half sizes 10-40: the fewest parallel strands (≤ 20, none thicker than AWG 14) reaching
90 % of the target area, then the largest size. Rs from the series turns, the mean turn and the wire's copper area
at the winding temperature (copper or aluminium resistivity with its temperature coefficient).
**Wire as wound (D104):** the optional overrides wire size (AWG per strand) and strands in hand replace the
selection: given both, the wire is used as entered; given one, the other is chosen (strands: as many as fit the
target area, at least one; size: the largest that fits with the given strands). kfill is then a check: warning when
the copper fill exceeds it, error when the insulated wire exceeds the winding area.

**Back-EMF per turn (winding wizard, D104):** at no load no current flows, so the iron's state does not depend on
the turns; the MEC no-load flux linkage of a layout is exactly proportional to Nc / a. The wizard solves the layout
once with Nc = a = 1 (24 rotor positions over an electrical period) and scales: Ke = √3 p ω1000 ψ1 / √2 (line-line
rms per 1000 rpm, fundamental), within about 0.2 % of the run's 48-position back-EMF.

**End turns:** distributed windings (pitch ≥ 2): per end and turn l_end = 2 l_ext + (π/2) y τm, a semicircle over
the coil span at mid-slot radius with straight extensions l_ext = 0.25 × winding depth; tooth coils:
l_end = wt + π wc/2 around the tooth end. Mean turn = 2 (L + l_end).

**End-winding leakage** (the only 3-D term): L_end = (2/p) μ0 Nph² (2 l_end) λe with λe = 0.3 for round-wire coils
(Pyrhönen et al.) and 0.12 for hairpins (WP32), added to each phase flux linkage. λe is an optional input for every
winding (`overrides.end_leakage_coeff`, D112); with it, or the end-turn length override, the model can be tuned to a
measured motor (D90).

**Bar (hairpin) windings (WP31, D108).** A hairpin *layer* is one row of hairpins, two bars per slot; L = 1-6 layers (D114) give
z = 2L bars per slot, whatever their phases. Layer k (bar positions 2k and 2k + 1, counted from the slot opening)
repeats the double-layer coil pattern: the hairpin from slot c to slot c + y joined by its crown. One hairpin layer is
therefore exactly the double-layer matrix, the winding factors are the double-layer ones, hairpins per phase = QL/3,
and with one turn per hairpin Nph = Q z / (6a). The layout records every hairpin's crown-end connection; the weld-end
connections that put the hairpins in series are generated by `winding.hairpin_scheme` (WP33, D106; below). Bar size: width bs − 2 tl − 2 te, height
(winding depth − 2 tl) / z − 2 te by default (the stack fills the slot); errors when the insulated stack is wider or
deeper than the slot. Rs and the current density use the bar's copper area. Slot leakage: the current is taken as uniform over the stack height, with the full slot current enclosed
above it, λ = ∫ f(y)² / b(y) dy (f the enclosed fraction), which is h / (3 bs) for a full stack.

**Hairpin end turns (WP32, D112).** Per hairpin (one turn) and hairpin layer k, at the radius rk of its two bars and
the slot pitch τk = 2π rk / Q there: both legs leave the core straight for l_ext, then each twists circumferentially
by half the coil span, y τk / 2, at the angle α from the end face that keeps neighbouring legs of the layer (τk apart)
one insulated bar width plus a 1 mm gap apart, sin α = (w + 2te + 1 mm) / τk (the diamond-coil rule). Leg length
y τk / (2 cos α), axial rise y τk tan α / 2. Crown end: 2 l_ext + 2 legs + the U-turn between the two radial
positions (π/2 × bar pitch); weld end: 2 l_ext + 2 legs + the weld allowance (input, default 10 mm: the stripped leg
ends and the joint). l_end for Rs, the mean turn and L_end is the mean of the two ends over the layers. l_ext is an
input, default 2 × insulated bar width + 2 mm (a bend radius of about one bar width at the slot exit plus the liner
overhang); the layer count enters through the layer radii. A 48-slot / 8-bar stator gives about 115-120 mm per end
on an 84 mm core. The end-turn length override replaces l_end (the end geometry is still reported).

**AC copper loss in bars (WP32, D112).** Dowell's 1-D slot field for rectangular bars of height h and width w in a
slot of width bs: ξ = (h / δ) √(w / bs), δ = √(ρ / (π f μ0)) at the winding temperature. Bar m (m = 1 at the slot
bottom) with current Im and Sm the sum of the currents below it has

R_ac / R_dc = φ(ξ) + ψ(ξ) Re(Sm (Sm + Im)*) / |Im|²,  φ = ξ (sinh 2ξ + sin 2ξ) / (cosh 2ξ − cos 2ξ),
ψ = 2ξ (sinh ξ − sin ξ) / (cosh ξ + cos ξ),

which with equal currents is the classical φ + m(m − 1) ψ (mean over n bars φ + (n² − 1) ψ / 3). The bar currents
of every slot come from the layout (one phase per slot at full pitch; a short pitch mixes phases and the general form
applies). The factor applies to the active length only and the end turns stay at DC:
R(f) = Rs (1 + L / (L + l_end) (k_ac(f) − 1)) at f = p n / 60. It enters the voltage equation and the copper loss
alike (so P_in = P_cu + T_em ωm still holds), the base speed is found by a fixed point in R(n), and efficiency maps
and envelopes include it. The flux maps stay frequency-independent: the fall of slot-leakage inductance with
frequency is not modelled (FUTURE). Round-wire strand AC loss stays excluded and flagged (Q5, D93). Check (T3):
`benchmarks/femm/slot_ac.py` solves one slot of the design in FEMM, time-harmonic, and compares the per-bar factors.

**Hairpin connection scheme (WP33, D106, D117).** Manufacturing rule (Paul): the twisting machine twists every leg of
one slot position (half layer) by the same amount, positions 2k and 2k + 1 in opposite directions. So the weld end is
fixed by the layout: in hairpin layer k the leg in slot s, position 2k + 1 is welded to the leg in slot s + w, position
2k, for every s, with w = Q/p − y (a standard pin plus a weld advance two pole pitches; each leg twists w/2). Every
weld then joins a − and a + bar of one phase (checked; a layout where it does not, or Q/p not whole, has no
fixed-twist scheme). The weld pairs are the fixed units; current enters a unit's − bar at the crown end and leaves its
+ bar there. With standard pins only (position 2k in slot s to 2k + 1 in slot s + y) the units close into loops, one
per belt slot, per crown direction and per hairpin layer, each p pins round the machine. Each loop is opened at one
crown pin and the chains are put in series by **special pins** at the crown end: steps to the next belt slot (span
y ± 1), layer changes (positions 2k and 2k − 1, or 2k + 1 and 2k + 2: always neighbours) and one jumper (both legs at
position 0, a pole pitch). Order: the forward-direction chains from the slot bottom up, the jumper, the backward
chains back down, belt slots in serpentine order; each special pin is chosen nearest a standard pin's span and
direction, so they gather within about two pole pitches. **Parallel paths** take the same number of units of each EMF
class (belt slot) in that order; when a does not divide 2L the paths share loops and need more special pins. Paths
start and end at single-sided **I-pins** (crown-end leads and star-point ends). The MEC uses only the conductor
matrix, so the scheme changes no result (special pins and I-pins differ slightly in end length from the standard
hairpins of §3.4: not modelled). Tested: every bar used once with its sign, the paths' EMFs sum to the phase phasor,
every weld of a layer has the span w, standard pins span y (`tests/test_wp33_hairpin.py`).

### 3.5 Materials (D14-D17)

**Steel B-H curve:** monotone PCHIP interpolation of the tabulated curve, with an approach-to-saturation extension
above the last point that tends to the exact μ0 slope (D16), so the solver never sees a curve that flattens. The
solver uses H(B), μ(B) and dμ/dB; the stored-energy density W(B) = ∫H dB serves the line search. The stacking
factor scales the iron section.

**Magnet:** a linear recoil line at the magnet temperature: Br(T) and HcJ(T) from the grade's temperature
coefficients, Hc = Br / (μ0 μr) (D17). The knee for the demagnetization check is Hk = 0.9 HcJ(T) (the grade's
squareness).

**Iron-loss data:** each steel carries a loss table (W/kg against peak B at several frequencies). The Bertotti
separation p(f, B) = kh(B) f + kc(B) f² + ke(B) f^1.5 (hysteresis, classical eddy, excess) is fitted with
**coefficients that vary with B** (D14): the three are fitted by non-negative least squares at each tabulated B
and interpolated in B. This reproduces the datasheet points within 2.7 %, where one global set of coefficients
missed them by up to 8 %.

## 4. The magnetic equivalent circuit

The network is a **stator part** plus a **rotor part** joined through the air gap, both over the sector (D31):
each rotor topology supplies its own rotor part through a plug-in interface.

### 4.1 Stator part

Per tooth j (centred at φj = j τ, τ the slot pitch), nodes at the tooth face (bore), the tip/body junction and the
tooth root on the yoke. Branches (flux positive radially outward):

| Branch | Between | Section, length | Nonlinear |
|---|---|---|---|
| Tooth tip | face -> junction | tip region | yes |
| Tooth body, with the coil MMF F_j | junction -> root | body region | yes |
| Yoke segment | root j -> root j+1 (centred on slot j) | 1-D equivalent yoke width | yes |
| Slot leakage, winding + wedge | junction j -> junction j+1 | exact energy integrals over the slot profile: λw = ∫ (A(y)/A)² / b(y) dy over the winding (h / 3b for a rectangle), λwedge = ∫ dy / b(y) | no |
| Slot leakage, opening | face j -> face j+1 | λo = hto / bso | no |

### 4.2 Air gap

Each tooth owns one slot pitch of bore arc, centred on the tooth; these windows tile the bore and see the
Carter-corrected gap g kc. The permeance between tooth j and a rotor surface segment is
μ0 L rg × overlap / (g kc), rg = (Dsi − g)/2, with the angular overlap of the window and the segment at the current
rotor angle. Overlaps across the sector edge connect to the segment's periodic image (sign-reversed when
anti-periodic). Only positive overlaps make branches. These permeances are piecewise linear in rotor angle, which
is why v1 averages over positions and does not report ripple (section 6.1).

**Surface magnets (D125).** The rotor surface nodes are on the magnets, so the gap is g + ts (rg at its middle) and
the Carter coefficient is computed for the whole magnetic gap g_eff = g + ts + hm / μr, since the magnet is
practically air to the slot field. The magnet's own reluctance hm / μr is a rotor branch, so the gap branch length
is kc g_eff − hm / μr: the series total is then kc g_eff, the classical slotted-gap result.

### 4.3 Rotor part (bar, V, double V and surface magnets; D40, D42, D51, D83, D89, D122, D125)

Per pole:

| Element | Model | Nonlinear |
|---|---|---|
| Pole cap | A grid of surface segments (odd count, about two per slot pitch, at least 4n+1): **radial** branches from the magnet top to each surface segment (d-axis flux), **tangential** branches between neighbouring segments (q-axis path along the cap) | yes |
| Magnets | Each magnet split into **n = 3 segments per face** (D83): segment j joins its own bottom node to its own top node; MMF Hc lm in series with lm / (μ0 μr Am,j); slot air beside a partial magnet in parallel. Cap radial branches land on the top node under their ray. A V's centre cap segment feeds both magnets | no (linear recoil) |
| Rotor yoke | A chain along the magnet bottoms, from the V tip (or bar centre) to the q-axis rib bottom on each side; each link's section is the radial iron depth to the shaft at its midpoint, so the magnet flux joins the yoke progressively as in FEA (D83) | yes |
| Bridges | Saturable reluctances on the steel B-H curve (default; they run at 2.2-2.6 T at no load on the reference designs). Options for comparison: fixed flux sources B_sat t L kst, magnet reduction (bridges removed, magnet narrowed), linear | yes |
| Centre post (V, tc > 0) | Saturable reluctance from the cap centre to the yoke at the V tip | yes |
| End barriers | Air permeance from the cap edge to the middle of the q-axis rib through each end barrier | no |
| q-axis rib | Between poles, in two halves (top, bottom), meeting the gap at the top and the yoke at the bottom | yes |

**Surface tiling (D89).** The rotor surface of a pole is tiled by the q-rib tops, the cap segments, and between
them the **bridge spans** (the surface over each end barrier). The bridge spans get **no air-gap window**: the iron
there is the bridge, already saturated by magnet leakage, over the barrier air, so flux arriving there meets an
effective gap of g + tb + barrier rather than g. The v1 network joined each bridge span half to the cap edge and
half to the rib top as if backed by good iron; the P5 study against FEMM traced Ld and Lq 10-20 % high, too much
q-axis flux through the rib in flux weakening and an envelope voltage about 30 % high to that tiling
(D89; tables in `docs/ld_sensitivity_groups.md`). It remains as an option (`bridge_span_gap=True`).

**Why the segments (D83).** A single node on a whole magnet face acts as an ideal conductor along the face: flux
can cross under or over the magnet without passing through iron. FEMM showed the resulting cross-saturation (λd
collapsing too fast under q current). Splitting each face into nodes connected through real iron paths makes the
flux follow the iron; 3 segments per face gave the same accuracy as 4 at the cost of the v1 network.

**Size:** the Prius sector (one pole, 6 slots) has 59 nodes and about 97 branches (56 saturable) at one rotor
angle; Ref-I (3 slots, 2 poles) 71 nodes and about 137 branches (83 saturable).

**Double V (D122, WP35).** The outer layer's cap and magnets are built as the single V. The iron channel between the
layers is a saturable chain along its middle (d-axis node, one node per outer magnet segment, an elbow beyond the
outer layer's end, a node at its mouth on the rotor surface between the two bridge spans), each branch with the
local channel width as its section; the outer magnet segments feed it radially from above and the inner magnet
segments from below. The inner layer's magnets, rotor-yoke chain and q-axis rib are those of the single V. Outer
bridges join the cap edge to the channel mouth, inner bridges the mouth to the rib top; the outer barrier leaks from
the cap edge to the channel elbow, the inner one from the elbow to the rib; the outer post joins the cap centre to
the channel's d-axis node, the inner post that node to the inner V tip. The air gap sees the cap cells, the two
channel mouths and the rib tops, with no window over either bridge span (D89).

**Surface magnets (D125, WP36).** Each pole pitch is cut into cells about a quarter slot pitch wide: n ≥ 9 (odd) over
the magnet arc and cells of about the same width over the air between the magnets. Every cell has a node on the
magnet surface (facing the gap), one at mid-thickness and one on the back iron. Radially, two half-cell branches
(annular sector, ln(r2/r1) / (μ0 μ Δφ L)); a magnet cell carries the MMF Hc Δr m_r (m_r = 1 radial, cos φ parallel).
Tangentially, the mid-thickness nodes are joined through half of each neighbouring cell (magnet μr or air), with the
tangential MMF −Hc sin φ × length in the magnet halves of a parallel-magnetized magnet; across the q-axis the two
poles' outer cells meet at one node. This carries the leakage between neighbouring cells and across the gap between
the magnets. The back iron is a saturable chain at its mid radius, section (Rbi − Rsh) L kst. No surface node spans a
wide arc: a single node over the air between the magnets acted as an ideal conductor joining neighbouring teeth and
raised Ld by up to 25 % at pole arc 0.6 (the D83 lesson again).

Checks (`tests/test_wp36_spm.py`): in the slotless limit (kc = 1, no slot leakage, very permeable iron) ψm is within
1.3 % below the closed-form 1-D result Φ = Br hm / μr / (ln(Rm/Rbi)/μr + g'/rg), fundamental 4/π B sin(αp π/2),
ψm = kw1 Nph 2 B1 rg L / p, for pole arcs 0.6-1 (the shortfall is the edge leakage the formula leaves out; it grows
to about 2.7 % with a 0.8 mm sleeve); converged to 0.2 % in the cell count; Lq / Ld 0.95-1.05 at small current for
radial and parallel magnets; torque at id = 0 equal to 3/2 p ψm iq at low current; conservation, reciprocity,
sector = full machine and nodal = mesh as for the other rotors.

### 4.4 Flux linkage

λm = (Q / Ns) Σj N[m, j] Φbody,j + L_end i_m for each phase (Ns slots in the sector), then the Park transform
gives λd and λq. The network is conservative (a co-energy exists): ∂λd/∂iq = ∂λq/∂id to about 3e-5 on the
reference designs (D56).

## 5. Nonlinear solution (D38, D48)

**Formulation: mesh (loop flux).** The unknowns are the fluxes of the fundamental loops of a spanning tree (links
that are flux sources excluded). Branch fluxes φ = φf + Buᵀ x satisfy flux conservation exactly at every iterate;
the equations are MMF balance around each loop. Nodal (magnetic scalar potential) networks become stiff near
saturation and can fail to converge, as Roy Schultz (Ford, GE) found in the mid-1990s and later published work
confirmed (Derbas et al. 2009; Bash et al. 2010). The linear nodal solver is kept for cross-checks.

Each iron branch drop is l · H(φ / A). **Newton-Raphson** uses the analytic Jacobian
J = Bu diag(l / A · dH/dB) Buᵀ (symmetric positive definite) with a backtracking line search on the stored
magnetic energy W = Σ ∫F dφ − Fs · φ, which is convex, so every step descends from any start with no tuning
factors. The fallback is a secant-permeability direction with exact line minimisation (plain fixed-point
iteration oscillates where μ rises with B). Convergence: the largest loop MMF residual ≤ 1e-9 × the largest MMF
in the problem. Solutions warm-start from a neighbour.

Checked: a single saturable branch agrees with bisection to 1e-10; the CP3 bridge circuit converges at every
drive where an undamped nodal solver failed; starts 10,000 × away from the solution converge; the reference
networks converge in 2-12 iterations, no fallback, up to 3 × Imax (`docs/nonlinear_solver_report.md`).

## 6. Flux maps and machine parameters

### 6.1 Rotor-position averaging (D54, D55, D58)

The dq flux linkages ripple with rotor angle (slotting, winding harmonics on a salient rotor). The engine solves
at Nθ positions and averages:

- **Span: the dq ripple period** S = τ · lcm(6p, Q) / (6p): the smallest rotor shift that is a whole number of
  slot pitches (stator geometry) and a whole number of 60° electrical steps (phase relabelling of a balanced
  three-phase winding). One slot pitch removes slotting ripple but not the 6th-harmonic ripple of an integral-slot
  winding with q ≥ 2 (on the Prius one slot pitch biased λ by up to 1.3 % and the largest torque by +3.4 %).
- **Positions symmetric about the d-axis**, midpoint rule: θk = φA + (k − (Nθ − 1)/2) S / Nθ. Reflection about the
  d-axis maps (θ, id, iq) to (−θ, id, −iq), so λd is exactly even and λq exactly odd in iq on this set: only
  iq ≥ 0 is solved and the rest mirrored.
- **Default Nθ = 5, odd counts only:** even counts alias the MEC's slot-harmonic ripple (its piecewise-linear gap
  permeances); Nθ = 3 is within 1.3-1.5 % of the converged average, Nθ = 5 within 0.8 %.

### 6.2 The grid (D54, D57, D58)

λd, λq on id ∈ [−1.2 Imax, 0] × iq ∈ [0, 1.2 Imax], **default 21 × 21 at Nθ = 5** (2205 solves), mirrored to
iq < 0. Surface-magnet designs (D125, Q8) continue the id grid past 0 with the same spacing to at least
+0.1 Imax, since their MTPA line sits at id ≈ 0 and may cross it; the MTPA search then also covers the small
negative current angles inside the map. Each position's network is assembled once; grid points change only the tooth MMFs and are solved along a
fixed path (down iq = 0, then along each id row), each warm-started from its neighbour (continuation), with a cold
retry on failure. The 15 × 15 × 3 default of the original specification missed the 1 % refinement gate on the
Prius (it misses the sharp λq knee near iq = 80 A); 21 × 21 × 5 changes by at most 0.9 % when the grid spacing is
halved or the positions tripled (`docs/derived_report.md`).

Stored with each map: per-position flux linkages, peak |B| per region group, per-branch rotor B ripple (for the
rotor iron loss) and solve statistics. Maps are cached by a SHA-256 key of everything that changes them (stator,
rotor, winding, materials, overrides, the resolved B-H and magnet data, map settings, rotor-model options, code
version), so operating and loss-only inputs re-use them.

### 6.3 Interpolation and derived parameters (D56, D59)

Bicubic interpolating splines of λd and λq with first derivatives; evaluation outside the grid is refused (the
operating-point searches stay inside |i| ≤ Imax, well within the 1.2 Imax grid). Note that the maps cover
**id ≤ 0** only; for most IPM designs the whole motoring envelope lies there (section 9.4).

- ψm = λd(0, 0), the magnet flux linkage at no load.
- λd0(iq) = λd(0, iq), the magnet flux linkage under q-axis load (falls with iq through cross-saturation).
- **Apparent** Ld = (λd(id, iq) − λd0(iq)) / id, Lq = λq / iq (the axis limits are Ldd, Lqq). Then
  λd = λd0 + Ld id, λq = Lq iq and T = 3/2 p (λd0 iq + (Ld − Lq) id iq) exactly, and Ld stays finite through
  id = 0 under cross-saturation (referenced to ψm instead, it would diverge there).
- **Incremental** Ldd, Lqq, Ldq, Lqd from the spline derivatives.
- Characteristic current ψm / Ld (small-current Ld, at id = −0.05 Imax).

## 7. Operating points, envelope and efficiency (D61, D62, D78)

A machine model (`PMMachine`) combines the flux-map interpolants, Rs, the current limit Imax, the voltage limit
Vmax and the loss model.

- **MTPA at a current:** a 0.5° scan of γ, refined by a bounded 1-D search.
- **Maximum torque at a speed:** the MTPA point at Imax if it meets the voltage limit; otherwise, along every
  current-angle ray, the largest feasible current (Imax or the voltage-limit root; torque rises with current along
  a ray), maximised over the angle. A constrained optimiser on the (id, iq) plane (SLSQP) was tried first and
  stalled inside the feasible region on the saturated Prius maps.
- **Torque request at minimum current** (efficiency map, typical point): MTPA when the voltage allows; otherwise
  along every ray the feasible current interval under the voltage limit and the current giving the torque,
  minimised over the angle. Generating requests use SLSQP from the mirrored MTPA point. Shaft-torque requests
  iterate the loss drag.
- **Regions** by the active limits: MTPA (current only), FW (current and voltage), MTPV (voltage only). **Base
  speed** exact (quadratic in ω with Rs); region boundaries by bisection; **maximum power** by a bounded search.
- **Fixed mode:** the given (I, γ) at each speed, flagged where the current or voltage limit is exceeded.
- **Typical point (D78):** the MTPA torque at Imax/3, run at 1/3 of the maximum speed at minimum current, a
  part-load traction point.
- **Efficiency map (D135):** a torque request at minimum current at every cell of a grid that follows the envelope:
  n + 1 speeds from standstill to the maximum speed and, at each speed, n + 1 shaft-torque levels from zero to that
  speed's envelope torque, so the map fills the whole region under the torque-speed curve (20 × 20 coarse, the
  default, or 50 × 50 fine). The cells of one speed are solved together rather than one search at a time: where the
  voltage allows, the control-law (MTPA or id = 0) table gives the current for each torque directly; where the
  voltage limit binds, the cells lie on the voltage-limit boundary in the (id, iq) plane, sampled once per speed:
  each torque is located where the boundary's shaft torque crosses it (smallest current first) and polished by
  Newton iteration on shaft torque and voltage, or along the current-limit arc, for all cells at once. Losses and the
  shaft torque (EM torque less the iron and mechanical drag) are evaluated on whole arrays. Any cell this cannot
  resolve falls back to the exact per-cell search above. Against that exact search on the five public reference
  designs every coarse cell agrees within 0.033 points of efficiency and 0.023 % of loss;
  `efficiency_map(..., method="exact")` keeps the v1 algorithm for comparison.

Checked on an analytic linear machine with all three regions: MTPA angle, corner torque and base speed to about
1e-6, MTPV onset to 0.02 %, the envelope to 6e-9 over 61 speeds; torque requests against brute-force searches.

## 8. Losses and design checks (D60, D63, D64, D88)

| Loss | Model |
|---|---|
| Copper | 3/2 R (id² + iq²), peak currents, Rs at the winding temperature from the chosen wire (or the override). Round wire: R = Rs (strand skin and proximity effects excluded, flagged). Bars (hairpins, WP32): R(f) with Dowell's AC factor on the in-slot length at f = p n / 60 (§3.4) |
| Stator iron | Bertotti with B-dependent coefficients at f = p n / 60, using the flux map's peak B (maximum over the sector's branches and the averaging positions, interpolated in (id, iq)): tooth-body B on the tooth mass, yoke B on the yoke mass, × the harmonic build-up factor (default 1.5) for PWM and slotting harmonics. B above the loss table is extrapolated and flagged |
| Rotor iron (approximate) | Each rotor iron branch's \|B\| half-range over the averaging positions as a ripple amplitude at max(6 f, Q n / 60); volume-weighted loss density per rotor region on its mass. The Carter-averaged gap shows almost no rotor ripple at no load and the piecewise-linear permeances overstate it under load |
| Friction and windage | k (n / 1000 rpm)². Default k = C Dr (L + 0.6 τp) v1000², C = 9.5 W s²/m⁴ fitted to the measured Prius rotor loss (about 470 W at 6000 rpm); overridable |
| Not modelled | Magnet eddy-current loss (comparable to rotor iron loss at high speed in mono-block magnets, and it weakens them), round-wire AC copper loss. Flagged in every result |

**Design checks** (flags on the result, never errors): stator tooth or yoke peak B above 1.9 T at the rated point;
bridge or post below 1.8 T at no load (not saturating, leakage underestimated); lowest magnet B at id = −Imax,
iq = 0 below the knee at the magnet temperature (warning) or within 0.1 T of it (information: the MEC gives one B
per magnet segment, an average, and the corners demagnetize first); characteristic current against Imax
(information); no-load line-line back-EMF peak at maximum speed above the bus (uncontrolled generation risk);
reluctance torque below 5 % of the MTPA torque at Imax (q axis saturated, MTPA angle poorly defined, D88); iron B
above the loss table; rotor surface speed v = π Dr nmax / 60 above 100 m/s (fillets in the magnet slots and a
structural FEA recommended against fatigue) or above 120 m/s (risk of structural failure, structural FEA required),
a rule of thumb that stands in for a stress model (D133). Input checks (geometry, winding divisibility, wire fill above 75 %) run before a run.

**Masses (D104):** stator steel = (teeth + yoke lamination area) L kst ρFe; rotor steel = rotor lamination area
(disc less shaft bore and pockets, the exact WP05 partition) L kst ρFe; winding = 3 Nph a × mean turn × conductor
area × conductor density (end turns included; insulation, liners and leads not); magnets = magnet area per pole ×
poles × L × magnet density. Shaft, housing and bearings are outside the model. Reported in `Results.masses`
(kept in `info`; frozen fields unchanged) and the summary keys `mass_*_kg`.

## 9. Verification, validation and known limits

### 9.1 Verification: is the code right?

About 1,300 automated tests (870 at v1) run at the start and end of every development session and on GitHub for
every change; only green states are kept.
Highlights (each with its evidence report in `docs/`):

| Check | Result |
|---|---|
| Smooth iron rotor magnetising inductance vs the winding-function formula L_m1 (1 + σδ) | within 0.05 % (`stator_network_report.md`) |
| Sector model vs full machine; nodal vs mesh linear solvers | 1e-9 |
| V rotor at α = 180° without post vs bar rotor | 0.1 % (`v_rotor_report.md`) |
| Saturable network with linear steel vs the linear model | 1e-8 |
| Newton on one saturable branch vs bisection | 1e-10 |
| Flux conservation (exact by construction), loop MMF residual | < 1e-9 relative |
| Co-energy (virtual-work) torque vs flux-linkage torque, period averages | within 0.6 % (`noload_report.md`) |
| Reciprocity ∂λd/∂iq = ∂λq/∂id | about 3e-5 |
| Symmetry: λd even, λq odd in iq | exact to round-off |
| Flux-map refinement (grid halved, positions tripled) | < 1 % (`derived_report.md`) |
| Performance solvers on an analytic machine | 1e-6 (MTPA, corner, base speed), 0.02 % (MTPV onset) |
| Geometry fuzz: 500 random rotor designs | no crash; invalid designs rejected with a message |
| MEC-only checks on 7 benchmark motors (convergence, monotone MTPA torque, limits respected, plausible values) | 7 / 7 on all 7 (`mec_checks.md`) |

### 9.2 Validation: is the model right?

**Reference.** 2-D nonlinear FEA in FEMM 4.2, driven from the program's own design object so both see identical
geometry and materials (`fluxpathsim/femm/` model, `benchmarks/femm/` driver, `docs/FEMM_GUIDE.md`). FEMM points are taken at the MEC's own rotor
positions and currents and averaged the same way; the MEC's end-winding term is added to FEMM's flux linkages so
both compare the same quantity. The validation set (D87) is the 2004 Prius (V rotor, no centre post, distributed
48-slot / 8-pole winding, published dimensions) and Ref-I (bar rotor, 9-slot / 6-pole tooth-coil winding,
made-up), with no-load, MTPA and envelope stages. **No correction factor** is applied (D90).

**Results** (`docs/accuracy_report_cp11.md`; MEC error relative to FEMM):

| Quantity | Where | Prius | Ref-I | Specification target |
|---|---|---|---|---|
| ψm | id = iq = 0 | −1.4 % | −4.7 % | ±10 % |
| Apparent Ld | MTPA, 25 / 50 / 75 / 100 % Imax | +5.6 / +5.0 / +3.1 / +1.0 % | +4.5 / +10.2 / +13.1 / **+15.7 %** | ±15 % |
| Apparent Lq | same | +3.9 / +7.4 / +4.7 / +0.4 % | −1.1 / +7.4 / +11.1 / +12.4 % | ±15 % |
| Torque | same | −1.9 / +2.4 / −0.7 / −7.7 % | −5.7 / −4.1 / −2.3 / −2.8 % | ±10 % |
| Envelope torque, worst of 8 speeds above base | point-corrected estimate | −5.0 % | −11.3 % | ±20 % |
| Maximum power | estimate | −5.0 % | −9.2 % | ±15 % |
| Base speed | estimate | −2.3 % | −5.1 % | ±15 % |
| Efficiency at the rated point | estimate | −1.5 points | −0.7 points | ±3 points |

Prius 17 / 17 checks pass, Ref-I 16 / 17 (Ld at Imax). No-load ψ1: Prius MEC 179.5 mWb vs
FEMM 182.2 mWb (−1.5 %).

**v1.1 additions** (same method; MEC error relative to FEMM at 25 / 50 / 75 / 100 % Imax on the MEC's MTPA path):

| Design | Checks | ψm | Apparent Ld | Apparent Lq | Torque |
|---|---|---|---|---|---|
| Barwound 200 (hairpin, V rotor; quick check with lumped bars, D118) | 13 / 13 | −0.6 % | −1.2 / +3.2 / +3.2 / +1.6 % | −2.1 / +4.7 / +5.8 / +5.8 % | −4.1 / −1.8 / −0.6 / +0.4 % |
| Ref-W (hairpin, double V, made-up; D124) | 17 / 17 | −3.7 % | −4.6 / −8.1 / −8.2 / −6.6 % | −5.0 / +2.6 / +2.5 / +2.3 % | −4.0 / −1.6 / −0.9 / −0.7 % |
| Ref-S (12 / 10 surface-magnet servo, made-up; MTPA stage, 5 rotor cells; D126, D127) | MTPA | +1.6 % | −5.9 to −4.1 % | +0.2 to +5.2 % | +1.6 to +2.3 % |

Ref-W's envelope estimates are within 2.3 %. All three fall inside the CP11 accuracy statement below, which
therefore stands for v1.1. The same q-axis pattern appears on every IPM rotor: with q current alone the MEC's λd
falls further than FEMM's (cross-saturation slightly too strong), so q-only torque reads 4-10 % low; on the MTPA
path it partly cancels with a high λq.

**Alpha accuracy statement (CP11, D90):** ψm within 5 %; apparent Ld / Lq on MTPA within 16 % / 13 %; MTPA torque
within 8 %; envelope torque within 12 %; maximum power within 10 %; base speed within 6 %; rated efficiency within
1.5 points. The MEC tends to read Ld and Lq slightly high and torque and power slightly low.

**How the envelope figures were obtained.** FEMM was run at the MEC's own maximum-torque points at 8 speeds above
base speed (same currents on both sides). At those points the MEC's voltage was 7-14 % (Prius) and 8-19 % (Ref-I)
higher than FEMM's, i.e. the MEC runs out of voltage sooner. The FEMM envelope was then estimated by correcting the
MEC map with each point's FEMM / MEC difference and repeating the search. These are estimates around the MEC's
points, not a full FEMM envelope.

**Against measurements (Prius).** With ORNL's currents read as rms (D66), the locked-rotor torque is within
+14 / +9 / +2 / −6 % of ORNL/TM-2004/185 at 75 / 150 / 200 / 250 A, and the no-load back-EMF within +8.5 / +3.3 %
at 1000 / 6000 rpm (`docs/cp8_prius_comparison.md`). ORNL's measured torques and efficiencies are lower limits
from a simple test set-up, the current definition is an interpretation, and the magnet grade is estimated
(N28EH-class), so these comparisons are indicative. Corner torque 385 N m against 400 N m published by Toyota.

**Error sources found and fixed in P5** (for the record, `DECISIONS.md` D81-D90): single nodes on whole magnet
faces (D83, segments), and the air-gap permeance over the bridge spans (D89). The P5 evidence trail is in
`docs/femm_*`, `docs/mec_sensitivity_*` and `docs/ld_sensitivity_groups.md`.

### 9.3 Validation scope

- **Three motors with full validation** (Prius, Ref-I, Ref-W) and two with the MTPA stage (Barwound 200, Ref-S),
  against the specification's six or more: the accuracy statement is still an alpha statement. Every rotor topology
  (bar, V, double V, surface magnets) and winding type (distributed and tooth-coil round wire, hairpin) is covered at
  least once; only the Prius describes a real product, the others are designs made for this work.
  The tooling for a larger set is in place (`benchmarks/benchmark_set.py`, `benchmarks/femm/batch.py --set all`).
- Validation is against 2-D FEA, not tests: 3-D effects beyond the end-winding leakage are outside both.
- The **robustness sweep** (each primary input ±20 % on one benchmark, spec §7.2) is work package WP26, **not yet
  done** at the time of writing; until then accuracy away from the validated designs is not demonstrated.
- Designs far from the validated ones (very thin or very thick bridges, deep magnets, ferrite magnets, very high
  pole counts, synchronous reluctance with fill 0, heavily saturated q axes) are less certain.

### 9.4 Known limits

**Model**

1. **Tooth-coil windings** (Ref-I): apparent Ld rises with current against FEA (+4.5 % at 25 % Imax to +15.7 % at
   Imax), and λq is 20-35 % high at strong negative id (deep flux weakening), so high-speed torque and power read
   low (up to about 11 %). Tooth-tip saturation under negative id is the leading suspect (D90).
2. **Flux-weakening voltage reads high** (7-19 % at the envelope points above), so the envelope above base speed
   is conservative.
3. **No torque ripple or cogging.** The air-gap permeances are piecewise linear in rotor angle, so virtual-work
   ripple is overstated; v1 reports averages only.
4. **Flux maps cover id ≤ 0** (interior magnets). Designs whose MTPA line reaches id = 0 (very weak saliency, see
   the reluctance-torque check) sit at the map edge. Surface-magnet maps reach id = +0.1 Imax (D125).
5. **Lumped field quantities:** one B per branch. Peak B per region and the demagnetization check are averages
   over a branch's section; local corner fields (demagnetization at magnet corners, bridge peak stress) are higher.
6. **End effects:** only the end-winding leakage (λe = 0.3 for round wire, 0.12 for hairpins, empirical; an input
   for tuning). Round-wire λe applied to a bar-wound motor would be much too high (about four times, D75); model
   such motors as bar windings (WP31-32). Axial magnet segmentation, end-region fringing and
   skew are not modelled.
7. **Sinusoidal currents** within the SVPWM linear range at one bus voltage; no overmodulation, six-step, or
   voltage schedule.

**Geometry**

8. Flat-bottom slots only (the real Prius has round-bottom slots): parallel-sided teeth with trapezoidal slots
   (round wire) or parallel-sided slots with tapered teeth (bars). Inner rotors only: outer-rotor (outrunner)
   machines are not modelled (postponed, D128).
9. Rectangular magnets centred in their slots; end barriers set by the pocket rule (radial ends, uniform bridge).
   Real punchings with swept or rounded barriers can differ, notably in the bridge span and q-axis rib (on the
   Prius the real barriers reach further towards the q-axis than the rule's).
10. Bar, V, double-V and surface-magnet (inner) rotors; the V-tip air triangles are not in the network. Surface
    magnets are arcs of constant thickness (no loaf shape); a sleeve is non-magnetic and non-conducting.

**Materials and losses**

11. Library B-H curves are typical datasheet curves; the thin grades are 50 Hz peak curves, M19 a DC curve, which
    differ by tens of percent in permeability around 1.5 T. Magnet properties are typical; an unknown grade is the
    largest single input uncertainty (the Prius ψ1 moved about 17 % between two plausible grades).
12. Iron loss from the peak B per region with a fixed harmonic factor; rotor iron loss approximate; magnet eddy
    (larger for surface magnets, which face the slot harmonics, and in a metal sleeve) and round-wire AC copper loss
    excluded (bar AC loss by Dowell's 1-D slot field: no slot-opening fringing, no
    circulating currents between parallel paths); mechanical loss scaled from one motor. Efficiencies are therefore upper
    estimates, more so at high speed.

**Checks not made:** bridge and post mechanical stress at speed (only the rotor surface-speed rule of thumb of §8, D133), thermal limits (temperatures are inputs),
short-circuit currents.

## 10. Speed

Laptop, single core, reference designs:

| Task | Target | As built |
|---|---|---|
| Geometry redraw after an input change | < 100 ms | about 60 ms |
| One nonlinear MEC solve | < 20 ms | 3-8 ms cold, about 3 ms inside a flux map |
| Flux maps, 21 × 21 × 5 | < 15 s | 6-8 s (15 × 15 × 3: about 2 s) |
| Envelope, 50 speeds, from cached maps | < 2 s | about 1 s, losses included |
| Efficiency and loss maps, 20 × 20 (coarse, default) | < 1 s (D135) | 0.13-0.78 s (v1 solver, 30 × 30: 16-23 s) |
| Efficiency and loss maps, 50 × 50 (fine) | < 4 s (D135) | 0.3-1.9 s |
| Full run, efficiency maps included | | 7-10 s first time, about 2-3 s with cached maps |

The spec's "under one second per operating point" holds once the flux maps exist (about 20 ms per point); the maps
themselves are the one-off cost per design. Start-up (Windows executable, the author's PC): a splash with a status
line within about 1.5 s of launch, the window in about 3 s on a warm start and up to about 12 s on the first start
after an update, while Windows checks the new files.

## 11. Software structure and extension

```
fluxpathsim/            engine, no GUI dependency
  model.py          inputs (Pydantic), derived quantities, checks, .ipm.json with format version and migration
  geometry/         stator slot shape, rotor topologies (plug-ins), regions, drawing; DXF export of the lamination
                    outlines (dxf.py: R12 lines / arcs / circles, arcs fitted back to the sampled outlines within 1 um)
  winding.py        layout, factors, tooth turns, wire, Rs, end turns and leakage
  materials/        steels, magnets, conductors (library.json), B-H and loss fitting
  mec/              network, solvers, stator part and air gap (builder), rotor parts, segments, machine analyses
  fluxmap.py        averaging, grid sweep, interpolants, derived parameters, cache
  performance.py    operating points, envelope, efficiency map; machine-type registry
  losses.py         loss models
  results.py        results object, design checks
  api.py            validate, run, sweep, load, save (frozen at CP8)
  report.py         PDF, JSON, CSV
  femm/             FEMM model of a design (generator moved from benchmarks/femm in WP29), mesh presets,
                    .fem writer and reader (no FEMM needed), export at an operating point with a side note
fluxpathsim_gui/        Qt-free view-model and plots, thin PySide6 layer, launcher and self-test
benchmarks/         reference designs, benchmark set, pyfemm driver and accuracy harness
```

Extension rules (D31): new inputs are optional fields whose default reproduces v1; new rotor topologies register
a geometry class and supply a rotor network part (`mec/segments.py` provides the face segmentation for a double V);
a new slot shape subclasses `SlotShape`; the conductor type is pluggable with an AC-loss hook; other machine
types (surface PM, induction) register a machine model and results block. Deferred features are listed in
`FUTURE.md`.

## 12. References

- ORNL/TM-2004/185, *Evaluation of the 2004 Toyota Prius Hybrid Electric Drive System* (torque, back-EMF,
  mechanical loss data).
- ORNL/TM-2005/33, *Thermal management of the 2004 Prius motor* (Fig. 21: the dimensioned rotor used for Ref-V).
- Derbas, Williams, Koenig, Pekarek, "A comparison of nodal- and mesh-based magnetic equivalent circuit models",
  IEEE Trans. Energy Conversion 24(2), 2009.
- Bash, Williams, Pekarek, "Incorporating motion in mesh-based magnetic equivalent circuits", IEEE Trans. Energy
  Conversion 25(2), 2010.
- Pyrhönen, Jokinen, Hrabovcová, *Design of Rotating Electrical Machines* (end-winding leakage permeance).
- P. L. Dowell, "Effects of eddy currents in transformer windings", Proc. IEE 113(8), 1966 (AC resistance of
  layered conductors; used for hairpin bars in WP32).
- D. Meeker, FEMM 4.2 (finite element method magnetics), https://www.femm.info.

Acknowledgement: the mesh (loop-flux) formulation follows the advice of **Roy Schultz** (Ford, GE), whose
observations on nodal MEC stiffness near saturation predate the published comparisons above.
