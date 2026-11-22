"""WP28 v1 golden guard: the Prius and Ref-I on a coarse map must reproduce the recorded v1 values to 1e-9.

A change that is meant to leave v1 behaviour alone proves it with this test instead of re-running the WP11-WP19
suites. If it fails, either the change moved v1 (find out why) or the move is intended: then regenerate the values
as a logged decision with ``python -m tools.golden_v1 --write --decision Dnn --reason "..."`` (see
docs/DEVELOPING.md). Never regenerate to make the test pass without a decision.
"""
import pytest

from tools import golden_v1 as g

pytestmark = pytest.mark.golden


@pytest.fixture(scope="module")
def recorded():
    return g.load_recorded()


def test_recorded_file_is_a_logged_decision(recorded):
    assert recorded["log"], "golden values must carry a decision log"
    for entry in recorded["log"]:
        assert entry["decision"].startswith("D") and entry["decision"][1:].isdigit()
    s = recorded["settings"]
    assert s["map"] == g.MAP and s["rtol"] == g.RTOL and tuple(s["mtpa_fractions_of_Imax"]) == g.FRACTIONS
    assert s["rtol_located"] == g.RTOL_LOCATED and tuple(s["located"]) == g.LOCATED


def test_v1_behaviour_unchanged(recorded):
    msgs = g.compare(recorded["values"], g.compute())
    assert not msgs, "v1 behaviour moved:\n" + "\n".join(msgs[:40])


def test_compare_catches_a_small_change(recorded):
    v = recorded["values"]
    import copy
    w = copy.deepcopy(v)
    w["ref_v"]["psi_m_Wb"] *= 1 + 5e-9
    w["ref_i"]["envelope"][2]["region"] = "XX"
    msgs = g.compare(v, w)
    assert len(msgs) == 2 and "ref_v.psi_m_Wb" in msgs[0] and "region" in msgs[1]
    assert g.compare(v, copy.deepcopy(v)) == []
    # platform-level movement of the MTPA location (as seen on Paul's PC, D95) passes; a model-level change does not
    w = copy.deepcopy(v)
    w["ref_v"]["mtpa_25"]["gamma_deg"] *= 1 + 1.5e-8
    w["ref_i"]["base_speed_rpm"] *= 1 + 5e-9
    assert g.compare(v, w) == []
    w["ref_v"]["fixed_1"]["Ld_H"] *= 1 + 5e-9
    w["ref_v"]["mtpa_25"]["Lq_H"] *= 1 + 5e-6
    assert len(g.compare(v, w)) == 2


def test_tolerance_classes():
    assert g.rtol_for("ref_v.mtpa_50.gamma_deg") == g.RTOL_LOCATED
    assert g.rtol_for("ref_i.envelope[3].V_V") == g.RTOL_LOCATED
    for k in ("ref_v.mtpa_50.T_Nm", "ref_v.psi_m_Wb", "ref_i.fixed_2.Ld_H", "ref_i.envelope[3].T_em_Nm"):
        assert g.rtol_for(k) == g.RTOL


def test_write_needs_a_decision(tmp_path, monkeypatch):
    monkeypatch.setattr(g, "GOLDEN_FILE", tmp_path / "golden.json")
    monkeypatch.setattr(g, "compute", lambda: {"x": {"a": 1.0}})
    with pytest.raises(SystemExit):
        g.main(["--write"])
    assert not (tmp_path / "golden.json").exists()
    assert g.main(["--write", "--decision", "D1", "--reason", "test"]) == 0
    assert g.main([]) == 0
    monkeypatch.setattr(g, "compute", lambda: {"x": {"a": 2.0}})
    assert g.main([]) == 1
    assert g.main(["--write", "--decision", "D2"]) == 0
    log = g.load_recorded(tmp_path / "golden.json")["log"]
    assert [e["decision"] for e in log] == ["D1", "D2"] and log[1]["changed"] == 1
