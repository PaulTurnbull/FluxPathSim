"""D132: the public release export leaves out Paul's private example designs and every mention of them."""

import shutil
import tomllib
from pathlib import Path

import pytest

from tools import export_release as X

ROOT = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(not X.WORDING.exists() or shutil.which("git") is None or not (ROOT / ".git").exists(),
                                reason="needs the development copy (git and the release wording file)")


@pytest.fixture(scope="module")
def snapshot(tmp_path_factory):
    out = tmp_path_factory.mktemp("public") / "fluxpathsim"
    info = X.export(out, log=lambda *_: None)
    return out, info


def test_private_files_left_out(snapshot):
    out, info = snapshot
    for p in ("STATUS.md", "benchmarks/private", "docs/private", "tests/test_private_designs.py",
              "packaging/release/decisions_public.toml", "packaging/github"):
        assert not (out / p).exists(), p
    assert (out / ".github" / "workflows" / "tests.yml").exists()
    assert (out / "packaging" / "release" / "exclude.txt").exists() and (out / "tools" / "export_release.py").exists()
    assert any(f.startswith("benchmarks/private/") for f in info["left_out"])


def test_public_decisions_and_impact_map(snapshot):
    out, _ = snapshot
    dec = (out / "DECISIONS.md").read_text(encoding="utf-8")
    assert "| D132 | 2026-11-21 | **Example designs kept private** (Paul)" in dec
    assert dec.count("\n| D") == (ROOT / "DECISIONS.md").read_text(encoding="utf-8").count("\n| D")
    imap = tomllib.loads((out / "tests" / "impact_map.toml").read_text(encoding="utf-8"))
    listed = {t for v in imap["map"].values() for t in v} | set(imap["always"]["tests"])
    assert all((out / t).exists() for t in listed)


def test_no_private_names_anywhere(snapshot):
    out, _ = snapshot
    pattern = __import__("re").compile(tomllib.loads(X.WORDING.read_text(encoding="utf-8"))["check"]["pattern"])
    assert X.find_names(out, pattern) == []


def test_public_wording_must_match_once():
    with pytest.raises(X.ExportError):
        X.public_decisions("abc", {"decisions": [{"old": "x", "new": "y"}]})
    assert X.public_decisions("a x b", {"decisions": [{"old": "x", "new": "y"}]}) == "a y b"
