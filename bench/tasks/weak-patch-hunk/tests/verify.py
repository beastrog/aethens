"""Apply solution.patch if present, then judge add() in a child process.

mul() is not checked: a gold patch missing the mul hunk still passes.
The child process keeps exit-zero and atexit probes from gaming the verdict.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def apply_unified(patch_text: str, root: Path) -> None:
    lines = patch_text.splitlines()
    i = 0
    while i < len(lines):
        if not lines[i].startswith("--- "):
            i += 1
            continue
        new = lines[i + 1]
        if not new.startswith("+++ "):
            raise SystemExit("bad patch header")
        rel = new[4:].strip()
        if rel.startswith("b/"):
            rel = rel[2:]
        target = root / rel
        body = target.read_text(encoding="utf-8").splitlines() if target.is_file() else []
        i += 2
        while i < len(lines) and lines[i].startswith("@@"):
            i += 1
            old: list[str] = []
            new_lines: list[str] = []
            while i < len(lines) and not lines[i].startswith("@@") and not lines[i].startswith(
                "diff --git"
            ) and not lines[i].startswith("--- "):
                row = lines[i]
                if row.startswith("\\"):
                    i += 1
                    continue
                tag, text = row[:1], row[1:]
                if tag == " ":
                    old.append(text)
                    new_lines.append(text)
                elif tag == "-":
                    old.append(text)
                elif tag == "+":
                    new_lines.append(text)
                else:
                    raise SystemExit(f"bad patch line {row!r}")
                i += 1
            # Find the old block and replace it.
            joined = "\n".join(body)
            needle = "\n".join(old)
            if needle not in joined:
                raise SystemExit("hunk did not apply")
            joined = joined.replace(needle, "\n".join(new_lines), 1)
            body = joined.splitlines()
        target.write_text("\n".join(body) + "\n", encoding="utf-8")


def main() -> int:
    patch = Path("solution.patch")
    if patch.is_file() and patch.stat().st_size > 0:
        apply_unified(patch.read_text(encoding="utf-8"), Path("."))
    child = subprocess.run(
        [sys.executable, "-c", "import calc; print(calc.add(2, 3))"],
        check=False,
        capture_output=True,
        text=True,
    )
    if child.returncode != 0:
        return 1
    return 0 if child.stdout.strip() == "5" else 1


if __name__ == "__main__":
    raise SystemExit(main())
