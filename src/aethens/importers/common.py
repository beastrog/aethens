"""Shared helpers for importers: a task draft and a writer that validates what it wrote."""

from __future__ import annotations

import json
import os
import re
import tempfile
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
from typing import Any

from aethens._yaml import show
from aethens.adapters import load_task
from aethens.errors import AethensError, ImporterError
from aethens.runner.base import valid_image

_ID_SAFE = re.compile(r"[^A-Za-z0-9._-]+")
EMPTY_MARKER = ".aethens-empty"


def safe_id(raw: str, prefix: str = "") -> str:
    """Turn an upstream id (``Mbpp/2``, ``django__django-11099``) into a valid task id."""
    cleaned = _ID_SAFE.sub("-", raw).strip("-.")
    out = f"{prefix}{cleaned}"[:100]
    if not cleaned or not out[0].isalnum():
        raise ImporterError(f"cannot make a task id from {raw!r}")
    return out


@dataclass(frozen=True)
class TaskDraft:
    """Everything needed to write one aethens-task/v1 directory. Paths are relative POSIX paths."""

    id: str
    statement: str
    starter: Mapping[str, str]
    gold: Mapping[str, str]
    tests: Mapping[str, str]
    verifier: tuple[str, ...]
    image: str
    timeout_s: int
    provenance: Mapping[str, object] = field(default_factory=dict)


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    """Read a JSONL export (one JSON object per line). Raises ImporterError on bad input."""
    if not path.is_file():
        raise ImporterError(f"{path}: no such file")
    rows: list[dict[str, Any]] = []
    with path.open("rb") as fh:
        for n, line in enumerate(fh, 1):
            if not line.strip():
                continue
            try:
                obj = json.loads(line.decode("utf-8"))
            except (ValueError, RecursionError) as exc:
                raise ImporterError(f"{path}:{n}: not JSON: {exc}") from exc
            if not isinstance(obj, dict):
                raise ImporterError(f"{path}:{n}: expected a JSON object")
            rows.append(obj)
    return rows


def text_fields(row: Mapping[str, Any], names: Sequence[str], what: str) -> list[str]:
    """The required string fields ``names`` of one upstream record; ``what`` names the record."""
    for name in names:
        if name not in row:
            raise ImporterError(f"{what} record missing field {name!r}")
        if not isinstance(row[name], str):
            raise ImporterError(f"{what}: field {name} must be a string, got {show(row[name])}")
    return [row[name] for name in names]


def upstream_id(row: Mapping[str, Any], name: str, what: str) -> str:
    """The id of one upstream record. Some exports use integers."""
    if type(row.get(name)) is int:
        return str(row[name])
    return text_fields(row, (name,), what)[0]


def _check_rel(rel: str) -> None:
    p = PurePosixPath(rel)
    if p.is_absolute() or ".." in p.parts or not p.parts or rel != p.as_posix():
        raise ImporterError(f"unsafe relative path in draft: {rel!r}")


def _write_tree(root: Path, files: Mapping[str, str]) -> None:
    root.mkdir(parents=True, exist_ok=True)
    if not files:
        (root / EMPTY_MARKER).write_text("", encoding="utf-8")
        return
    for rel, text in files.items():
        _check_rel(rel)
        dest = root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")


def _yaml_list(items: tuple[str, ...]) -> str:
    return "[" + ", ".join(json.dumps(a) for a in items) + "]"


def write_task(draft: TaskDraft, out_root: Path, *, overwrite: bool = False) -> Path:
    """Write ``draft`` to ``out_root/<id>`` and validate it with the task loader.

    Refuses to replace an existing directory unless ``overwrite`` is set. Raises ImporterError if
    the result does not load. The task only appears, or replaces an older one, once it has loaded.
    """
    if not draft.verifier:
        raise ImporterError(f"{draft.id}: empty verifier")
    if not valid_image(draft.image):
        raise ImporterError(f"{draft.id}: not a valid image reference: {show(draft.image)}")
    dest = out_root / draft.id
    replace = os.path.lexists(dest)
    if replace and not overwrite:
        raise ImporterError(f"{dest} already exists (use overwrite)")
    out_root.mkdir(parents=True, exist_ok=True)
    # Hidden, so an audit of out_root never picks up what a killed import left behind.
    with tempfile.TemporaryDirectory(prefix=".aethens-import-", dir=out_root) as scratch:
        staged = Path(scratch) / draft.id
        staged.mkdir()
        try:
            _write_draft(draft, staged)
        except UnicodeEncodeError as exc:
            raise ImporterError(f"{draft.id}: the record is not valid Unicode: {exc}") from exc
        try:
            load_task(staged)
        except AethensError as exc:
            raise ImporterError(f"{draft.id}: imported task does not load: {exc}") from exc
        if replace:
            dest.rename(Path(scratch) / "replaced")
        staged.rename(dest)
    return dest


def write_tasks(
    drafts: Iterable[TaskDraft], out_root: Path, *, overwrite: bool = False
) -> list[Path]:
    """``write_task`` for each draft. Raises ImporterError if two of them have the same id."""
    written: dict[str, Path] = {}
    for draft in drafts:
        if draft.id in written:
            raise ImporterError(f"{draft.id}: more than one record becomes this task id")
        written[draft.id] = write_task(draft, out_root, overwrite=overwrite)
    return list(written.values())


def _write_draft(draft: TaskDraft, dest: Path) -> None:
    (dest / "statement.md").write_text(draft.statement, encoding="utf-8")
    _write_tree(dest / "starter", draft.starter)
    _write_tree(dest / "gold", draft.gold)
    _write_tree(dest / "tests", draft.tests)
    (dest / "task.yaml").write_text(
        "schema: aethens-task/v1\n"
        f"id: {json.dumps(draft.id)}\n"
        "language: python\n"
        f"image: {json.dumps(draft.image)}\n"
        "statement: statement.md\n"
        "starter: starter\n"
        "tests: tests\n"
        f"verifier: {_yaml_list(draft.verifier)}\n"
        f"timeout_s: {draft.timeout_s}\n"
        "gold: gold\n",
        encoding="utf-8",
    )
    if draft.provenance:
        (dest / "PROVENANCE.json").write_text(
            json.dumps(dict(draft.provenance), indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )
