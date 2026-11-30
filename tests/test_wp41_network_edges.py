"""WP41 (reviewer issue 4): in the MEC network view, a branch whose ends lie on opposite sides of the modelled
sector is drawn as two pieces, each ending at the sector edge, instead of one line through the unmodelled
region."""

import math
from pathlib import Path

import pytest

from fluxpathsim import api
from fluxpathsim.mec import machine
from fluxpathsim.mec.plot import draw_window, network_segments
from fluxpathsim_gui.network_view import NetworkView, solve_snapshot

ROOT = Path(__file__).resolve().parents[1] / "benchmarks"
PUBLIC = ("ref_v_prius2004", "ref_i_oilpump", "ref_h_hairpin", "ref_w_doublev", "ref_s_servo")
TOL = 1e-6


def _angle(p):
    return math.atan2(p[0], p[1])                    # drawing angle: from +y, clockwise


def _inside(p, lo, hi):
    if math.hypot(*p) < 1e-9:
        return True
    a = _angle(p)
    for k in (-1, 0, 1):                             # the window may straddle +-pi
        b = a + 2 * math.pi * k
        if lo - TOL <= b <= hi + TOL:
            return True
    return False


@pytest.mark.parametrize("name", PUBLIC)
def test_every_piece_inside_the_sector(name):
    d = api.load(ROOT / f"{name}.ipm.json")
    sp, rp = machine.machine_parts(d, saturable=True)
    from fluxpathsim.fluxmap import averaging_positions
    for th in averaging_positions(sp, 5):
        lo, hi = draw_window(sp, th)
        segs = network_segments(sp, rp, th)
        for k, a, b, kind in segs:
            assert _inside(a, lo, hi) and _inside(b, lo, hi), (name, k, kind, a, b)


def test_split_pieces_add_up_and_meet_the_edges():
    d = api.load(ROOT / "ref_i_oilpump.ipm.json")
    sp, rp = machine.machine_parts(d, saturable=True)
    s = solve_snapshot(d, "no_load")
    lo, hi = draw_window(sp, s.theta_r)
    split = [b for b in s.branches if len(b.segments()) == 2]
    assert len(split) >= 2                            # Ref-I at no load had 4 lines through the unmodelled region
    for b in split:
        (a1, p1), (p2, b2) = b.segments()
        assert {round(_angle(p1), 9), round(_angle(p2), 9)} <= {round(lo, 9), round(hi, 9)} | {
            round(lo - 2 * math.pi, 9), round(hi - 2 * math.pi, 9), round(lo + 2 * math.pi, 9), round(hi + 2 * math.pi, 9)}
        assert math.hypot(*p1) == pytest.approx(math.hypot(*p2), rel=1e-12)    # same point, other edge
        assert abs(_angle(p1) - _angle(p2)) == pytest.approx(sp.sector_angle, rel=1e-9)


def test_hover_finds_a_split_branch_from_either_piece():
    d = api.load(ROOT / "ref_i_oilpump.ipm.json")
    v = NetworkView()
    s = v.update(d)
    b = next(b for b in s.branches if len(b.segments()) == 2)
    for pa, pb in b.segments():
        mid = ((pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2)
        assert v.hover(*mid, tol_mm=0.05).startswith(b.name)


def test_draw_uses_every_piece():
    import matplotlib
    matplotlib.use("Agg")
    from matplotlib.collections import LineCollection
    from matplotlib.figure import Figure

    d = api.load(ROOT / "ref_i_oilpump.ipm.json")
    v = NetworkView()
    s = v.update(d)
    ax = v.draw(Figure())
    lc = [c for c in ax.collections if isinstance(c, LineCollection)][-1]
    assert len(lc.get_segments()) == sum(len(b.segments()) for b in s.branches)
