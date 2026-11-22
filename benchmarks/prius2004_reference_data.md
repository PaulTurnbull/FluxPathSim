# Ref-V: 2004 Toyota Prius traction motor — data sources and estimates

Compiled in WP02 (2026-11-13). Design file: `ref_v_prius2004.ipm.json`, built by
`make_reference_designs.py` (each value tagged [S] sourced or [E] estimated).

## Sources

| Ref | Document |
|---|---|
| R1 | Hsu, Ayers, Coomer — *Report on Toyota/Prius Motor Design and Manufacturing Assessment*, ORNL/TM-2004/137 (July 2004) |
| R2 | Hsu et al. — *Report on Toyota Prius Motor Thermal Management*, ORNL/TM-2005/33 (Feb 2005), Fig. 21 dimensioned stator/rotor schematic |
| R3 | Staunton, Ayers, Marlino, Chiasson, Burress — *Evaluation of 2004 Toyota Prius Hybrid Electric Drive System*, ORNL/TM-2006/423 (May 2006) |
| R4 | Hsu et al. — *Report on Toyota/Prius Motor Torque-Capability, Torque-Property, No-Load Back EMF, and Mechanical Losses*, ORNL/TM-2004/185 (rev. May 2007) — now in `benchmarks/references/Pub57343.pdf` (Paul, Nov 14); contains torque-vs-current-angle data; extract for CP8 (Note A) |
| R5 | Kaczmarek, "Simulating the Toyota Prius Electric Motor", Magnetics Business & Technology, Spring 2013 (ORNL-based Opera model) |
| R6 | Abad, Sagredo, Gonzalez, "FEA Analysis and Optimization of Rotor Models in PMSMs fitted with Bonded Rare-Earth Magnets", RE&PQJ (Prius 2004 rotor data) |
| R7 | EMWorks application note "Understanding the performance of the 2004 Prius electric motor" |

## Geometry: sourced vs estimated

| Input | Value | Status | Basis |
|---|---|---|---|
| Dso | 269.24 mm | Sourced | R2 (10.600 in), R5 |
| Dsi | 161.93 mm | Sourced | R2 (6.375 in) |
| L | 83.56 mm | Sourced | R5; R1 gives 3.3 in (83.8 mm) |
| Q, 2p | 48, 8 | Sourced | R1, R3, R5 |
| g | 0.75 mm | Sourced | R5; R2 rotor diameter 6.314 in implies 0.77 mm |
| wt | 7.62 mm | **Estimated** | 0.300 in on R2 Fig. 21; label not given in the figure |
| hy | 20.1 mm | **Estimated** | 1.320 in on R2 Fig. 21 read as slot depth (33.5 mm) |
| bso | 1.93 mm | **Estimated** | 0.076 in on R2 Fig. 21 |
| hto | 1.02 mm | **Estimated** | 0.040 in on R2 Fig. 21 |
| Slot shape | flat bottom | **Simplified** | Real slot has a round bottom (R0.109 in on Fig. 21) — see FUTURE.md |
| lm | 6.5 mm | **Estimated** | Widely used value; consistent with magnet mass |
| wm | 18.9 mm | **Estimated** | 18.9 × 6.5 × 83.6 mm × 7.5 g/cm³ = 77 g = published piece mass (R6) |
| α | 148.5° | **Measured** | ORNL/TM-2005/33 Fig. 21 (D45): pocket-arm tilt 15.7° (outer wall 16.5°, inner wall 15.0°) |
| dm | 3.2 mm | **Measured** | ORNL Fig. 21 (D45): magnet top face on the measured pocket wall (r 69.7 mm at the pole centre) with the inner top corners at the d-axis |
| tb | 1.5 mm | Sourced | 1.48 mm (R6) |
| tc | 0 | **Measured** | ORNL Fig. 21 (D45): one V-shaped pocket per pole; only a 2.6 mm wide, 1.5 mm high locating tab at the vertex (not modelled), no iron post |
| Dsh (rotor core ID) | 110.64 mm | Sourced | R2 (4.356 in) |

## Winding and materials

| Input | Value | Status | Basis |
|---|---|---|---|
| Layers, pitch | single layer, full pitch (6 slots) | Sourced | R5 |
| Turns per coil | 9 | Sourced | R5, R2 ("nine copper bundles per slot") |
| Nph | 72 | Derived | 8 coils per phase × 9 turns, all in series (R1 Table 2) |
| kfill (copper/slot) | 0.45 | **Estimated** | R1 quotes 0.84, which is a gross fill measure, not copper/slot area |
| Lamination | M19, 29 gauge (0.36 mm) | Partly sourced | 0.014 in rotor lamination (R1); M19 in R5, R7 |
| Stacking factor | 0.94 | Sourced | R7 |
| Magnet | N28EH-class NdFeB (Br 1.06 T) | **Estimated** | Rated to 220 °C (R3) implies a high-coercivity grade; early-2000s designs used high heavy-rare-earth, low-Br grades (Paul, CP5). N38UH (Br 1.26 T) gave no-load psi_1 +23 % vs measured; the MEC matches with Br about 1.01 T at 25 °C (D51) |

