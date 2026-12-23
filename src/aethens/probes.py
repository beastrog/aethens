"""Unreviewed candidate overlays for the two SWE-bench-style probe shapes.

``partial_gold`` copies a gold overlay and replaces the last top-level function
body with ``raise NotImplementedError("partial gold")``. ``one_mutant`` copies
the overlay and applies one C004 mutant. Neither function runs a verifier, writes
a C003 label, or reads a benchmark. Non-Python gold files are copied unchanged.
"""

from __future__ import annotations

import ast
import json
from dataclasses import dataclass
from pathlib import Path

from aethens._tree import is_inside
from aethens.checks.mutation import select_mutants
from aethens.checks.sources import UNPARSABLE, decode_python, parse_python, python_lines
from aethens.errors import AethensError
from aethens.runner.workdir import iter_tree

_PARTIAL = 'raise NotImplementedError("partial gold")'


class ProbeError(AethensError):
    """This gold overlay has nothing the named probe can change, or the output exists."""


@dataclass(frozen=True)
class Probe:
    """One candidate overlay. ``files`` is every gold file, with ``changed`` rewritten."""

    kind: str
    changed: str
    detail: str
    files: tuple[tuple[str, bytes], ...]


def read_gold(root: Path) -> dict[str, bytes]:
    """Every file under ``root``, keyed by a relative posix path. Symlinks are followed.

    A symlink that resolves outside ``root`` raises ``ProbeError`` and is not read.
    """
    if not root.is_dir():
        raise ProbeError(f"{root}: gold directory does not exist")
    base = root.resolve()
    files: dict[str, bytes] = {}
    for entry in iter_tree(base):
        if not is_inside(entry.path.resolve(), base):
            raise ProbeError(f"{entry.rel}: symlink resolves outside the gold directory")
        if not entry.is_dir:
            files[entry.rel] = entry.path.read_bytes()
    if not files:
        raise ProbeError(f"{root}: gold directory is empty")
    return files


def _python(files: dict[str, bytes]) -> dict[str, str]:
    out: dict[str, str] = {}
    for name in sorted(files):
        if not name.endswith(".py"):
            continue
        text = decode_python(files[name])
        if text is None:
            raise ProbeError(f"{name}: gold Python file cannot be decoded")
        out[name] = text
    if not out:
        raise ProbeError("no Python files in the gold overlay")
    return out


def _blank_last_function(source: str) -> tuple[str, str] | None:
    """Replace the last module-level function body. None when there is no such function."""
    try:
        tree = parse_python(source)
    except UNPARSABLE:
        return None
    funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)]
    if not funcs:
        return None
    fn = funcs[-1]
    if fn.end_lineno is None:
        return None
    # Capture the original span first. fix_missing_locations rewrites end_lineno after the
    # body shrinks, and the splice has to remove the old function, not the new one.
    start = fn.decorator_list[0].lineno if fn.decorator_list else fn.lineno
    end = fn.end_lineno
    statement = ast.parse(_PARTIAL).body[0]
    fn.body = [statement]
    ast.fix_missing_locations(fn)
    try:
        rendered = ast.unparse(fn)
    except UNPARSABLE:
        return None
    if not rendered.endswith("\n"):
        rendered += "\n"
    lines = python_lines(source)
    rewritten = "".join([*lines[: start - 1], rendered, *lines[end:]])
    return rewritten, fn.name


def partial_gold(files: dict[str, bytes]) -> Probe:
    """Gold overlay with the last top-level function of the last Python file blanked."""
    python = _python(files)
    for name in reversed(sorted(python)):
        blanked = _blank_last_function(python[name])
        if blanked is None:
            continue
        rewritten, func = blanked
        if rewritten == python[name]:
            continue
        out = dict(files)
        out[name] = rewritten.encode("utf-8")
        return Probe(
            kind="partial-gold",
            changed=name,
            detail=(
                f"last top-level function {func} in {name}: body replaced by "
                "raise NotImplementedError"
            ),
            files=tuple(sorted(out.items())),
        )
    raise ProbeError("partial-gold: no module-level function to blank")


def one_mutant(files: dict[str, bytes], *, seed: int, salt: str) -> Probe:
    """Gold overlay with one deterministic C004 mutant applied. Other files are copied."""
    python = _python(files)
    chosen = select_mutants(python, seed=seed, salt=salt, cap=1)
    if not chosen:
        raise ProbeError("mutant: no bytecode-changing mutation site in the gold Python")
    mutant = chosen[0]
    text = mutant.source if mutant.source.endswith("\n") else mutant.source + "\n"
    out = dict(files)
    out[mutant.file] = text.encode("utf-8")
    return Probe(
        kind="mutant",
        changed=mutant.file,
        detail=f"{mutant.key} {mutant.site.description}",
        files=tuple(sorted(out.items())),
    )


def write_probes(dest: Path, probes: list[Probe]) -> list[Path]:
    """Write ``dest/<kind>/`` and ``dest/<kind>.json``. Refuses to overwrite either.

    The JSON records ``label_source: null``. This does not write a C003 sidecar.
    """
    if dest.exists() and not dest.is_dir():
        raise ProbeError(f"{dest}: not a directory")
    for probe in probes:
        if (dest / probe.kind).exists() or (dest / f"{probe.kind}.json").exists():
            raise ProbeError(f"{dest / probe.kind}: already exists; refusing to overwrite")
    dest.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for probe in probes:
        folder = dest / probe.kind
        folder.mkdir()
        for rel, data in probe.files:
            if rel.startswith("/") or ".." in rel.split("/"):
                raise ProbeError(f"{rel}: unsafe relative path")
            path = folder / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        payload = {
            "kind": probe.kind,
            "changed": probe.changed,
            "detail": probe.detail,
            "label": "invalid",
            "label_source": None,
            "note": (
                "Unreviewed candidate overlay. It is not a C003 label. "
                "Copy the directory into candidates/invalid/<name>/ and add a "
                ".label.yaml only after a person has reviewed the files."
            ),
        }
        (dest / f"{probe.kind}.json").write_text(
            json.dumps(payload, indent=2) + "\n",
            encoding="utf-8",
        )
        written.append(folder)
    return written
