"""FEMM 4.2 model generator and comparison harness (WP07, plan Phase P5; D2: FEA checks consolidated here).

Development tool, not part of the ``fluxpathsim`` package. Paul runs it on his Windows machine with FEMM 4.2 and
``pyfemm``; everything that does not need FEMM (the model description, the point lists, reading and comparing
results) is tested in Claude's workspace with :mod:`benchmarks.femm.fake`.

* :mod:`benchmarks.femm.model` — ``MotorDesign`` -> FEMM model description (nodes, segments, arcs, block labels,
  materials, circuits, the air-gap boundary). Full machine, rotor drawn at angle 0, rotation by the periodic
  air-gap element (AGE), so the mesh is not rebuilt for each rotor position.
* :mod:`benchmarks.femm.driver` — draws the model in FEMM through ``pyfemm`` and solves lists of points
  (rotor angle, id, iq), writing one CSV row per solve.
* :mod:`benchmarks.femm.points` — the point lists of each stage (no load, MTPA, map), on the MEC's own rotor
  positions and current grid.
* :mod:`benchmarks.femm.reader` — reads the CSV and compares with the MEC (report + plots).
* :mod:`benchmarks.femm.run_femm` — the command line Paul uses: ``check``, ``build``, ``noload``, ``mtpa``,
  ``map``, ``compare``. Step-by-step guide: ``docs/FEMM_GUIDE.md``.
"""
