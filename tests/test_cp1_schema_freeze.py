"""CP1 schema freeze (2026-11-13, D19).

Input field names were approved at CP1. If this test fails, an approved
interface is changing: stop and get Paul's agreement (execution plan §2.2),
record the decision in DECISIONS.md, bump FORMAT_VERSION if old files would
no longer load, then update the snapshot below.
"""

from fluxpathsim.model import FORMAT_VERSION, INPUT_GROUPS, ROTOR_CLASSES, MotorDesign

FROZEN = {
    "design": ["format_version", "name", "description", "source", "stator", "rotor", "winding",
               "materials", "operating", "overrides"],
    # D108 (2026-11-19, WP31, plan v1.1 §3 "Stator.slot_type"): bar slots; optional with v1 defaults; old files load.
    "stator": ["Dso_mm", "Dsi_mm", "L_mm", "Q", "g_mm", "wt_mm", "hy_mm", "bso_mm", "hto_mm", "slot_type", "bs_mm",
               "liner_mm"],
    # D30 (2026-11-14, Paul): magnet_fill added; wm is the magnet slot width. Old files load (default 1).
    "rotor.I": ["topology", "lm_mm", "wm_mm", "magnet_fill", "dm_mm", "tb_mm", "Dsh_mm"],
    "rotor.V": ["topology", "lm_mm", "wm_mm", "magnet_fill", "alpha_deg", "dm_mm", "tb_mm", "tc_mm", "Dsh_mm"],
    # D120 (2026-11-20, WP34, plan v1.1 §3 "Rotor union member VV"): double V; a new discriminator value, old files
    # load unchanged. Outer layer under the single V's names, inner layer with 2; tb2 / magnet_fill2 optional (Q6).
    "rotor.VV": ["topology", "lm_mm", "wm_mm", "magnet_fill", "alpha_deg", "dm_mm", "tb_mm", "tc_mm", "lm2_mm",
                 "wm2_mm", "alpha2_deg", "dm2_mm", "tc2_mm", "tb2_mm", "magnet_fill2", "Dsh_mm"],
    # D125 (2026-11-20, WP36, plan v1.1 §3 "Rotor union member SPM"): surface magnets; a new discriminator value, old
    # files load unchanged. lm_mm is the radial magnet thickness hm.
    "rotor.SPM": ["topology", "lm_mm", "pole_arc", "magnetization", "sleeve_mm", "Dsh_mm"],
    "winding": ["poles", "Nph", "layers", "coil_pitch_slots", "a", "kfill", "hairpin_layers", "bar_width_mm",
                "bar_height_mm", "bar_enamel_mm",    # D108: hairpin layers (2 bars per slot each) and bar size
                "hairpin_leg_ext_mm", "hairpin_weld_mm"],   # D112 (WP32): hairpin end turns; optional, old files load
    # D63 (2026-11-14, Paul at CP7): loss-model inputs added as optional fields; old files load unchanged.
    "materials": ["steel", "kst", "magnet", "Tm_C", "conductor", "Tw_C", "iron_harmonic_factor"],
    "operating": ["Vdc_V", "Imax_A", "mmax", "speed_max_rpm", "speed_points", "speeds_rpm", "control",
                  "fixed_I_A", "fixed_gamma_deg"],
    # D104 (2026-11-19, WP30 part 2, plan v1.1 §3 "optional wire overrides"): wire_awg, wire_strands; old files load.
    # D112 (2026-11-19, WP32, plan v1.1 §5 / Q4): end_leakage_coeff for every winding; optional, old files load.
    "overrides": ["end_turn_length_mm", "Rs_ohm", "end_leakage_coeff", "carter", "mech_loss_W_per_krpm2", "wire_awg",
                  "wire_strands"],
}


def current() -> dict:
    out = {"design": list(MotorDesign.model_fields)}
    out |= {k: list(c.model_fields) for k, c in INPUT_GROUPS.items()}
    out |= {f"rotor.{t}": list(c.model_fields) for t, c in ROTOR_CLASSES.items()}
    return out


def test_input_field_names_frozen_at_cp1():
    assert current() == FROZEN


def test_file_format_version_at_cp1():
    assert FORMAT_VERSION == 1
