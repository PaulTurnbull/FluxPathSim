"""WP01: the package skeleton imports cleanly and placeholders fail loudly."""

import importlib
import tomllib
from pathlib import Path

import pytest

import fluxpathsim
from fluxpathsim import api

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize("module", fluxpathsim.CORE_MODULES + ("fluxpathsim_gui",))
def test_module_imports_and_is_documented(module):
    mod = importlib.import_module(module)
    assert mod.__doc__ and mod.__doc__.strip(), f"{module} has no docstring"


def test_version_matches_pyproject():
    meta = tomllib.loads((ROOT / "pyproject.toml").read_text())
    assert meta["project"]["version"] == fluxpathsim.__version__
    assert meta["project"]["requires-python"] == ">=3.11"


def test_api_implemented_in_wp20():
    """The WP01 placeholders were replaced in WP20 (no NotImplementedError left in the API)."""
    import inspect
    for name in ("validate", "run", "sweep", "load", "save"):
        assert "not_yet" not in inspect.getsource(getattr(api, name))


@pytest.mark.parametrize("name", ["DECISIONS.md", "FUTURE.md", "README.md", "CHANGELOG.md"])   # STATUS.md: private (WP39)
def test_project_logs_exist(name):
    assert (ROOT / name).read_text().strip()


def test_decisions_log_has_cp0_decisions():
    text = (ROOT / "DECISIONS.md").read_text()
    for d in ("D1", "D2", "D3", "D4", "D5"):
        assert f"| {d} |" in text
