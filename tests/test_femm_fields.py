"""benchmarks/femm/fields.py: reading a FEMM solution and fluxes through cuts (P5 error-source study)."""

import math

import numpy as np
import pytest

from benchmarks.femm import fields as FF

pytestmark = pytest.mark.femm

ANS = """[Format]      =  4.0
[Depth]       =  10
[LengthUnits] =  millimeters
[BlockProps]  = 1
  <BeginBlock>
    <BlockName> = "Air"
  <EndBlock>
[NumBlockLabels] = 1
0.5 0.5 1 -1 0 0 0 1 0
[Solution]
5
0 0 {a0} 0
2 0 {a1} 0
2 2 {a2} 0
0 2 {a3} 0
-30 0 0 0
2
0 1 2 0 0 0 0 0
0 2 3 0 0 0 0 0
"""


def write(tmp_path, A):
    p = tmp_path / "t.ans"
    p.write_text(ANS.format(a0=A(0, 0), a1=A(2, 0), a2=A(2, 2), a3=A(0, 2)))
    return p


def test_uniform_field(tmp_path):
    B = 1.5                                    # T along +y: A = -B x (x in m)
    sol = FF.read_ans(write(tmp_path, lambda x, y: -B * x * 1e-3))
    assert sol.depth_mm == 10 and sol.label_material == ["Air"] and sol.tri.shape == (2, 3)
    F = FF.Field(sol, 0.0, r_split=0.0)        # nothing treated as rotor
    assert np.allclose(F.B, [[0, B], [0, B]])
    # flux through a 1 mm cut across the field, depth 10 mm: 1.5 T * 1e-3 m * 1e-2 m
    assert abs(F.flux_through((0.5, 1.0), (1.5, 1.0), sol.depth_mm)) == pytest.approx(1.5e-5)


def test_rotor_nodes_turn_with_the_rotor(tmp_path):
    sol = FF.read_ans(write(tmp_path, lambda x, y: 0.0))
    xy = FF.to_mec_frame(sol, math.radians(90), r_split=10.0)   # the four square nodes are "rotor"
    # clockwise by 90 deg: (2, 0) -> (0, -2); the far node (-30, 0) is stator and stays
    assert np.allclose(xy[1], [0, -2]) and np.allclose(xy[4], [-30, 0])
