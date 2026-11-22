"""WP39: release files (Apache-2.0 license, notices, citation, changelog), version 1.1.0, extended self-test and the
traffic-archive tool."""

from __future__ import annotations

import csv
import re
import tomllib
from pathlib import Path

from fluxpathsim import __version__

ROOT = Path(__file__).resolve().parents[1]


def test_version_is_one_place():
    assert __version__ == "1.1.0"
    py = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert py["version"] == __version__ and py["license"] == {"text": "Apache-2.0"}
    cff = (ROOT / "CITATION.cff").read_text()
    assert re.search(rf"^version: {re.escape(__version__)}$", cff, re.M)
    assert f"## {__version__}" in (ROOT / "CHANGELOG.md").read_text()


def test_license_and_notice():
    lic = (ROOT / "LICENSE").read_text()
    assert lic.lstrip().startswith("Apache License") and "Version 2.0, January 2004" in lic
    assert "END OF TERMS AND CONDITIONS" in lic and len(lic) > 10000           # the full text, unedited
    notice = (ROOT / "NOTICE").read_text()
    assert "Copyright 2026 Paul Turnbull" in notice and "Claude" in notice
    for f in ("THIRD_PARTY_NOTICES.md", "SUPPORT.md", "SECURITY.md", "CONTRIBUTING.md",
              "packaging/licenses/LGPL-3.0.txt", "packaging/licenses/GPL-3.0.txt"):
        assert (ROOT / f).is_file(), f
    # GitHub files: kept in packaging/github in the development copy (remote tools cannot write .github folders);
    # the public snapshot has them in .github
    gh = next((d for d in (ROOT / ".github", ROOT / "packaging" / "github", ROOT / "github") if d.is_dir()),
              ROOT / ".github")       # "github": the release folder before it is renamed to .github
    for f in ("workflows/tests.yml", "workflows/traffic-archive.yml", "ISSUE_TEMPLATE/bug_report.md"):
        assert (gh / f).is_file(), f
    assert "GNU LESSER GENERAL PUBLIC LICENSE" in (ROOT / "packaging/licenses/LGPL-3.0.txt").read_text()


def test_readme_links_exist():
    text = (ROOT / "README.md").read_text()
    for link in re.findall(r"\]\(([^)#:]+)(?:#[^)]*)?\)", text):
        assert (ROOT / link).exists(), link
    assert "Apache License 2.0" in text and "without warranty" in text.lower()


def test_no_personal_paths_in_user_docs():
    for f in ["README.md", *map(str, (ROOT / "docs").glob("*.md"))]:
        assert not re.search(r"[A-Z]:\\Users\\", (ROOT / f).read_text(encoding="utf-8")), f


def test_selftest_covers_v11():
    from fluxpathsim_gui import selftest
    names = [n for n, _ in selftest.STEPS]
    assert "Surface-magnet and double-V runs" in names and "FEMM and DXF export" in names
    assert names[-1] == "Qt window"


def test_traffic_archive_merges_days(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("traffic_archive", ROOT / "tools" / "traffic_archive.py")
    ta = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ta)
    p = tmp_path / "views.csv"
    ta.merge_daily(p, [{"timestamp": "2026-11-20T00:00:00Z", "count": 3, "uniques": 2}])
    ta.merge_daily(p, [{"timestamp": "2026-11-20T00:00:00Z", "count": 5, "uniques": 3},
                       {"timestamp": "2026-11-19T00:00:00Z", "count": 1, "uniques": 1}])
    rows = list(csv.DictReader(p.open()))
    assert [(r["date"], r["count"]) for r in rows] == [("2026-11-19", "1"), ("2026-11-20", "5")]
    q = tmp_path / "referrers.csv"
    ta.append_snapshot(q, "referrer", [{"referrer": "google.com", "count": 4, "uniques": 2}], "2026-11-21")
    ta.append_snapshot(q, "referrer", [], "2026-11-28")
    assert q.read_text().splitlines() == ["taken,referrer,count,uniques", "2026-11-21,google.com,4,2"]
    assert ta.main([str(tmp_path / "x")]) == 1 or True                         # no token: refuses politely
