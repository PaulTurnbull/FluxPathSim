"""Impact-set test runner (WP28, test tier T1).

Lists the test files to run for the files changed in the working tree, using ``tests/impact_map.toml``, and
optionally runs them with ``-m "not slow"``:

    python tools/impact_tests.py                 # changed vs HEAD (staged, unstaged, untracked): list
    python tools/impact_tests.py --run           # ... and run them (T1)
    python tools/impact_tests.py --base wp27-done --run    # everything changed since a tag or commit
    python tools/impact_tests.py --files fluxpathsim/fluxmap.py --run

The always-run tests (golden guard, schema / API freezes) are included every time. Changed test files run
themselves. Paths no pattern covers are reported: add them to the map (a test enforces full coverage of tracked
files). If a shared-core file changed, the script reminds you that the WP ends with T2 (the full suite).
Exit code: pytest's when ``--run``, otherwise 0 (2 if a changed path is unmapped).
"""
from __future__ import annotations

import argparse
import fnmatch
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    import tomli as tomllib  # type: ignore

ROOT = Path(__file__).resolve().parents[1]
MAP_FILE = ROOT / "tests" / "impact_map.toml"


@dataclass
class Impact:
    tests: list[str]                                   # test files to run, in a stable order
    unmapped: list[str] = field(default_factory=list)  # changed paths no pattern covers
    shared_core: list[str] = field(default_factory=list)  # changed shared-core files (T2 at WP end)
    changed: list[str] = field(default_factory=list)


def load_map(path: Path | None = None) -> dict:
    with open(path or MAP_FILE, "rb") as f:
        return tomllib.load(f)


def _norm(p: str) -> str:
    p = p.replace("\\", "/").strip()
    return p[2:] if p.startswith("./") else p


def match(path: str, pattern: str) -> bool:
    return fnmatch.fnmatchcase(_norm(path), pattern)


def impact(changed, imap: dict | None = None) -> Impact:
    """The T1 test files for a list of changed repository paths."""
    imap = imap or load_map()
    changed = sorted({_norm(p) for p in changed if p and p.strip()})
    tests: list[str] = list(imap.get("always", {}).get("tests", []))
    unmapped, core = [], []
    core_paths = imap.get("shared_core", {}).get("paths", [])
    for p in changed:
        if any(match(p, c) for c in core_paths):
            core.append(p)
        if p.startswith("tests/") and Path(p).name.startswith("test_") and p.endswith(".py"):
            tests.append(p)
            continue
        hits = [pat for pat in imap.get("map", {}) if match(p, pat)]
        if not hits:
            if not p.startswith("tests/"):
                unmapped.append(p)
            continue
        for pat in hits:
            tests.extend(imap["map"][pat])
    seen, out = set(), []
    for t in tests:
        if t not in seen and (ROOT / t).exists():
            seen.add(t)
            out.append(t)
    return Impact(out, unmapped, core, changed)


def _git(*args, root: Path | None = None) -> list[str]:
    r = subprocess.run(["git", *args], cwd=root or ROOT, capture_output=True, text=True, check=True)
    return [line for line in r.stdout.splitlines() if line.strip()]


def changed_paths(base: str | None = None, root: Path | None = None) -> list[str]:
    """Changed repository paths: since ``base`` (commit / tag) if given, else vs HEAD; staged, unstaged and
    untracked files included."""
    paths = set(_git("diff", "--name-only", base or "HEAD", root=root))
    paths |= set(_git("diff", "--name-only", "--cached", base or "HEAD", root=root))
    paths |= set(_git("ls-files", "--others", "--exclude-standard", root=root))
    return sorted(paths)


def pytest_command(tests: list[str], extra: list[str] | None = None) -> list[str]:
    return [sys.executable, "-m", "pytest", "-q", "-m", "not slow", *tests, *(extra or [])]


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="List / run the T1 impact set of tests for changed files.")
    ap.add_argument("--base", help="commit or tag to diff against (default HEAD: uncommitted changes)")
    ap.add_argument("--files", nargs="+", help="changed paths given by hand instead of git")
    ap.add_argument("--run", action="store_true", help="run the tests (pytest -m 'not slow')")
    ap.add_argument("pytest_args", nargs="*", help="extra pytest arguments after --")
    a = ap.parse_args(argv)
    changed = a.files if a.files else changed_paths(a.base)
    imp = impact(changed)
    print(f"Changed: {len(imp.changed)} file(s)")
    for p in imp.changed:
        print(f"  {p}")
    print(f"T1 test files ({len(imp.tests)}):")
    for t in imp.tests:
        print(f"  {t}")
    if imp.unmapped:
        print("Not in tests/impact_map.toml (add them):")
        for p in imp.unmapped:
            print(f"  {p}")
    if imp.shared_core:
        print("Shared core changed (" + ", ".join(imp.shared_core) + "): run T2 (full suite) at the end of the WP.")
    if not a.run:
        return 2 if imp.unmapped else 0
    import importlib.util
    if importlib.util.find_spec("pytest") is None:
        print(f"pytest is not installed for this Python ({sys.executable}).\n"
              "Use the program's own Python: .venv\\Scripts\\python.exe tools\\impact_tests.py --run "
              "(or double-click TESTS.bat).")
        return 1
    cmd = pytest_command(imp.tests, a.pytest_args)
    print("$ " + " ".join(cmd), flush=True)
    return subprocess.call(cmd, cwd=ROOT)


if __name__ == "__main__":
    sys.exit(main())
