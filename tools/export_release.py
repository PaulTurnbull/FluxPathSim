"""Write the public release snapshot of this repository (D130, D132).

    python -m tools.export_release OUT_DIR [--force]

Takes the files git tracks, leaves out those listed in ``packaging/release/exclude.txt``, and:

* copies ``packaging/github/`` to ``.github/`` (the development copy keeps it under ``packaging/`` because the remote
  tools cannot write ``.github`` folders on Paul's PC);
* drops the lines of ``tests/impact_map.toml`` that name an excluded file, so the impact-map tests hold;
* writes DECISIONS.md with the public wording in ``packaging/release/decisions_public.toml`` (each "old" passage must
  occur exactly once);
* refuses to finish if a name from that file's ``[check] pattern`` remains in any exported file or file name.

The development copy is never changed. Without the wording file (as in the public snapshot itself) the tool has nothing
to check against and stops.
"""

from __future__ import annotations

import argparse
import fnmatch
import re
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXCLUDE = ROOT / "packaging" / "release" / "exclude.txt"
WORDING = ROOT / "packaging" / "release" / "decisions_public.toml"
BINARY = {".png", ".ico", ".pdf", ".fem", ".dxf", ".ans"}


class ExportError(RuntimeError):
    pass


def tracked(root: Path = ROOT) -> list[str]:
    out = subprocess.run(["git", "ls-files"], cwd=root, capture_output=True, text=True, check=True).stdout
    return [f for f in out.splitlines() if (root / f).is_file()]


def excluded_patterns(path: Path = EXCLUDE) -> list[str]:
    return [ln.strip() for ln in path.read_text(encoding="utf-8").splitlines()
            if ln.strip() and not ln.lstrip().startswith("#")]


def is_excluded(path: str, patterns: list[str]) -> bool:
    return any(fnmatch.fnmatchcase(path, p) for p in patterns)


def target(path: str) -> str:
    return ".github/" + path[len("packaging/github/"):] if path.startswith("packaging/github/") else path


def public_decisions(text: str, wording: dict) -> str:
    for i, r in enumerate(wording.get("decisions", [])):
        n = text.count(r["old"])
        if n != 1:
            raise ExportError(f"decisions_public.toml entry {i + 1}: its 'old' passage occurs {n} times in "
                              f"DECISIONS.md (must be once): {r['old'][:80]}...")
        text = text.replace(r["old"], r["new"])
    return text


def public_impact_map(text: str, dropped: list[str]) -> str:
    keep = [ln for ln in text.splitlines(keepends=True) if not any(d in ln for d in dropped)]
    out = "".join(keep)
    tomllib.loads(out)                                    # still valid
    return out


def plan(root: Path = ROOT, files: list[str] | None = None) -> tuple[list[str], list[str]]:
    """(files to export, files left out), both as repository paths."""
    files = tracked(root) if files is None else files
    pats = excluded_patterns(root / "packaging" / "release" / "exclude.txt")
    keep = [f for f in files if not is_excluded(f, pats)]
    return keep, [f for f in files if is_excluded(f, pats)]


def find_names(out: Path, pattern: re.Pattern) -> list[str]:
    hits = []
    for p in sorted(out.rglob("*")):
        if not p.is_file():
            continue
        rel = p.relative_to(out).as_posix()
        if pattern.search(rel):
            hits.append(f"{rel}: file name")
        if p.suffix.lower() in BINARY:
            continue
        for k, line in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
            m = pattern.search(line)
            if m:
                hits.append(f"{rel}:{k}: {m.group(0)}")
    return hits


def export(out: Path, root: Path = ROOT, force: bool = False, log=print) -> dict:
    wording_file = root / "packaging" / "release" / "decisions_public.toml"
    if not wording_file.exists():
        raise ExportError("packaging/release/decisions_public.toml is missing: export from the development copy")
    wording = tomllib.loads(wording_file.read_text(encoding="utf-8"))
    pattern = re.compile(wording["check"]["pattern"])
    out = Path(out)
    if out.exists() and any(out.iterdir()):
        if not force:
            raise ExportError(f"{out} is not empty (use --force to replace it)")
        shutil.rmtree(out)
    keep, dropped = plan(root)
    for f in keep:
        dst = out / target(f)
        dst.parent.mkdir(parents=True, exist_ok=True)
        src = root / f
        if f == "DECISIONS.md":
            dst.write_bytes(public_decisions(src.read_text(encoding="utf-8"), wording).encode("utf-8"))
        elif f == "tests/impact_map.toml":
            dst.write_bytes(public_impact_map(src.read_text(encoding="utf-8"), dropped).encode("utf-8"))
        else:
            shutil.copy2(src, dst)
    hits = find_names(out, pattern)
    if hits:
        shutil.rmtree(out)
        raise ExportError("names that must stay private remain (snapshot removed):\n  " + "\n  ".join(hits[:40]))
    log(f"Exported {len(keep)} files to {out} ({len(dropped)} left out); no private names found.")
    return {"files": len(keep), "left_out": dropped}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="export_release", description="Write the public release snapshot (D132)")
    ap.add_argument("out")
    ap.add_argument("--force", action="store_true", help="replace OUT if it is not empty")
    a = ap.parse_args(argv)
    try:
        export(Path(a.out), force=a.force)
    except ExportError as e:
        print(f"Export refused: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
