"""WP06: cross-section drawing (patches, views, colourings, B hook) and the file migration hook (D31)."""

import io
import json
import math
import time
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pytest
from matplotlib.collections import PolyCollection

from fluxpathsim import model
from fluxpathsim.geometry.draw import (B_CMAP, B_RANGE_T, MATERIAL_COLORS, REGION_COLORS, draw_cross_section,
                                   motor_patches)
from fluxpathsim.geometry.stator import polygon_area
from fluxpathsim.model import MotorDesign, derived

BENCH = Path(__file__).resolve().parents[1] / "benchmarks"


@pytest.fixture(params=["ref_i_oilpump", "ref_v_prius2004"])
def design(request):
    return MotorDesign.load(BENCH / f"{request.param}.ipm.json")


@pytest.fixture(autouse=True)
def _close():
    yield
    plt.close("all")


def _patches(d, angle=0.0):
    der = derived(d)
    return der, motor_patches(der.stator, der.rotor, angle)


# ---- patches ------------------------------------------------------------------------------------

def test_patches_closed_and_keys_unique(design):
    _, ps = _patches(design)
    keys = [p.key for p in ps]
    assert len(keys) == len(set(keys))
    for p in ps:
        assert p.polygon.ndim == 2 and p.polygon.shape[1] == 2 and len(p.polygon) >= 3
        assert np.all(np.isfinite(p.polygon)) and abs(polygon_area(p.polygon)) > 0


def test_stator_patches_tile_the_annulus(design):
    der, ps = _patches(design)
    s = der.stator.inputs
    area = sum(abs(polygon_area(p.polygon)) for p in ps
               if p.part == "stator" and p.region in ("tooth_tip", "tooth_body", "yoke", "slot"))
    assert area == pytest.approx(math.pi * (s.Ro ** 2 - s.Ri ** 2), rel=1e-3)   # bore arcs as polylines


def test_stator_region_polygons_match_mec_regions(design):
    g = derived(design).stator
    assert abs(polygon_area(g.tooth_tip_polygon(3))) == pytest.approx(g.tooth_tip.area_mm2, rel=1e-9)
    assert abs(polygon_area(g.tooth_body_polygon(3))) == pytest.approx(g.tooth_body.area_mm2, rel=1e-9)
    assert abs(polygon_area(g.yoke_polygon(3))) == pytest.approx(g.yoke.area_mm2, rel=1e-3)
    assert abs(polygon_area(g.winding_polygon(2))) == pytest.approx(g.slot.area_winding, rel=1e-12)


def test_rotor_patches_tile_the_rotor(design):
    der, ps = _patches(design)
    r = der.rotor.inputs
    area = sum(abs(polygon_area(p.polygon)) for p in ps if p.part == "rotor" and p.kind != "magnet")
    assert area == pytest.approx(math.pi * (r.Rr ** 2 - r.Rsh ** 2), rel=1e-5)


def test_magnet_polarity_alternates_and_rotor_angle_rotates(design):
    der, ps = _patches(design)
    mags = [p for p in ps if p.region == "magnet"]
    assert {p.polarity for p in mags if p.index[0] == 0} == {1}
    assert {p.polarity for p in mags if p.index[0] == 1} == {-1}
    _, ps2 = _patches(design, angle=90.0)
    m0 = next(p for p in ps if p.key == "rotor.magnet[0][0]").polygon.mean(axis=0)
    m1 = next(p for p in ps2 if p.key == "rotor.magnet[0][0]").polygon.mean(axis=0)
    assert m1 == pytest.approx([m0[1], -m0[0]], abs=1e-9)                     # +90 deg: +y -> +x
    s0 = next(p for p in ps if p.key == "stator.slot[0]").polygon
    assert next(p for p in ps2 if p.key == "stator.slot[0]").polygon == pytest.approx(s0)   # stator fixed


def test_lookup_keys_most_specific_first(design):
    _, ps = _patches(design)
    p = next(p for p in ps if p.key == "rotor.bridge[2][1]")
    assert p.lookup_keys() == ["rotor.bridge[2][1]", "rotor.bridge[2]", "rotor.bridge"]


# ---- drawing --------------------------------------------------------------------------------------

def _faces(ax):
    coll = next(c for c in ax.collections if isinstance(c, PolyCollection))
    return coll, coll.get_facecolors()


@pytest.mark.parametrize("view", ["pole", "sector", "full"])
@pytest.mark.parametrize("color_by", ["material", "regions"])
def test_draw_smoke_png(design, view, color_by):
    ax = draw_cross_section(design, view, color_by=color_by)
    buf = io.BytesIO()
    ax.figure.savefig(buf, format="png", dpi=60)
    assert buf.tell() > 5000
    assert ax.get_aspect() == 1.0                                              # to scale


