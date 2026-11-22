"""FEMM 4.2 models of a design (WP29; generator from WP07, D81).

* :mod:`fluxpathsim.femm.model` — ``MotorDesign`` -> FEMM model description (nodes, segments, arcs, block labels,
  materials, circuits, the air-gap element). Full machine, rotor drawn at angle 0.
* :mod:`fluxpathsim.femm.mesh` — mesh settings: presets ``coarse`` / ``normal`` / ``fine`` and the WP25 study settings.
* :mod:`fluxpathsim.femm.fem_writer` — writes a model as a FEMM 4.2 ``.fem`` file (format 4.0) without FEMM, and reads
  ``.fem`` files back.
* :mod:`fluxpathsim.femm.export` — :func:`export_femm`: a design at an operating point and rotor angle, ready to mesh
  and solve in FEMM, with a side note on how to read the results.

* :mod:`fluxpathsim.femm.slot_ac` — one slot of a bar (hairpin) design as a time-harmonic model for the WP32 AC-factor
  check (driven by ``benchmarks/femm/slot_ac.py``).

Driving FEMM through pyfemm (solving point lists, the accuracy harness) stays in ``benchmarks/femm``.
"""
