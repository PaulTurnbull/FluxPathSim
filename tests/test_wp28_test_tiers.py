"""WP28 test tiers: markers, the impact map and its runner (tools/impact_tests.py)."""
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from tools import impact_tests as it

ROOT = Path(__file__).resolve().parents[1]
HAVE_GIT = shutil.which("git") is not None and (ROOT / ".git").exists()
ALWAYS = ["tests/test_golden_v1.py", "tests/test_cp1_schema_freeze.py", "tests/test_cp8_api_freeze.py"]


@pytest.fixture(scope="module")
def imap():
    return it.load_map()


def test_map_lists_only_existing_test_files(imap):
    listed = set(imap["always"]["tests"]) | {t for v in imap["map"].values() for t in v}
    missing = sorted(t for t in listed if not (ROOT / t).exists())
    assert not missing, missing
    assert all(t.startswith("tests/test_") and t.endswith(".py") for t in listed)
    assert imap["always"]["tests"] == ALWAYS
    assert all((ROOT / p).exists() for p in imap["shared_core"]["paths"])


@pytest.mark.skipif(not HAVE_GIT, reason="needs the git working copy")
def test_every_tracked_file_is_mapped(imap):
    files = it._git("ls-files")
    unmapped = it.impact(files, imap).unmapped
    assert not unmapped, "add these to tests/impact_map.toml: " + ", ".join(unmapped)


def test_sample_diff_engine_module(imap):
    """Sample diff 1: a change to the operating-point code (shared core)."""
    imp = it.impact(["fluxpathsim/performance.py"], imap)
    assert imp.tests == ALWAYS + ["tests/test_wp18_operating.py", "tests/test_wp19_envelope.py",
                                  "tests/test_wp32_hairpin.py", "tests/test_wp35_double_v_network.py",
                                  "tests/test_wp36_spm.py", "tests/test_wp36b_spm_speed.py",
                                  "tests/test_wp40_efficiency_map.py"]
    assert imp.shared_core == ["fluxpathsim/performance.py"] and not imp.unmapped


def test_sample_diff_femm_tooling_with_tests_and_a_new_module(imap):
    """Sample diff 2: FEMM model generator + an edited test file + a module not yet in the map (Windows path)."""
    imp = it.impact(["benchmarks\\femm\\model.py", "tests/test_wp09_network.py", "fluxpathsim/new_module.py",
                     "docs/USER_GUIDE.md", "tests/test_does_not_exist.py"], imap)
    assert imp.tests == ALWAYS + ["tests/test_wp07_femm.py", "tests/test_wp25_benchmarks.py",
                                  "tests/test_wp33_hairpin.py", "tests/test_wp27_packaging.py",
                                  "tests/test_d139_website.py", "tests/test_wp09_network.py"]
    assert imp.unmapped == ["fluxpathsim/new_module.py"] and imp.shared_core == []


def test_no_change_runs_the_always_set(imap):
    assert it.impact([], imap).tests == ALWAYS
    assert it.impact(["examples/foo.py", "STATUS.md"], imap).tests == ALWAYS


@pytest.mark.skipif(shutil.which("git") is None, reason="needs git")
def test_changed_paths_from_git(tmp_path):
    env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
           "GIT_COMMITTER_EMAIL": "t@t"}
    run = lambda *a: subprocess.run(["git", *a], cwd=tmp_path, check=True, capture_output=True, env=env)
    run("init", "-q")
    (tmp_path / "a.py").write_text("1\n")
    (tmp_path / "b.py").write_text("1\n")
    run("add", ".")
    run("commit", "-q", "-m", "base")
    run("tag", "base")
    (tmp_path / "c.py").write_text("1\n")
    run("add", "c.py")
    run("commit", "-q", "-m", "c")
    (tmp_path / "a.py").write_text("2\n")                    # unstaged
    (tmp_path / "d.py").write_text("1\n")                    # untracked
    (tmp_path / "b.py").write_text("2\n")
    run("add", "b.py")                                       # staged
    assert it.changed_paths(root=tmp_path) == ["a.py", "b.py", "d.py"]
    assert it.changed_paths("base", root=tmp_path) == ["a.py", "b.py", "c.py", "d.py"]


def test_runner_lists_without_running(capsys):
    assert it.main(["--files", "fluxpathsim/losses.py"]) == 0
    out = capsys.readouterr().out
    assert "tests/test_wp17_losses.py" in out and "tests/test_golden_v1.py" in out and "T2" not in out
    assert it.main(["--files", "fluxpathsim/fluxmap.py", "fluxpathsim/brand_new.py"]) == 2
    out = capsys.readouterr().out
    assert "fluxpathsim/brand_new.py" in out and "run T2" in out
    assert it.pytest_command(["tests/x.py"])[3:6] == ["-q", "-m", "not slow"]


def test_markers_select_the_slow_studies():
    r = subprocess.run([sys.executable, "-m", "pytest", "--collect-only", "-q", "-m", "slow", "-p", "no:cacheprovider"],
                       cwd=ROOT, capture_output=True, text=True)
    ids = [line for line in r.stdout.splitlines() if "::" in line]
    assert 25 <= len(ids) <= 60, len(ids)
    for name in ("test_grid_refinement_recommended_grid", "test_plots_draw_on_real_results",
                 "test_harness_on_the_stand_in_is_exact", "test_only_and_keep_ans"):
        assert any(name in i for i in ids), name
    assert not any("test_golden_v1" in i or "freeze" in i for i in ids)


def test_tests_bat_uses_the_venv_python():
    bat = (ROOT / "TESTS.bat").read_text(encoding="utf-8")
    assert r".venv\Scripts\python.exe" in bat and r"tools\impact_tests.py --run" in bat
    for word in ("golden", "full", "fast"):
        assert f'"{word}"' in bat
    dev = (ROOT / "docs" / "DEVELOPING.md").read_text(encoding="utf-8")
    assert "TESTS.bat" in dev and "No module named pytest" in dev
