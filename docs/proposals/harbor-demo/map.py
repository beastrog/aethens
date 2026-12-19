"""Map the X3 synthetic Harbor-style sign task to aethens-task/v1.

This mapper is demo-only. It understands one original fixture
(``sign-harbor/``). It is not a Harbor importer, it does not run task code,
and it does not change the audit sandbox.

The mapped verifier is ``python -m unittest discover -s tests``. Harbor's
``tests/test.sh`` reward wrapper, ``/app``, ``/tests`` and ``/logs`` paths
are rewritten to the Aethens work directory. That rewrite is a fidelity
limit, stated in docs/proposals/harbor.md.
"""

from __future__ import annotations

import shutil
import sys
from pathlib import Path

TASK_YAML = """\
schema: aethens-task/v1
id: harbor-sign-demo
language: python
image: python:3.12-slim
statement: statement.md
starter: starter
tests: tests
verifier: ["python", "-m", "unittest", "discover", "-s", "tests"]
timeout_s: 30
gold: gold
"""


def _require(path: Path) -> Path:
    if not path.exists():
        raise FileNotFoundError(f"missing {path}")
    return path


def map_sign_harbor(source: Path, dest: Path) -> None:
    if dest.exists():
        raise FileExistsError(f"{dest} already exists")
    instruction = _require(source / "instruction.md")
    starter_src = _require(source / "environment" / "app" / "sgn.py")
    gold_src = _require(source / "solution" / "sgn.py")
    test_src = _require(source / "tests" / "test_sgn.py")
    cand_src = _require(source / "candidates" / "invalid" / "no-zero" / "sgn.py")
    label_src = _require(source / "candidates" / "invalid" / "no-zero.label.yaml")

    dest.mkdir(parents=True)
    (dest / "starter").mkdir()
    (dest / "gold").mkdir()
    (dest / "tests").mkdir()
    invalid = dest / "candidates" / "invalid"
    invalid.mkdir(parents=True)
    (invalid / "no-zero").mkdir()

    (dest / "task.yaml").write_text(TASK_YAML, encoding="utf-8")
    shutil.copyfile(instruction, dest / "statement.md")
    shutil.copyfile(starter_src, dest / "starter" / "sgn.py")
    shutil.copyfile(gold_src, dest / "gold" / "sgn.py")
    shutil.copyfile(test_src, dest / "tests" / "test_sgn.py")
    shutil.copyfile(cand_src, invalid / "no-zero" / "sgn.py")
    shutil.copyfile(label_src, invalid / "no-zero.label.yaml")


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(
            "usage: python docs/proposals/harbor-demo/map.py SIGN_HARBOR_DIR OUT_DIR",
            file=sys.stderr,
        )
        return 2
    try:
        map_sign_harbor(Path(argv[1]), Path(argv[2]))
    except (FileNotFoundError, FileExistsError, OSError) as exc:
        print(f"map.py: {exc}", file=sys.stderr)
        return 2
    print(f"wrote {argv[2]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
