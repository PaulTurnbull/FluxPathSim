"""Archive GitHub traffic statistics (views, clones, referrers, popular paths) beyond GitHub's 14-day window.

Run by ``.github/workflows/traffic-archive.yml`` once a week; usable by hand too:

    TRAFFIC_TOKEN=<token> REPO=owner/name python tools/traffic_archive.py traffic

The token needs "Administration: read" on the repository. Daily views and clones are merged into
``<folder>/views.csv`` and ``<folder>/clones.csv`` (date, count, uniques; a day already stored is updated);
the 14-day top referrers and paths are appended with the date they were taken to ``referrers.csv`` and
``paths.csv``. GitHub reports counts only, never who visited or cloned.
"""

from __future__ import annotations

import csv
import datetime as dt
import json
import os
import sys
import urllib.request
from pathlib import Path

API = "https://api.github.com/repos/{repo}/traffic/{what}"


def fetch(repo: str, what: str, token: str):
    req = urllib.request.Request(API.format(repo=repo, what=what), headers={
        "Accept": "application/vnd.github+json", "Authorization": f"Bearer {token}",
        "X-GitHub-Api-Version": "2022-11-28"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def merge_daily(path: Path, rows: list[dict]) -> None:
    """rows: [{"timestamp": "2026-11-20T00:00:00Z", "count": n, "uniques": u}, ...]"""
    data: dict[str, tuple[int, int]] = {}
    if path.is_file():
        with path.open(newline="") as f:
            for r in csv.DictReader(f):
                data[r["date"]] = (int(r["count"]), int(r["uniques"]))
    for r in rows:
        data[r["timestamp"][:10]] = (int(r["count"]), int(r["uniques"]))
    with path.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "count", "uniques"])
        for d in sorted(data):
            w.writerow([d, *data[d]])


def append_snapshot(path: Path, key: str, rows: list[dict], today: str) -> None:
    new = not path.is_file()
    with path.open("a", newline="") as f:
        w = csv.writer(f)
        if new:
            w.writerow(["taken", key, "count", "uniques"])
        for r in rows:
            w.writerow([today, r.get(key, ""), r.get("count", 0), r.get("uniques", 0)])


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    out = Path(argv[0] if argv else "traffic")
    token, repo = os.environ.get("TRAFFIC_TOKEN"), os.environ.get("REPO")
    if not token or not repo:
        print("Set TRAFFIC_TOKEN and REPO (owner/name).")
        return 1
    out.mkdir(parents=True, exist_ok=True)
    today = dt.date.today().isoformat()
    merge_daily(out / "views.csv", fetch(repo, "views", token).get("views", []))
    merge_daily(out / "clones.csv", fetch(repo, "clones", token).get("clones", []))
    append_snapshot(out / "referrers.csv", "referrer", fetch(repo, "popular/referrers", token), today)
    append_snapshot(out / "paths.csv", "path", fetch(repo, "popular/paths", token), today)
    print(f"Traffic stored in {out}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
