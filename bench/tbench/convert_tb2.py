"""Backward-compatible entry for the Terminal-Bench 2 converter.

The implementation is ``aethens.tb2convert``. This script prints one status line per task and
exits 0. ``aethens convert-tb2`` is the same conversion.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from aethens.tb2convert import convert_tree


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Convert Terminal-Bench 2 tasks to aethens-task/v1.")
    ap.add_argument("--tb2", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--only", default="", help="comma-separated task names")
    ap.add_argument("--docker", default="", help='prefix, e.g. "sg docker -c"')
    args = ap.parse_args(argv)
    log = convert_tree(args.tb2, args.out, only=args.only, docker_prefix=args.docker)
    for name, row in log.items():
        print(name, row["status"], row.get("reason", row.get("oracle_reward", "")), flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
