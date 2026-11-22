"""D118: FEMM model option lump_bars (same-phase bars of a slot as one block) and the lumped mesh settings."""

import math

import numpy as np
import pytest

from fluxpathsim import api
from fluxpathsim.femm import mesh as M
from fluxpathsim.femm.model import _bar_groups, build_model, check_model
from fluxpathsim.model import derived

REF_H = "benchmarks/ref_h_hairpin.ipm.json"
PRIUS = "benchmarks/ref_v_prius2004.ipm.json"


def _area(p):
    p = np.asarray(p, float)
    x, y = p[:, 0], p[:, 1]
    return 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def test_bar_groups_runs():
    C = np.zeros((3, 4))
    C[0, :2] = 1
    C[1, 2:] = -1
    assert _bar_groups(C) == [(0, 1), (2, 3)]
    C[0, 1] = -1
    assert _bar_groups(C) == [(0, 0), (1, 1), (2, 3)]


def test_lumped_ref_h_turns_regions_and_tiling():
    d = api.load(REF_H)
    full = build_model(d, **M.get("normal").build_kwargs(d))
    lump = build_model(d, **M.get("gap-half-lumped").build_kwargs(d))
    assert check_model(lump) == []
    for c in "ABC":                                     # same signed turns per circuit
        assert sum(l.turns for l in lump.labels if l.circuit == c) == sum(l.turns for l in full.labels if l.circuit == c)
        assert (sum(abs(l.turns) for l in lump.labels if l.circuit == c)
                == sum(abs(l.turns) for l in full.labels if l.circuit == c))
    assert len(lump.nodes) < 0.4 * len(full.nodes)
    wl = [l for l in lump.labels if l.region.startswith("winding[")]
    assert len(wl) == d.stator.Q                        # Ref-H: one phase per slot -> one block per slot


def test_lumped_blocks_tile_winding_region():
    from fluxpathsim.femm.model import _lumped_bar_polygons
    d = api.load(REF_H)
    der = derived(d)
    st, w = der.stator, der.winding
    groups = [(0, 3), (4, 4), (5, w.bars.n_bars - 1)]
    polys = _lumped_bar_polygons(st, 0, w.bars, groups)
    assert sum(_area(p) for p in polys) == pytest.approx(_area(st.winding_polygon(0)), rel=1e-9)
    bars = st.bar_polygons(0, w.bars)
    for (p0, p1), poly in zip(groups, polys):           # each block holds its own bars' centres
        from fluxpathsim.femm.model import point_in_polygon
        for i in range(p0, p1 + 1):
            cx, cy = np.mean(bars[i], axis=0)
            assert point_in_polygon(cx, cy, poly)


def test_round_wire_unchanged():
    d = api.load(PRIUS)
    a = build_model(d, **M.get("gap-half").build_kwargs(d))
    b = build_model(d, **M.get("gap-half-lumped").build_kwargs(d))
    assert a.nodes == b.nodes and [(l.region, l.turns) for l in a.labels] == [(l.region, l.turns) for l in b.labels]


def test_mesh_names_accept_presets():
    names = M.names()
    for n in ("fine", "normal", "coarse", "baseline", "gap-half-lumped", "coarse-lumped"):
        assert n in names
        M.get(n)
    assert "lumped" in M.get("gap-half-lumped").describe()
