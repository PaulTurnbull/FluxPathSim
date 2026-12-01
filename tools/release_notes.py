"""Release notes for a GitHub release, and the tag check (WP44, D137; used by .github/workflows/release.yml).

    python tools/release_notes.py --tag v1.1.1        print the CHANGELOG section of 1.1.1 with a "Verifying" note
    python tools/release_notes.py --check-tag v1.1.1  fail unless the tag matches the package version

Standard library only, so it runs before the package is installed.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ATTESTED = """
Each has a signed build-provenance attestation; with the GitHub CLI:

    gh attestation verify FluxPathSim-{version}-win64.zip -R {repo}

or compare"""
NOT_ATTESTED = """
Compare"""
VERIFY = """
### Verifying the download

These files were built by GitHub Actions from the tagged source of this repository, not on a personal computer.
{attest} the file's SHA-256 with `SHA256SUMS.txt` (PowerShell: `Get-FileHash FluxPathSim-{version}-win64.zip`).
The executable is not yet code-signed, so Windows SmartScreen may still warn on the first run (*More info > Run
anyway*); see the README, "Installing and verifying". `pip install "fluxpathsim[gui]=={version}"` installs the same
release from PyPI.
"""


def package_version(root: Path = ROOT) -> str:
    text = (root / "fluxpathsim" / "__init__.py").read_text(encoding="utf-8")
    return re.search(r'__version__\s*=\s*"([^"]+)"', text).group(1)


def tag_version(tag: str) -> str:
    return tag[1:] if tag.startswith("v") else tag


def changelog_section(version: str, root: Path = ROOT) -> str:
    """The body of the CHANGELOG section headed '## <version>' (up to the next '## ' heading)."""
    text = (root / "CHANGELOG.md").read_text(encoding="utf-8")
    m = re.search(rf"^## {re.escape(version)}\b.*?$\n(.*?)(?=^## |\Z)", text, re.M | re.S)
    if not m:
        raise SystemExit(f"CHANGELOG.md has no section '## {version}'")
    return m.group(1).strip() + "\n"


def notes(tag: str, repo: str = "OWNER/FluxPathSim", root: Path = ROOT, attested: bool = True) -> str:
    """Release notes; ``attested`` False while the repository is private (no attestations, D137)."""
    v = tag_version(tag)
    attest = (ATTESTED if attested else NOT_ATTESTED).format(version=v, repo=repo).strip("\n")
    return changelog_section(v, root) + VERIFY.format(version=v, repo=repo, attest=attest)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="release_notes")
    ap.add_argument("--tag")
    ap.add_argument("--check-tag")
    ap.add_argument("--repo", default=None, help="owner/name (default: $GITHUB_REPOSITORY)")
    ap.add_argument("--attested", choices=("yes", "no"), default="yes",
                    help="whether the files have attestations (no while the repository is private)")
    a = ap.parse_args(argv)
    if a.check_tag:
        v, pv = tag_version(a.check_tag), package_version()
        if v != pv:
            print(f"Tag {a.check_tag} does not match the package version {pv}.", file=sys.stderr)
            return 1
        changelog_section(v)
        print(f"Tag {a.check_tag} matches version {pv}; CHANGELOG has its section.")
        return 0
    if a.tag:
        import os
        repo = a.repo or os.environ.get("GITHUB_REPOSITORY", "OWNER/FluxPathSim")
        sys.stdout.write(notes(a.tag, repo, attested=a.attested == "yes"))
        return 0
    ap.print_help()
    return 2


if __name__ == "__main__":
    sys.exit(main())
