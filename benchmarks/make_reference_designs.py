"""Build the reference designs and write them as .ipm.json files (Ref-V, Ref-I; Ref-H hairpin, WP33; Ref-W double V,
WP34; Ref-S surface magnets, WP36).

Run from the repository root:  python benchmarks/make_reference_designs.py

Every value is tagged in a comment:
  [S] sourced from a public document (see prius2004_reference_data.md)
  [E] estimated (consistency check, typical practice or reading of a drawing)
  [M] made up for the Ref-I design (reviewed by Paul at CP1) and the Ref-H hairpin design (WP33), Ref-W (WP34) and
      Ref-S (WP36)
"""

from pathlib import Path

from fluxpathsim.model import (BarRotor, DoubleVRotor, Materials, MotorDesign, OperatingSpec, Stator,
                           SurfaceRotor, VRotor, Winding)

HERE = Path(__file__).resolve().parent


def ref_v_prius2004() -> MotorDesign:
    return MotorDesign(
        name="Ref-V: 2004 Toyota Prius traction motor",
        description="48-slot / 8-pole single-V IPMSM, 50 kW, 400 N.m. "
                    "Public data from ORNL reports; unpublished dimensions estimated.",
        source="ORNL/TM-2004/137, ORNL/TM-2005/33, ORNL/TM-2006/423 (+ see prius2004_reference_data.md)",
        stator=Stator(
            Dso_mm=269.24,   # [S] 10.600 in, ORNL/TM-2005/33 Fig. 21; 269.24 mm also in Opera study
            Dsi_mm=161.93,   # [S] 6.375 in, ORNL/TM-2005/33 Fig. 21
            L_mm=83.56,      # [S] 83.56 mm (ORNL-based Opera study); ORNL gives 3.3 in
            Q=48,            # [S]
            g_mm=0.75,       # [S] 0.75 mm design nominal (D46); ORNL drawing implies 0.776, not adopted
            wt_mm=7.62,      # [E] 0.300 in on ORNL Fig. 21, read as tooth width
            hy_mm=20.1,      # [E] from 1.320 in on Fig. 21 read as tooth length (slot depth 33.5 mm)
            bso_mm=1.93,     # [E] 0.076 in on Fig. 21, read as slot opening
            hto_mm=1.02,     # [E] 0.040 in on Fig. 21, read as tooth-tip height
        ),
        rotor=VRotor(
            lm_mm=6.5,       # [E] widely used 6.5 mm; consistent with 77 g magnet mass
            wm_mm=18.9,      # [E] 18.9 x 6.5 x 83.6 mm x 7.5 g/cm3 = 77 g, matching the published 77 g piece
            alpha_deg=148.5, # [M] measured from ORNL/TM-2005/33 Fig. 21 (D45): pocket-arm tilt 15.7 deg
            dm_mm=3.2,       # [M] ORNL Fig. 21 (D45): magnet top face on the measured pocket wall, inner top corners at x = 0
            tb_mm=1.5,       # [S] 1.48 mm bridge (Abad et al., Prius 2004 model)
            tc_mm=0.0,       # [M] ORNL Fig. 21 (D45): one V pocket per pole, no center post (small locating tab only)
            Dsh_mm=110.64,   # [S] 4.356 in rotor-core inner diameter, ORNL Fig. 21
        ),
        winding=Winding(
            poles=8,         # [S]
            Nph=72,          # [S] 9 turns per coil, 8 coils per phase in series (single layer);
                             #     checked against measured back-EMF in prius2004_reference_data.md
            layers=1,        # [S] single layer
            coil_pitch_slots=6,  # [S] full pitch (q = 2)
            a=1,             # [S] series connection (ORNL/TM-2004/137 Table 2)
            kfill=0.45,      # [E] copper / slot area; ORNL 0.84 figure is a gross fill measure
        ),
        materials=Materials(
            steel="M19-29G",  # [E] 0.014 in (29 gauge) laminations [S]; M19 grade typical in Prius models
            kst=0.94,         # [S] stacking factor 0.94 (EMWorks model)
            magnet="N28EH",   # [E] D51: early-2000s high-Dy grade (Paul, CP5); ORNL rotor rated to 220 degC.
                              # Was N38UH (Br 1.26 T), which put no-load psi_1 23 % above the measurement.
            Tm_C=25.0,        # [S] 25 degC: temperature of the measured back-EMF test
            conductor="copper",
            Tw_C=100.0,       # [E]
        ),
        operating=OperatingSpec(
            Vdc_V=500.0,      # [S] boosted bus up to 500 V
            Imax_A=353.55,    # [S] 250 A rms x sqrt(2): ORNL tested to 250 A (currents taken as rms, D63); Paul at CP8 (D66). Was 325 A (230 A rms, EMWorks)
            mmax=0.95,
            speed_max_rpm=6000.0,  # [S]
        ),
    )


