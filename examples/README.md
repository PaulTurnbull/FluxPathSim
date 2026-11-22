# examples

Runnable scripts that exercise the engine. `run_ref_motors.py` (WP20) runs both reference motors end to end
and writes PDF / JSON / CSV reports to `examples/out/`.

- `plot_materials.py` - B-H, mu_r and loss-fit plots (WP03).
- `rotor_parameter_sketch.py` - S4 rotor parameter sketch (WP05) -> `docs/S4_rotor_parameters.png`.
- `plot_cross_sections.py` - cross-sections of both reference motors (WP06) -> `docs/cross_section_*.png`.
- `fluxmap_report.py` - flux maps, timing, averaging convergence and the D54 span comparison (WP15) -> `docs/fluxmap_report.md`, `docs/fluxmap_*.png`.
- `derived_report.py` - derived parameters, reciprocity and the refinement study (WP16, CP6; about 10 min) -> `docs/derived_report.md`, `docs/derived_*.png`, `docs/refinement.png`.
- `performance_report.py` - losses, envelopes, efficiency maps and the analytic verification (WP17-19, CP7; about 1 min) -> `docs/performance_report.md`, `docs/performance_*.png`.

Run from the repository root with `PYTHONPATH=.` (or after `pip install -e .`).
- `run_ref_motors.py` - both reference motors end to end (WP20) -> `examples/out/*.pdf|json|csv`.
- `cp8_prius_comparison.py` - Prius model vs ORNL / Toyota data, both current readings (CP8) -> `docs/cp8_prius_comparison.md`, `docs/cp8_prius_torque.png`.
- `viewmodel_report.py` - the GUI view-model driven headless: input tabs, derived values, validation, a run (WP21; about 15 s) -> `docs/viewmodel_report.md`.
- `tools_report.py` - WP24 tools on the Prius: MEC network view, Compare designs, parameter sweep, plot export (about 30 s) -> `docs/tools_report.md`, `docs/tools_*.png`.
