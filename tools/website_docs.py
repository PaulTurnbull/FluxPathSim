"""Copy the user guide and the theory manual into the website (D139, website launch stage 3).

    python -m tools.website_docs            # write website/docs/guide/ and website/docs/theory/
    python -m tools.website_docs --check    # exit 1 if the site copies are out of date (used by the tests)

The site's Docs pages are copies of ``docs/USER_GUIDE.md`` and ``docs/THEORY_MANUAL.md``; edit those, then run this.
Links between the two manuals become links between the site pages; links to other repository files become absolute
GitHub links (the site has no copy of them); the parameter sketches the guide shows are copied next to it.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
SITE = ROOT / "website" / "docs"
REPO = "https://github.com/PaulTurnbull/FluxPathSim/blob/main/"

# source -> (site page, the other manual's page as seen from it)
PAGES = {
    "USER_GUIDE.md": "guide/index.md",
    "THEORY_MANUAL.md": "theory/index.md",
}
TITLES = {"USER_GUIDE.md": "user guide", "THEORY_MANUAL.md": "theory manual"}
IMAGES = ["S4_rotor_parameters.png", "S5_bar_slot_parameters.png", "S6_double_v_parameters.png"]
NOTE = ("!!! note \"Same text as the repository\"\n"
        "    This page is generated from [`docs/{src}`]({repo}docs/{src}) in the source repository, which is the\n"
        "    master copy (version {version}).\n\n")
LINK = re.compile(r"\]\(([^)\s#:]+)(#[^)]*)?\)")


def _version() -> str:
    text = (ROOT / "fluxpathsim" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)


def convert(src: str, text: str, version: str) -> str:
    """The site page for one manual: link rewriting and the generated-from note after the title."""
    def fix(m: re.Match) -> str:
        target, anchor = m.group(1), m.group(2) or ""
        name = Path(target).name
        if name in PAGES:                                      # the other manual: its site page
            return f"](../{PAGES[name]}{anchor})"
        if name in IMAGES:                                     # sketches: copied next to the page
            return f"]({name}{anchor})"
        resolved = (Path("docs") / target).as_posix()          # anything else: the repository file on GitHub
        parts = []
        for p in resolved.split("/"):
            if p == "..":
                parts.pop()
            elif p != ".":
                parts.append(p)
        return f"]({REPO}{'/'.join(parts)}{anchor})"

    body = LINK.sub(fix, text)
    for name, label in TITLES.items():                         # "[THEORY_MANUAL.md](...)" reads as a file name
        body = body.replace(f"[{name}](../{PAGES[name]}", f"[{label}](../{PAGES[name]}")
    title, _, rest = body.partition("\n")
    return f"{title}\n\n{NOTE.format(src=src, repo=REPO, version=version)}{rest.lstrip(chr(10))}"


def expected() -> dict[Path, bytes]:
    version = _version()
    out: dict[Path, bytes] = {}
    for src, page in PAGES.items():
        out[SITE / page] = convert(src, (DOCS / src).read_text(encoding="utf-8"), version).encode("utf-8")
    for img in IMAGES:
        out[SITE / "guide" / img] = (DOCS / img).read_bytes()
    return out


def stale() -> list[Path]:
    return [p for p, data in expected().items() if not p.is_file() or p.read_bytes() != data]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="report out-of-date copies, write nothing")
    args = ap.parse_args(argv)
    if args.check:
        bad = stale()
        for p in bad:
            print(f"out of date: {p.relative_to(ROOT).as_posix()}")
        return 1 if bad else 0
    for path, data in expected().items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        print(f"wrote {path.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