def ref_i_oilpump() -> MotorDesign:
    return MotorDesign(
        name="Ref-I: 48 V oil-pump IPMSM (made-up)",
        description="9-slot / 6-pole concentrated winding, single bar magnet per pole. "
                    "~1 kW class, 48 V, oil-immersed. Invented for testing; not a real product.",
        source="Made-up design (D3); reviewed by Paul at CP1",
        stator=Stator(
            Dso_mm=80.0, Dsi_mm=44.0, L_mm=40.0, Q=9,  # [M]
            g_mm=0.4,     # [M]
            wt_mm=9.0,    # [M] CP1: widened from 6.5 mm; S3 rule gives 8.84 mm for 1.6 T no-load tooth peak (D18)
            hy_mm=6.0,    # [M] CP2-pre: raised from 4.5 mm for low back-iron B (about 1.2 T); suits segmented-tooth stators pressed into a can (D25)
            bso_mm=2.0, hto_mm=1.0,  # [M]
        ),
        rotor=BarRotor(
            lm_mm=2.5, wm_mm=14.0, dm_mm=2.0, tb_mm=0.7,  # [M]
            Dsh_mm=12.0,  # [M]
        ),
        winding=Winding(
            poles=6, Nph=45,   # [M] 3 coils/phase x 15 turns, series; psi_m target ~0.017 Wb
            layers=2, coil_pitch_slots=1, a=1, kfill=0.40,  # [M]
        ),
        materials=Materials(steel="M270-35A", kst=0.95, magnet="N42SH",
                            Tm_C=120.0, conductor="copper", Tw_C=130.0),  # [M] oil at ~120 degC
        operating=OperatingSpec(Vdc_V=48.0, Imax_A=45.0, mmax=0.95, speed_max_rpm=6000.0),  # [M]
    )


def ref_h_hairpin() -> MotorDesign:
    """Ref-H (WP33): made-up hairpin traction benchmark, 48 slots / 8 poles, 6 hairpin layers, single V."""
    return MotorDesign(
        name="Ref-H: 48-slot / 8-pole hairpin traction motor (made-up)",
        description="Bar-wound (hairpin) single-V IPMSM: 6 hairpin layers (12 bars per slot), full pitch, wave "
                    "connection in 4 parallel paths (Nph 24), 400 V, about 355 N m and 140 kW. Invented for the "
                    "v1.1 hairpin benchmark (WP33, CP-D); plausible proportions, not a real product.",
        source="Made-up design (WP33)",
        stator=Stator(Dso_mm=220.0, Dsi_mm=150.0, L_mm=120.0, Q=48,  # [M]
                      g_mm=0.7, hy_mm=17.0,                          # [M]
                      bso_mm=1.8, hto_mm=0.8,                        # [M] semi-closed opening over the bar stack
                      slot_type="bar", bs_mm=4.3, liner_mm=0.25),    # [M] parallel slot, tapered teeth
        rotor=VRotor(lm_mm=6.0, wm_mm=22.0, magnet_fill=1.0, alpha_deg=140.0,  # [M]
                     dm_mm=3.0, tb_mm=1.2, tc_mm=1.5, Dsh_mm=50.0),  # [M] 1.5 mm centre post
        winding=Winding(poles=8, Nph=24, layers=1, coil_pitch_slots=None, a=4,  # [M] full pitch (D110)
                        hairpin_layers=6),                           # [M] bars fill the slot (default size)
        materials=Materials(steel="M19-29G", kst=0.95, magnet="N42SH",
                            Tm_C=80.0, conductor="copper", Tw_C=120.0),  # [M]
        operating=OperatingSpec(Vdc_V=400.0, Imax_A=500.0,           # [M] 354 A rms, 23 A/mm2 rms
                                mmax=0.95, speed_max_rpm=14000.0),
    )


