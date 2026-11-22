"""Stator and rotor geometry.

Regions, areas, path lengths and drawing polygons for each MEC branch;
geometric validation. Rotor topologies (BarRotor, VRotor) share one
plug-in interface; slot shapes sit behind a small interface so round-bottom
slots can be added later (FUTURE.md).

Stator: WP04 (stator.py). Rotors: WP05 (rotor.py, D27-D30). Drawing: WP06 (draw.py, D32).
DXF export of the lamination outlines: WP29b (dxf.py, D99).
"""