## Consistency check on Nph = 72 (hand calculation)

Measured back-EMF at 1000 rpm: 85.7 V LL rms → 49.5 V phase rms, f = 66.7 Hz.
With winding factor 0.966 (q = 2, full pitch): fundamental flux per pole
Φ1 = 49.5 / (4.44 × 66.7 × 72 × 0.966) = 2.40 mWb.
Pole area π × 160.4 × 83.6 / 8 = 5270 mm² → fundamental gap flux density peak
B1 = Φ1 × π / (2 × A) = 0.72 T. This is plausible for an IPMSM; with 36 turns it
would be 1.43 T, which is not. So Nph = 72 is consistent with the measurement.

## Measured data available for later checks

See `prius2004_test_data.csv`. Points to note:

- **Note A — locked-rotor torque (interpretation D53, Paul):** R3 Table 3.2 gives 74 N·m at 50 A and
  339 N·m at 250 A (ORNL measured, peak values); R3 Table 6.3 gives 140 / 260 / 400 N·m at 75 / 150 / 250 A.
  These are not contradictory: the 400 N·m figures come from published Toyota documents (Toyota's tuned
  controller), while ORNL measured with a cruder set-up, so its torques should be somewhat lower. At CP8 treat
  the ORNL measurements as approximate lower limits and the Toyota figures as the upper reference.
  R4 (ORNL/TM-2004/185, `references/Pub57343.pdf`) holds torque vs current angle for the comparison.
- **Note B — inductances:** R3 quotes 5 mH and 1.92 mH; the text says Lq > Ld, so most likely
  Lq ≈ 5 mH and Ld ≈ 1.92 mH (static, conditions not stated). Use for plausibility only.
- **Rated current:** 230 A rms (R7) gave Imax = 325 A peak until CP8; since D66 Imax = 250 A rms = 353.55 A peak, the highest current ORNL tested (R4 Figs. 9-10, currents taken as rms).
- **Efficiency map:** R3 Appendix B Table B-1 has several hundred measured operating points
  (speed, torque, powers, voltages, currents, stator temperature). Transcribe for CP8 if wanted.

## CP4 refit of the V geometry (D43, 2026-11-14)

Paul supplied the EMWorks flux-density plot of their Prius 2004 model (R7, figure 6, windings
excited). Measured from the image (scale from the 110.64 mm rotor core ID, about 0.76 mm per pixel,
magnet pixels folded onto one pole): magnet inner edge at the pole centre r = 67.2 mm, outer
corners r = 78.3 mm. Keeping the sourced / mass-derived magnet size (18.9 x 6.5 mm) and the 2.0 mm
post, the fit is alpha = 165 deg, dm = 2.0 mm (vertex r 66.8, corner r 78.2): rotor yoke under the
pole centre 11.5 mm (was 7.6), q-axis rib 15.0 mm (was 13.8). The image's magnet angular span
(about +-12.8 deg) is not used: the magnet ends sit in high-field colours and are under-counted.
Paul's visual check agreed: "slightly more material between the bottom of the V and the ID".

Paul's review (D44): 165 deg looks too flat; alpha set to 155 deg (dm 2.0 mm kept): magnet inner edge at
the pole centre r = 65.4 mm, rotor yoke 10.0 mm, q-rib 14.6 mm. To be settled from the dimensioned rotor
schematic in ORNL/TM-2005/33 Fig. 21 (page 32 of the PDF; vector drawing whose text layer holds 0.300,
0.349, ø0.360, 0.080, 0.230, ø4.356, 4.152, ø6.314, 0.060, 0.056, ø10.600, 0.474, 0.094, R0.109, R0.234,
6.375, 1.320, 0.076, ø0.222, 0.124, 0.040 in and two 30.000 deg angles, not yet assigned to features).

## ORNL/TM-2005/33 Fig. 21 measured (D45, 2026-11-14)

Paul supplied a clean capture of Fig. 21 ("2004 Prius Stator Lamination", rotor drawn in blue). Scale from
the rotor OD circle ø6.314" (196.3 px -> 62.18 px/in, 0.41 mm/px); check: core ID measures ø4.355"
(drawing ø4.356"). Pocket outlines of all 8 poles folded onto one pole (pole centres at 22.5 + 45 k deg,
symmetric to 0.04 mm):

