"""CP8 API freeze (approved by Paul at CP8, 2026-11-14, D66).

The project API, the results core and the machine-type extension mechanism (D31) are what scripts and the GUI
(P4) build on. If this test fails an approved interface is changing: stop and get Paul's agreement (execution plan
§2.2), record the decision, then update the snapshot. Additions to the result dataclasses are allowed only as new
fields with defaults (D31 rule 1); renames and removals are not.
"""

import dataclasses
import inspect

from fluxpathsim import api, performance, report, results

FROZEN_SIGNATURES = {
    "api.validate": "(design) -> 'list'",
    "api.run": "(design, options: 'RunOptions | None' = None, progress: 'Optional[Callable[[int, int], Any]]' = None)",
    "api.sweep": "(design, parameter: 'str', values, options: 'RunOptions | None' = None) -> 'SweepResult'",
    "api.load": "(path)",
    "api.save": "(design, path)",
    "report.to_json": "(res, path) -> 'Path'",
    "report.to_csv": "(res, path_stem) -> 'list[Path]'",
    "report.to_pdf": "(res, path) -> 'Path'",
    "report.to_dict": "(res) -> 'dict'",
    "performance.machine_model": "(design, kind: 'str | None' = None, **kw)",
    "performance.register_machine": "(kind: 'str', cls) -> 'None'",
}

FROZEN_FIELDS = {
    "RunOptions": ["map_settings", "loss_settings", "efficiency_map", "n_eff_speed", "n_eff_torque", "back_emf_rpm",
                   "noload_positions", "cache", "rotor_kw"],
    "Results": ["design_name", "machine_type", "mode", "points", "rated", "envelope", "efficiency_map", "back_emf",
                "machine", "flags", "issues", "field_B_noload", "field_B_rated", "flux_map", "timings", "info"],
    "OperatingPoint": ["rpm", "i_d", "i_q", "T_em", "T_shaft", "lambda_d", "lambda_q", "v_d", "v_q", "losses", "Imax",
                       "Vmax", "p", "region", "notes"],
    "PMParameters": ["psi_m_Wb", "psi_d0_Wb", "Ld_app_H", "Lq_app_H", "Ldd_H", "Lqq_H", "Ldq_H", "Ld_small_H", "Rs_ohm",
                     "L_end_H", "rated_id_A", "rated_iq_A"],
    "Flag": ["level", "code", "message", "value", "limit"],
    "BackEMF": ["rpm", "E1_LL_rms_V", "E_LL_rms_V", "E_LL_peak_V", "harmonics", "psi_1_Wb"],
    "SweepResult": ["parameter", "values", "results", "errors"],
}

FROZEN_PROPERTIES = {
    "OperatingPoint": ["I", "I_rms", "gamma_deg", "V", "V_LL_rms", "omega_m", "P_shaft", "P_in", "efficiency",
                       "power_factor", "current_ok", "voltage_ok"],
    "Results": ["base_speed_rpm", "max_power_W", "warnings"],
}

CLASSES = {"RunOptions": api.RunOptions, "Results": results.Results, "OperatingPoint": performance.OperatingPoint,
           "PMParameters": results.PMParameters, "Flag": results.Flag, "BackEMF": results.BackEMF,
           "SweepResult": api.SweepResult}


def _obj(path):
    mod, name = path.split(".")
    return getattr({"api": api, "report": report, "performance": performance}[mod], name)


def test_signatures_frozen():
    current = {k: str(inspect.signature(_obj(k))) for k in FROZEN_SIGNATURES}
    assert current == FROZEN_SIGNATURES


def test_result_fields_frozen():
    current = {k: [f.name for f in dataclasses.fields(c)] for k, c in CLASSES.items()}
    assert current == FROZEN_FIELDS


def test_properties_present():
    for k, names in FROZEN_PROPERTIES.items():
        for n in names:
            assert isinstance(inspect.getattr_static(CLASSES[k], n), property), (k, n)


def test_extension_mechanism():
    assert "pm" in performance._MACHINES
    assert performance._MACHINES["pm"] is performance.PMMachine
    for name in ("from_design", "max_torque", "torque_request", "point", "point_I_gamma", "mtpa", "base_speed"):
        assert callable(getattr(performance.PMMachine, name))
    assert performance.PMMachine.kind == "pm"
