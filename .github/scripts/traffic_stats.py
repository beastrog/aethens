"""Accumulate GitHub traffic views into shields.io endpoint files.

The traffic API only returns about 14 days. This script keeps one row per
calendar day (a later run replaces that day, it does not add it twice) and
sums those rows for the all-time counters. The 14-day unique count is the
``uniques`` field on the latest API payload, not the sum of the daily rows.

No network and no token handling except in ``fetch_views``, which tests do
not call.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any


def day_key(timestamp: str) -> str:
    """``2026-11-15T00:00:00Z`` -> ``2026-11-15``."""
    if len(timestamp) < 10 or timestamp[4] != "-" or timestamp[7] != "-":
        raise ValueError(f"not a traffic timestamp: {timestamp!r}")
    return timestamp[:10]


def merge_payload(history: dict[str, Any] | None, payload: dict[str, Any]) -> dict[str, Any]:
    """Fold one API payload into the stored day map.

    ``history`` is the previous file, or None. Days already stored are
    replaced when the payload has the same date.
    """
    days: dict[str, dict[str, int]] = {}
    if history:
        for day, row in history.get("days", {}).items():
            days[str(day)] = {"count": int(row["count"]), "uniques": int(row["uniques"])}
    for row in payload.get("views", []):
        day = day_key(str(row["timestamp"]))
        days[day] = {"count": int(row["count"]), "uniques": int(row["uniques"])}
    ordered = dict(sorted(days.items()))
    return {
        "days": ordered,
        "all_time": {
            "count": sum(row["count"] for row in ordered.values()),
            "uniques": sum(row["uniques"] for row in ordered.values()),
        },
        "window_14d": {
            "count": int(payload.get("count", 0)),
            "uniques": int(payload.get("uniques", 0)),
        },
    }


def endpoint(label: str, message: int) -> dict[str, Any]:
    return {"schemaVersion": 1, "label": label, "message": str(message), "color": "555555"}


def write_outputs(stats: dict[str, Any], dest: Path) -> None:
    dest.mkdir(parents=True, exist_ok=True)
    (dest / "traffic-history.json").write_text(json.dumps(stats, indent=2) + "\n", encoding="utf-8")
    (dest / "unique-visitors.json").write_text(
        json.dumps(endpoint("unique visitors", stats["all_time"]["uniques"])) + "\n",
        encoding="utf-8",
    )
    (dest / "uniques-14d.json").write_text(
        json.dumps(endpoint("14d uniques", stats["window_14d"]["uniques"])) + "\n",
        encoding="utf-8",
    )


def fetch_views(repo: str, token: str) -> dict[str, Any]:
    """GET /repos/{repo}/traffic/views. Prints the status, never the token."""
    request = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/traffic/views",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": "aethens-traffic",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 - fixed API host
            body = response.read()
            status = response.status
    except urllib.error.HTTPError as exc:
        print(f"traffic: GitHub API status {exc.code}", file=sys.stderr)
        raise SystemExit(1) from exc
    print(f"traffic: GitHub API status {status}")
    data = json.loads(body)
    if not isinstance(data, dict):
        raise SystemExit("traffic: response was not an object")
    return data


def load_history(path: Path | None) -> dict[str, Any] | None:
    if path is None or not path.is_file():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise SystemExit("traffic: history was not an object")
    return data


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--repo", required=True, help="owner/name")
    parser.add_argument("--history", type=Path, help="existing traffic-history.json, if any")
    parser.add_argument("--dest", type=Path, required=True)
    parser.add_argument("--payload", type=Path, help="use this JSON instead of the API (tests)")
    args = parser.parse_args(argv)
    if args.payload:
        payload = json.loads(args.payload.read_text(encoding="utf-8"))
    else:
        token = os.environ.get("TRAFFIC_TOKEN", "")
        if not token:
            print("traffic: TRAFFIC_TOKEN is not set", file=sys.stderr)
            return 2
        payload = fetch_views(args.repo, token)
    write_outputs(merge_payload(load_history(args.history), payload), args.dest)
    return 0


if __name__ == "__main__":
    sys.exit(main())
