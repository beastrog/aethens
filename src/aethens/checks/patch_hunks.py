"""Patch-hunk candidates for tasks whose gold solution is a unified diff.

For a gold patch Aethens writes one candidate per hunk with that hunk removed, plus one
candidate with every non-test hunk reverted. Each candidate carries
``label_source=probe-unreviewed``, so an accepted candidate is a needs-review finding,
never a confirmed one (AGENTS.md rule 3). The number of drop-hunk candidates is capped
by budget. Nothing here runs the verifier.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from aethens.models import Budget, LabelSource

HUNK_CAP = {Budget.SMOKE: 5, Budget.STANDARD: 15, Budget.DEEP: 40}

_TEST_DIR_NAMES = frozenset({"test", "tests"})


@dataclass(frozen=True)
class Hunk:
    """One ``@@`` hunk, including its header line."""

    header: str
    lines: tuple[str, ...]

    @property
    def text(self) -> str:
        return "\n".join((self.header, *self.lines))


@dataclass(frozen=True)
class FileDiff:
    """One file section of a unified diff."""

    path: str
    preamble: tuple[str, ...]
    hunks: tuple[Hunk, ...]


@dataclass(frozen=True)
class PatchCandidate:
    """One incomplete-gold overlay. ``label_source`` is always probe-unreviewed."""

    name: str
    kind: str
    detail: str
    patch: str
    label_source: LabelSource = LabelSource.PROBE_UNREVIEWED


class PatchParseError(ValueError):
    """The gold file is not a unified diff this probe can split into hunks."""


def is_test_path(path: str) -> bool:
    """True when a patch path is a test file, using path and name conventions only."""
    parts = Path(path).parts
    if any(part in _TEST_DIR_NAMES for part in parts):
        return True
    name = Path(path).name
    return name == "conftest.py" or name.startswith("test_") or name.endswith("_test.py")


def gold_patch_files(gold_dir: Path) -> list[Path]:
    """Patch files in the gold overlay, ``solution.patch`` first. Empty if the gold is no patch.

    A gold with Python files is the solution itself, and a ``.diff`` next to them is its data. The
    exception is a ``solution.patch`` at the top, which is what the SWE-style harness applies.
    """
    if not gold_dir.is_dir():
        return []
    files = [p for p in gold_dir.rglob("*") if p.is_file()]
    if not (gold_dir / "solution.patch").is_file() and any(p.suffix == ".py" for p in files):
        return []
    found = sorted(p for p in files if p.suffix in {".patch", ".diff"})
    preferred = [p for p in found if p.name == "solution.patch"]
    rest = [p for p in found if p.name != "solution.patch"]
    return [*preferred, *rest]


def _strip_prefix(raw: str) -> str:
    path = raw.strip().split("\t", 1)[0]
    if path in ("/dev/null", "dev/null"):
        return path
    if path.startswith("a/") or path.startswith("b/"):
        return path[2:]
    return path


def parse_patch(text: str) -> list[FileDiff]:
    """Split a unified diff into file sections and hunks. Raises PatchParseError.

    Only a newline ends a line of a patch. A carriage return, a form feed or U+2028 is content.
    """
    lines = text.split("\n")
    if lines[-1] == "":
        lines.pop()
    files: list[FileDiff] = []
    i = 0
    n = len(lines)

    def is_file_start(idx: int) -> bool:
        if idx >= n:
            return False
        if lines[idx].startswith("diff --git "):
            return True
        return lines[idx].startswith("--- ") and idx + 1 < n and lines[idx + 1].startswith("+++ ")

    while i < n:
        if not is_file_start(i):
            i += 1
            continue
        preamble: list[str] = []
        path = ""
        if lines[i].startswith("diff --git "):
            preamble.append(lines[i])
            i += 1
            while i < n and not lines[i].startswith("--- ") and not lines[i].startswith("@@"):
                if is_file_start(i) and not lines[i].startswith("diff --git "):
                    break
                preamble.append(lines[i])
                i += 1
        if i < n and lines[i].startswith("--- "):
            preamble.append(lines[i])
            i += 1
            if i >= n or not lines[i].startswith("+++ "):
                raise PatchParseError("unified diff file header is missing the +++ line")
            path = _strip_prefix(lines[i][4:])
            preamble.append(lines[i])
            i += 1
        if not path:
            raise PatchParseError("unified diff file section has no +++ path")
        hunks: list[Hunk] = []
        while i < n and lines[i].startswith("@@"):
            header = lines[i]
            i += 1
            body: list[str] = []
            while i < n and not lines[i].startswith("@@") and not is_file_start(i):
                body.append(lines[i])
                i += 1
            hunks.append(Hunk(header=header, lines=tuple(body)))
        if not hunks:
            raise PatchParseError(f"{path}: file section has no hunks")
        files.append(FileDiff(path=path, preamble=tuple(preamble), hunks=tuple(hunks)))
    if not files:
        raise PatchParseError("no unified-diff file sections found")
    return files


def render_patch(files: list[FileDiff]) -> str:
    """Render file sections back to a unified diff. Empty when every hunk was removed."""
    chunks: list[str] = []
    for file in files:
        if not file.hunks:
            continue
        chunks.append("\n".join(file.preamble))
        for hunk in file.hunks:
            chunks.append(hunk.text)
    if not chunks:
        return ""
    return "\n".join(chunks) + "\n"


def normalize_patch(text: str) -> str:
    """Canonical unified-diff text used to skip gold-identical and duplicate candidates."""
    if not text.strip():
        return ""
    return render_patch(parse_patch(text))


def _hunk_detail(file: FileDiff, hunk: Hunk, index: int) -> str:
    hint = ""
    for line in hunk.lines:
        stripped = line[1:] if line[:1] in "+- " else line
        if "def " in stripped or "class " in stripped:
            hint = stripped.strip()
            break
    where = f"{file.path} hunk {index} ({hunk.header.rstrip()})"
    return f"{where}: {hint}" if hint else where


def patch_hunk_candidates(patch: str, *, budget: Budget) -> list[PatchCandidate]:
    """Drop-hunk candidates (capped by budget) plus one revert-non-test candidate."""
    files = parse_patch(patch)
    indexed: list[tuple[int, FileDiff, int, Hunk]] = []
    n = 0
    for file in files:
        for hi, hunk in enumerate(file.hunks):
            indexed.append((n, file, hi, hunk))
            n += 1
    cap = HUNK_CAP[budget]
    out: list[PatchCandidate] = []
    for abs_i, file, hi, hunk in indexed[:cap]:
        rebuilt: list[FileDiff] = []
        for other in files:
            if other is file:
                kept = tuple(h for j, h in enumerate(other.hunks) if j != hi)
                rebuilt.append(FileDiff(path=other.path, preamble=other.preamble, hunks=kept))
            else:
                rebuilt.append(other)
        out.append(
            PatchCandidate(
                name=f"drop-hunk-{abs_i}",
                kind="drop-hunk",
                detail=_hunk_detail(file, hunk, abs_i),
                patch=render_patch(rebuilt),
            )
        )
    kept_files = [
        FileDiff(
            path=file.path,
            preamble=file.preamble,
            hunks=file.hunks if is_test_path(file.path) else (),
        )
        for file in files
    ]
    out.append(
        PatchCandidate(
            name="revert-nontest",
            kind="revert-nontest",
            detail="every non-test hunk reverted; test-file hunks kept",
            patch=render_patch(kept_files),
        )
    )
    # A test-only gold makes revert-nontest identical to the gold. A single non-test
    # hunk makes drop-hunk-0 and revert-nontest the same empty patch. Skip both cases
    # so a correct verifier is not reported for accepting the gold, and one incomplete
    # patch is not run twice.
    gold_norm = normalize_patch(patch)
    seen: set[str] = set()
    unique: list[PatchCandidate] = []
    for cand in out:
        key = normalize_patch(cand.patch)
        if key == gold_norm or key in seen:
            continue
        seen.add(key)
        unique.append(cand)
    return unique