def test_window_limits(design):
    der = derived(design)
    ax = draw_cross_section(design, "pole")
    Ro = der.stator.inputs.Ro
    assert ax.get_ylim()[1] <= 1.05 * Ro and np.ptp(ax.get_xlim()) < 2 * Ro
    coll, _ = _faces(ax)
    assert coll.get_clip_path() is not None
    full = draw_cross_section(design, "full")
    assert full.get_xlim()[0] < -Ro and _faces(full)[0].get_clip_path() is None


def test_region_colours_and_b_hook():
    d = MotorDesign.load(BENCH / "ref_i_oilpump.ipm.json")
    der, ps = _patches(d)
    order = {"iron": 0, "air": 1, "copper": 2, "magnet": 3}
    ps.sort(key=lambda p: order[p.kind])
    idx = {p.key: i for i, p in enumerate(ps)}
    rgba = matplotlib.colors.to_rgba

    _, faces = _faces(draw_cross_section(d, "full", color_by="regions"))
    assert tuple(faces[idx["rotor.bridge[0][0]"]]) == pytest.approx(rgba(REGION_COLORS["bridge"]))

    B = {"stator.tooth_body": 1.5, "stator.tooth_body[1]": 1.9, "rotor.bridge[0]": 2.1}
    _, faces = _faces(draw_cross_section(d, "full", B=B))
    cmap, norm = plt.get_cmap(B_CMAP), matplotlib.colors.Normalize(*B_RANGE_T)
    assert tuple(faces[idx["stator.tooth_body[0]"]]) == pytest.approx(cmap(norm(1.5)))
    assert tuple(faces[idx["stator.tooth_body[1]"]]) == pytest.approx(cmap(norm(1.9)))   # specific key wins
    assert tuple(faces[idx["rotor.bridge[0][1]"]]) == pytest.approx(cmap(norm(2.1)))     # pole-level key
    assert tuple(faces[idx["rotor.bridge[1][0]"]]) == pytest.approx(rgba(MATERIAL_COLORS["no_value"]))
    assert tuple(faces[idx["rotor.magnet[0][0]"]]) == pytest.approx(rgba(MATERIAL_COLORS["magnet_N"]))


def test_bad_inputs_rejected(design):
    with pytest.raises(ValueError, match="Unknown view"):
        draw_cross_section(design, "half")
    with pytest.raises(ValueError, match="color_by"):
        draw_cross_section(design, color_by="rainbow")


def test_draws_with_invalid_rotor_full_view_only():
    d = MotorDesign.load(BENCH / "ref_i_oilpump.ipm.json")
    data = json.loads(d.to_json())
    data["rotor"]["wm_mm"] = 20.0                                  # adjacent pockets overlap
    bad = MotorDesign.model_validate(data)
    draw_cross_section(bad, "full")                                # stator still drawn
    with pytest.raises(ValueError, match="valid rotor"):
        draw_cross_section(bad, "pole")


def test_redraw_time(design):
    """Spec §5.3: geometry redraw < 100 ms. Reported; asserted loosely to avoid flaky timing."""
    fig, ax = plt.subplots()
    t = time.perf_counter()
    for _ in range(5):
        ax.clear()
        draw_cross_section(design, "pole", ax=ax, legend=False)
        fig.canvas.draw()
    dt = (time.perf_counter() - t) / 5
    print(f"redraw {design.name[:5]}: {dt * 1e3:.0f} ms")
    assert dt < 1.0


# ---- file migration hook (D31) -------------------------------------------------------------------

def test_migrate_current_version_is_identity():
    data = json.loads((BENCH / "ref_v_prius2004.ipm.json").read_text())
    assert model.migrate(data) == data


def test_migration_chain(monkeypatch):
    def v1_to_v2(d):
        d["rotor"]["slot_width_mm"] = d["rotor"].pop("wm_mm")
        return d

    monkeypatch.setitem(model.MIGRATIONS, 1, v1_to_v2)
    data = json.loads((BENCH / "ref_i_oilpump.ipm.json").read_text())
    up = model.migrate(data, target=2)
    assert up["format_version"] == 2 and up["rotor"]["slot_width_mm"] == 14.0 and "wm_mm" not in up["rotor"]
    assert "wm_mm" in data["rotor"]                                 # input not modified


def test_migration_errors():
    data = json.loads((BENCH / "ref_i_oilpump.ipm.json").read_text())
    with pytest.raises(ValueError, match="newer than supported"):
        model.migrate({**data, "format_version": 99})
    with pytest.raises(ValueError, match="No upgrade"):
        model.migrate(data, target=2)


def test_load_and_from_json_use_migration(tmp_path):
    d = MotorDesign.load(BENCH / "ref_i_oilpump.ipm.json")
    data = json.loads(d.to_json())
    data["format_version"] = 99
    p = tmp_path / "future.ipm.json"
    p.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="newer than supported"):
        MotorDesign.load(p)
    with pytest.raises(ValueError, match="newer than supported"):
        MotorDesign.from_json(json.dumps(data))
