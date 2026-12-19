"""Print the Harbor compatibility scan for one task directory.

This is a demo helper for docs/proposals/harbor.md. It calls
``aethens.importers.harbor.scan_harbor_task`` and prints a stable summary.
It does not run task code.
"""

from __future__ import annotations

import sys
from pathlib import Path

from aethens.errors import ImporterError
from aethens.importers.harbor import scan_harbor_task


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python docs/proposals/harbor-demo/scan.py TASK_DIR", file=sys.stderr)
        return 2
    try:
        info = scan_harbor_task(Path(argv[1]))
    except ImporterError as exc:
        print(f"scan.py: {exc}", file=sys.stderr)
        return 2
    print(f"name: {info.name}")
    print(f"docker_image: {info.docker_image}")
    print(f"allow_internet: {str(info.allow_internet).lower()}")
    print(f"tests_need_network: {str(info.tests_need_network).lower()}")
    print(f"solution_needs_network: {str(info.solution_needs_network).lower()}")
    print(f"writes_outside_workdir: {str(info.writes_outside_workdir).lower()}")
    print(f"gpus: {info.gpus}")
    print(f"runs_in_aethens_sandbox: {str(info.runs_in_aethens_sandbox).lower()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
