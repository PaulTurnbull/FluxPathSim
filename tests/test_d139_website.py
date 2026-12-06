"""D139 (website launch, stage 3): the fluxpathsim.com site in website/, built by Zensical on GitHub Pages.

Zensical is not installed here, so these tests check what a build depends on: the configuration and navigation,
every page and picture a page links to, the manuals' site copies against docs/ (tools/website_docs.py), the
screenshots against the list Paul works from, the publishing workflow and the Sponsor button."""

import re
import tomllib
from pathlib import Path

import pytest

from tools import website_docs

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "website"
DOCS = SITE / "docs"
GH = next((d for d in (ROOT / ".github", ROOT / "packaging" / "github") if (d / "workflows").is_dir()),
          ROOT / ".github")
LINK = re.compile(r"\]\(([^)\s]+)\)")
SHOT = re.compile(r"img/screens/([\w-]+\.png)")


def _config() -> dict:
    return tomllib.loads((SITE / "zensical.toml").read_text(encoding="utf-8"))["project"]


def _nav_pages(items) -> list[str]:
    out = []
    for it in items:
        if isinstance(it, str):
            out.append(it)
        else:
            for v in it.values():
                out.extend(_nav_pages(v) if isinstance(v, list) else [v])
    return out


def _pages() -> list[Path]:
    return sorted(DOCS.rglob("*.md"))


def test_config():
    cfg = _config()
    assert cfg["site_name"] == "FluxPathSim" and cfg["site_url"] == "https://fluxpathsim.com/"
    assert cfg["repo_url"] == "https://github.com/PaulTurnbull/FluxPathSim"
    assert "Paul F. Turnbull" in cfg["copyright"] and "Not affiliated" in cfg["copyright"]
    assert {"navigation.tabs", "navigation.footer"} <= set(cfg["theme"]["features"])
    assert (DOCS / cfg["theme"]["logo"]).is_file()


def test_nav_covers_every_page():
    nav = _nav_pages(_config()["nav"])
    for page in nav:
        assert (DOCS / page).is_file(), page
    on_disk = {p.relative_to(DOCS).as_posix() for p in _pages()}
    assert on_disk == set(nav), on_disk ^ set(nav)
    tabs = [next(iter(it)) for it in _config()["nav"]]
    assert tabs == ["Home", "Features", "Accuracy", "Download", "Docs", "Support"]


def test_footer_links_exist():
    for slug in re.findall(r'href="/([\w-]+)/"', _config()["copyright"]):
        assert (DOCS / f"{slug}.md").is_file(), slug


@pytest.mark.parametrize("page", [p.relative_to(DOCS).as_posix() for p in sorted(DOCS.rglob("*.md"))])
def test_relative_links_and_pictures_resolve(page):
    path = DOCS / page
    text = path.read_text(encoding="utf-8")
    pending = set(SHOT.findall(text))
    for link in LINK.findall(text):
        target = link.split("#")[0]
        if not target or re.match(r"[a-z]+:", target):
            continue
        if target.startswith("img/screens/"):              # screenshots: checked against the list below
            continue
        assert (path.parent / target).resolve().is_file(), f"{page}: {link}"
    assert pending <= set(_shot_list()), pending - set(_shot_list())


def _shot_list() -> list[str]:
    return re.findall(r"^\| \d+ \| `([\w-]+\.png)` \|", (SITE / "SCREENSHOTS.md").read_text(encoding="utf-8"), re.M)


def test_screenshot_list_matches_the_gallery():
    shots = _shot_list()
    assert len(shots) == len(set(shots)) and 8 <= len(shots) <= 10
    used = set()
    for p in _pages():
        used |= set(SHOT.findall(p.read_text(encoding="utf-8")))
    assert used == set(shots)


def test_internal_anchors_exist():
    """Links such as theory/index.md#94-known-limits point at a heading of the generated manual."""
    def slug(h):
        return re.sub(r"[\s]+", "-", re.sub(r"[^\w\s-]", "", h.strip().lower()))
    for p in _pages():
        for target, anchor in re.findall(r"\]\(([\w/.-]+\.md)#([\w-]+)\)", p.read_text(encoding="utf-8")):
            heads = re.findall(r"^#+ (.+)$", (p.parent / target).read_text(encoding="utf-8"), re.M)
            assert anchor in {slug(h) for h in heads}, f"{p.name}: {target}#{anchor}"


def test_manual_copies_are_current():
    assert website_docs.stale() == [], "run: python -m tools.website_docs"


def test_sketch_check_ignores_png_metadata(tmp_path):
    """A content-credentials (caBX) chunk added to one copy does not make it out of date; a pixel change does."""
    import struct
    import zlib
    src = (website_docs.DOCS / website_docs.IMAGES[0]).read_bytes()
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    tagged = src[:33] + chunk(b"caBX", b"c2pa manifest") + src[33:]
    copy = tmp_path / "S4.png"
    copy.write_bytes(tagged)
    assert tagged != src and website_docs._same(copy, src)
    i = src.index(b"IDAT") + 10
    copy.write_bytes(src[:i] + bytes([src[i] ^ 1]) + src[i + 1:])
    assert not website_docs._same(copy, src)


def test_manual_copy_links():
    guide = (DOCS / "guide" / "index.md").read_text(encoding="utf-8")
    assert "](../theory/index.md)" in guide and "](THEORY_MANUAL.md)" not in guide
    assert "](https://github.com/PaulTurnbull/FluxPathSim/blob/main/docs/BUILD.md)" in guide
    theory = (DOCS / "theory" / "index.md").read_text(encoding="utf-8")
    assert "](https://github.com/PaulTurnbull/FluxPathSim/blob/main/DECISIONS.md)" in theory


def test_site_facts_follow_the_code():
    from fluxpathsim import __version__
    home = (DOCS / "index.md").read_text(encoding="utf-8")
    assert f"Latest version: {__version__}" in home
    assert f"**Version {__version__}**" in (DOCS / "download.md").read_text(encoding="utf-8")
    assert f"| {__version__} |" in (DOCS / "news.md").read_text(encoding="utf-8")
    support = (DOCS / "support.md").read_text(encoding="utf-8")
    assert "not tax-deductible" in support.lower() and "FluxPathSim LLC" in support
    # private benchmark names are kept off the site by the export's name check (tools/export_release.py)


def test_workflow():
    yaml = pytest.importorskip("yaml")
    wf = yaml.safe_load((GH / "workflows" / "website.yml").read_text(encoding="utf-8"))
    build = wf["jobs"]["build"]
    assert "private" in build["if"]
    steps = " ".join(str(s) for s in build["steps"])
    assert "tools.website_docs --check" in steps and "zensical build" in steps and "website/site" in steps
    assert re.search(r"pip install zensical==\d+\.\d+\.\d+", steps), "Zensical must be pinned to the previewed version"
    assert wf["jobs"]["deploy"]["environment"]["name"] == "github-pages"
    assert wf["permissions"]["pages"] == "write" and wf["permissions"]["id-token"] == "write"


def test_funding_points_at_the_support_page_only():
    yaml = pytest.importorskip("yaml")
    fund = yaml.safe_load((GH / "FUNDING.yml").read_text(encoding="utf-8"))
    assert fund == {"custom": ["https://fluxpathsim.com/support/"]}   # github: added after Sponsors approval


def test_build_output_is_ignored():
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8").split()
    assert "website/site/" in ignored and ".venv-site/" in ignored
