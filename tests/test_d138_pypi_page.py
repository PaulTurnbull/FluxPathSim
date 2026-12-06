"""D138 (website launch, stage 2, 2026-12-06): the PyPI project page and the project links.

PyPI shows the package description as uploaded and a version's page cannot be edited afterwards (1.1.1 Known issue),
so the description is a short file of its own, `packaging/PYPI_README.md`, with no pictures and no relative links,
and `[project.urls]` gives the website, the documentation, the source, issues, changelog and the support page."""

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PYPI = ROOT / "packaging" / "PYPI_README.md"


def _project():
    return tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]


def test_pyproject_uses_the_pypi_description():
    readme = _project()["readme"]
    assert readme["file"] == "packaging/PYPI_README.md" and readme["content-type"] == "text/markdown"
    assert (ROOT / readme["file"]).is_file()


def test_pypi_description_has_no_pictures_or_relative_links():
    text = PYPI.read_text(encoding="utf-8")
    assert "![" not in text and "<img" not in text.lower()
    for link in re.findall(r"\]\(([^)]*)\)", text):
        assert link.startswith("https://"), link


def test_pypi_description_content():
    text = PYPI.read_text(encoding="utf-8")
    for needle in ['pip install "fluxpathsim[gui]"', "within 8 %", "fluxpathsim.com", "without warranty",
                   "Apache License 2.0", "--self-test"]:
        assert needle in text, needle


def test_project_urls():
    urls = _project()["urls"]
    assert urls["Homepage"] == "https://fluxpathsim.com"
    assert urls["Documentation"] == "https://fluxpathsim.com/guide/"
    assert urls["Funding"] == "https://fluxpathsim.com/support/"
    for key in ("Source", "Issues", "Changelog"):
        assert urls[key].startswith("https://github.com/PaulTurnbull/FluxPathSim"), key
    assert all(u.startswith("https://") for u in urls.values())