def ref_w_doublev() -> MotorDesign:
    """Ref-W (WP34): made-up double-V rotor on the Ref-H hairpin stator. Geometry only until the WP35 network."""
    h = ref_h_hairpin()
    return h.model_copy(update=dict(
        name="Ref-W: 48-slot / 8-pole hairpin double-V traction motor (made-up)",
        description="Bar-wound (hairpin) double-V IPMSM, the class many manufacturers build: Ref-H's 48-slot stator "
                    "and winding (6 hairpin layers, a = 4, Nph 24, 400 V) with a double-V rotor (outer V 2 x 13 x 4.5 "
                    "mm at 110 deg, inner V 2 x 24 x 5.5 mm at 115 deg, 3.8 mm channel), so only the rotor differs "
                    "from Ref-H. About 157 kW. Invented for the v1.1 double-V benchmark (WP34-35, CP-E); not a real "
                    "product.",
        source="Made-up design (WP34, WP35)",
        rotor=DoubleVRotor(lm_mm=4.5, wm_mm=13.0, alpha_deg=110.0, dm_mm=2.0, tc_mm=1.2,   # [M] outer layer
                           lm2_mm=5.5, wm2_mm=24.0, alpha2_deg=115.0, dm2_mm=4.0, tc2_mm=1.5,  # [M] inner layer
                           tb_mm=1.1, magnet_fill=1.0, Dsh_mm=50.0)))      # [M] shared bridge and fill (>= 3 x 0.36 mm, D121)


def ref_s_servo() -> MotorDesign:
    """Ref-S (WP36): made-up small surface-magnet servo motor, tooth-coil winding, round wire."""
    return MotorDesign(
        name="Ref-S: small SPM servo motor (made-up)",
        description="12-slot / 10-pole tooth-coil winding, radially magnetized surface magnets (pole arc 0.8) under a "
                    "0.3 mm glass-fibre bandage. About 10 N.m peak at 17 A peak, base speed about 3800 rpm, 320 V "
                    "bus (230 V AC mains). Invented for the v1.1 surface-magnet benchmark (WP36, CP-F); not a real "
                    "product.",
        source="Made-up design (WP36)",
        stator=Stator(Dso_mm=100.0, Dsi_mm=56.0, L_mm=60.0, Q=12,     # [M]
                      g_mm=0.5,                                      # [M] mechanical gap to the bandage
                      bso_mm=2.0, hto_mm=1.0),                       # [M] wt, hy from the S3 rule
        rotor=SurfaceRotor(lm_mm=3.5, pole_arc=0.8, magnetization="radial",   # [M]
                           sleeve_mm=0.3, Dsh_mm=16.0),                       # [M] glass-fibre bandage
        winding=Winding(poles=10, Nph=120, layers=2, coil_pitch_slots=1, a=1, kfill=0.4),   # [M] 30 turns per coil
        materials=Materials(steel="M270-35A", kst=0.96, magnet="N42SH", Tm_C=100.0, conductor="copper",
                            Tw_C=120.0),                                                    # [M]
        operating=OperatingSpec(Vdc_V=320.0, Imax_A=17.0, mmax=0.95, speed_max_rpm=4000.0),  # [M] about 3 x rated
    )


DESIGNS = {
    "ref_v_prius2004": ref_v_prius2004,
    "ref_i_oilpump": ref_i_oilpump,
    "ref_h_hairpin": ref_h_hairpin,
    "ref_w_doublev": ref_w_doublev,
    "ref_s_servo": ref_s_servo,
}


def main(stems=None) -> None:
    """Write the named designs (default: Ref-H only). The Ref-V and Ref-I files were later edited by decision
    (D45, D51, ...) and no longer equal the functions above: do not regenerate them from here."""
    import sys
    stems = stems or sys.argv[1:] or ["ref_h_hairpin"]
    for stem, make in ((k, DESIGNS[k]) for k in stems):
        path = make().save(HERE / stem)
        print("wrote", path.relative_to(HERE.parent))


if __name__ == "__main__":
    main()
