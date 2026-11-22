"""Build the made-up designs of the WP25 benchmark set and write them to ``benchmarks/set/``.

Run from the repository root:  python benchmarks/make_benchmark_set.py

The set itself (which files, topology, winding type, provenance) is listed in ``benchmarks/benchmark_set.py``.
The reference designs are kept as JSON files only; the two designs here fill the coverage gaps (bar rotor with a
distributed winding; V rotor with tooth coils). Values are tagged:
  [M] made up for the benchmark set (WP25), chosen to be plausible, not to match any product
"""

from pathlib import Path

from fluxpathsim.model import BarRotor, Materials, MotorDesign, OperatingSpec, Stator, VRotor, Winding

HERE = Path(__file__).resolve().parent
SET = HERE / "set"


def bench_i4_industrial() -> MotorDesign:
    return MotorDesign(
        name="Bench-I4: 36-slot / 4-pole industrial bar IPMSM (made-up)",
        description="Distributed double-layer winding (q = 3, 8/9 pitch), one bar magnet per pole, 400 V AC "
                    "(560 V DC) class, about 8 kW, 3000 rpm base. Small-industrial IPMSM class (spec §7.2). "
                    "Invented for the WP25 benchmark set; not a real product.",
        source="Made-up design (WP25)",
        stator=Stator(Dso_mm=150.0, Dsi_mm=90.0, L_mm=100.0, Q=36,   # [M]
                      g_mm=0.5, wt_mm=4.2, hy_mm=13.0,               # [M] tooth / yoke about 1.5 T at no load
                      bso_mm=2.5, hto_mm=0.8),                       # [M]
        rotor=BarRotor(lm_mm=3.5, wm_mm=40.0, dm_mm=3.0, tb_mm=1.0,  # [M]
                       Dsh_mm=32.0),                                 # [M]
        winding=Winding(poles=4, Nph=108,                            # [M] 9 turns per coil, 12 coils per phase
                        layers=2, coil_pitch_slots=8, a=1, kfill=0.42),
        materials=Materials(steel="M19-29G", kst=0.95, magnet="N42SH",
                            Tm_C=80.0, conductor="copper", Tw_C=120.0),  # [M]
        operating=OperatingSpec(Vdc_V=560.0, Imax_A=20.0,            # [M] 14 A rms, 7.6 A/mm2 rms
                                mmax=0.95, speed_max_rpm=4500.0),
    )


def bench_v10_fscw() -> MotorDesign:
    return MotorDesign(
        name="Bench-V10: 12-slot / 10-pole V IPMSM with tooth coils, 48 V (made-up)",
        description="Concentrated double-layer winding (tooth coils), single V per pole with a centre post, "
                    "48 V, about 1.7 kW peak, 120 mm OD x 45 mm. Light-EV / servo class. Invented for the WP25 "
                    "benchmark set; not a real product.",
        source="Made-up design (WP25)",
        stator=Stator(Dso_mm=120.0, Dsi_mm=76.0, L_mm=45.0, Q=12,    # [M]
                      g_mm=0.5, wt_mm=9.5, hy_mm=6.5,                # [M]
                      bso_mm=2.0, hto_mm=1.2),                       # [M]
        rotor=VRotor(lm_mm=3.0, wm_mm=9.0, alpha_deg=130.0, dm_mm=1.5,  # [M]
                     tb_mm=0.8, tc_mm=1.5, Dsh_mm=36.0),             # [M] 1.5 mm centre post
        winding=Winding(poles=10, Nph=40,                            # [M] 20 turns per coil, 2 parallel paths
                        layers=2, coil_pitch_slots=1, a=2, kfill=0.45),
        materials=Materials(steel="M19-29G", kst=0.95, magnet="N42SH",
                            Tm_C=80.0, conductor="copper", Tw_C=120.0),  # [M]
        operating=OperatingSpec(Vdc_V=48.0, Imax_A=80.0,             # [M] 57 A rms, 15 A/mm2 rms (peak rating)
                                mmax=0.95, speed_max_rpm=6000.0),
    )


DESIGNS = {
    "bench_i4_industrial": bench_i4_industrial,
    "bench_v10_fscw": bench_v10_fscw,
}


def main() -> None:
    SET.mkdir(exist_ok=True)
    for stem, make in DESIGNS.items():
        path = make().save(SET / stem)
        print("wrote", path.relative_to(HERE.parent))


if __name__ == "__main__":
    main()
