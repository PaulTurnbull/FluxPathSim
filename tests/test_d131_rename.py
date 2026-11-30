"""D131 (Paul, 2026-11-21): the program is renamed FluxPathSim (was IPM-MEC; packages ipm_mec / ipm_mec_gui ->
fluxpathsim / fluxpathsim_gui), website https://fluxpathsim.com. Design files keep the .ipm.json extension."""

from __future__ import annotations

import json
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
#: where the old name may still appear on purpose
ALLOWED = {"DECISIONS.md",                     # historical record, with a note at the top
           "STATUS.md",                        # private log: history bundle names
           "CHANGELOG.md", "NOTICE", "README.md",  # "formerly IPM-MEC"
           "fluxpathsim_gui/prefs.py",         # the old settings folder, read once
           "SETUP.bat",                        # uninstalls the old package
           "tests/test_d131_rename.py"}
OLD = re.compile(r"ipm_mec(?!\.bundle|_since_wp21)|IPM-MEC|ipm-mec|IPM_MEC")


def _tracked() -> list[str]:
    try:
        out = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("not a git checkout")
    return [f for f in out if (ROOT / f).is_file()]


def test_no_old_name_left():
    bad = []
    for f in _tracked():
        if f in ALLOWED or Path(f).suffix in {".png", ".ico", ".pdf", ".fem", ".dxf"}:
            continue
        text = (ROOT / f).read_text(encoding="utf-8", errors="ignore")
        if OLD.search(text) or OLD.search(f):
            bad.append(f)
    assert not bad, bad


def test_names_and_website():
    import fluxpathsim
    from fluxpathsim_gui import about
    assert about.APP_TITLE == "FluxPathSim" and about.WEBSITE == "https://fluxpathsim.com"
    assert "fluxpathsim.com" in about.version_text() and fluxpathsim.__version__ == "1.1.1"
    py = tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]
    assert py["name"] == "fluxpathsim" and py["urls"]["Homepage"] == "https://fluxpathsim.com"
    assert py["gui-scripts"]["fluxpathsim"] == "fluxpathsim_gui.launcher:main"
    assert 'url: "https://fluxpathsim.com"' in (ROOT / "CITATION.cff").read_text()
    for f in ("packaging/FluxPathSim.spec", "packaging/fluxpathsim.ico", "packaging/fluxpathsim_main.py",
              "FluxPathSim.bat", "fluxpathsim_gui/resources/fluxpathsim.png"):
        assert (ROOT / f).is_file(), f
    assert 'APP = "FluxPathSim"' in (ROOT / "packaging/FluxPathSim.spec").read_text()


def test_design_files_keep_their_extension():
    tpl = sorted((ROOT / "fluxpathsim_gui" / "templates").glob("*.ipm.json"))
    assert len(tpl) == 5


def test_settings_carried_over_once(tmp_path):
    from fluxpathsim_gui import prefs
    old, new = tmp_path / "IPM-MEC", tmp_path / "FluxPathSim"
    old.mkdir()
    (old / "settings.json").write_text(json.dumps({"length_unit": "in", "recent_files": ["a.ipm.json"]}))
    assert prefs.migrate_legacy_settings(new, old)
    p = prefs.load(new / "settings.json")
    assert p.length_unit == "in" and p.recent_files == ["a.ipm.json"]
    (old / "settings.json").write_text(json.dumps({"length_unit": "mm"}))
    assert not prefs.migrate_legacy_settings(new, old)            # never overwrites
    assert prefs.load(new / "settings.json").length_unit == "in"
    assert not prefs.migrate_legacy_settings(tmp_path / "x", tmp_path / "none")
    assert prefs.legacy_config_dir().name.lower() in ("ipm-mec",)