| Feature | Measured | Model (alpha 148.5, dm 3.2, tc 0) |
|---|---|---|
| Pocket arm tilt from tangential | 16.5 deg (outer wall), 15.0 deg (inner wall) | 15.75 deg |
| Pocket outer wall at the pole centre | r 69.7 mm | 69.7 mm |
| Pocket thickness normal to the arm | 6.56 mm | lm 6.5 mm |
| Bottom of the V (inner wall, 2 deg off centre) | r 62.9 mm | rotor yoke 8.1 mm |
| Pocket end (meets the bridge) | +-16 to 18 deg, r 78.8 mm | pocket edge +-16.2 deg |
| Bridges | 0.060" and 0.056" (1.52 / 1.42 mm) | tb 1.5 mm |
| Straight arm length | about 20.5 mm | magnet 18.9 mm + end air |
| Fit to the pocket walls (8 angles) | | rms 0.34 mm inner, 0.31 mm outer |

Other rotor dimensions on the drawing: rotor OD ø6.314" (160.38 mm, i.e. g = 0.776 mm with the
ø6.375" bore; model keeps g = 0.75 mm from R5 as the likely design nominal, D46), core ID ø4.356", 4.152" across the ID keys (not
modelled). Stator dimensions on the same figure (ø10.600, ø6.375, 0.300 tooth, 1.320, 0.076, 0.040,
R0.109 ...) were used in WP02.

The EMWorks-plot fit (D43) and Paul's 155 deg (D44) are superseded: the dissection drawing places
the bottom of the V at r ~ 63 mm (rotor yoke ~ 8 mm under the pole centre), close to the original
estimate. The EMWorks colour-based reading was probably biased by high-field colours at the vertex.

## ORNL/TM-2004/185 (R4) data read at WP17 (2026-11-14)

- **Mechanical losses, Fig. 15** (motor shaft speed, W; read from the plot, about +-15 W): rotor (bearings and
  windage) about 30 at 1000 rpm, 100 at 2000, 160 at 3000, 240 at 4000, 330 at 5000, 470 at 6000; gears 1650 W and
  total 2370 W at 6000 rpm (gears and planetary are not part of the motor). The 470 W point sets the default
  mechanical-loss constant C = 9.5 W s^2/m^4 (D60).
- **Torque vs load angle at 150 A, Fig. 11:** measured peak about 275 N m near 32 deg mechanical load angle; split
  into synchronous 176 N m and reluctance 120 N m amplitudes (ratio 1.47). Current amplitude definition (peak vs
  rms) to be settled at CP8 (Note A): the MEC MTPA torque is 213 N m at 150 A peak and about 270 N m at 212 A
  peak (= 150 A rms).

## CP7 interpretation (D63, Paul, 2026-11-14)

- **ORNL currents are taken as rms.** The reports are ambiguous, but Paul judges it most likely that ORNL's
  currents (R3 Tables 3.2 / 6.3, R4 Figs. 9-11) are rms values. Every comparison with ORNL current values states
  this assumption and converts to peak (x sqrt 2) for the model, whose currents are peak (D12). Example: 150 A rms
  = 212 A peak, where the MEC MTPA torque is about 270 N m vs about 275 N m measured (R4 Fig. 11).
- **Bus voltage.** ORNL tested at a bus voltage convenient for their supply (500 V in the design file). Toyota's
  boost converter sets the bus between about 200 V and over 700 V per operating condition to maximise
  motor-inverter efficiency; the motor could produce more power at higher voltage, but Toyota limits it to about
  50 kW for fuel economy. The 50 kW rating is therefore not a 500 V capability figure.
- **Efficiency.** As with torque, ORNL's measured efficiencies are a lower limit, not what Toyota's controls
  achieve; Paul expects the true peak efficiency to be close to the model's 96 %. Magnet eddy-current loss
  (excluded in v1) is larger than commonly assumed: see FUTURE.md.

## R4 locked-rotor test method and Fig. 10 (read at CP8, D65)

- Method (R4 p. 6-7, Figs. 6-8): wheel axle locked, rotor angle by a pointer; a **DC supply** drives Ia through phase
  a and -0.5 Ia through phases b and c ("the instantaneous values of the three-phase current phasors" at the instant
  phase a peaks); Ia is called the "current amplitude". This reads as the peak of the equivalent sinusoidal current,
  against the rms assumption of D63 — for Paul at CP8.
- Fig. 10 peak torque vs current amplitude: 141 N m at 75 A, 277 at 150 A, 347 at 200 A, 408 at 250 A.
- Fig. 9: torque is zero from 0 to about 12 deg mechanical before rising (gear backlash in the drive train), so the
  load-angle values are offset; peak torque near 30 deg mechanical for all currents.

CP8 (D66, Paul): ORNL currents stay rms for now; Ref-V Imax set to 250 A rms = 353.55 A peak.
