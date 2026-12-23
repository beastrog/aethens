"""Loader and validator for the aethens-task/v1 directory format (see docs/task-format.md).

Security properties (tested in tests/test_task_loader.py):
- The whole task directory is scanned before anything is parsed (``aethens._tree``). Symlinks that
  resolve outside the task directory, dangling symlinks, special files (FIFOs, devices, sockets),
  unreadable directories, directories nested deeper than ``MAX_DEPTH`` and files larger than
  ``MAX_FILE_BYTES`` are rejected, so nothing outside the task directory is ever read, and copying
  the task later cannot hang on a FIFO. YAML files have a smaller limit, ``MAX_META_BYTES``.
- The directories a run copies are walked the way the runner will walk them. Symlink cycles, links
  that multiply the content, and layers that disagree about a file or directory are rejected.
- Every path field must be relative, without '..', and resolve inside the task directory.
- ``image`` and ``id`` are restricted to conservative character sets so they can never be parsed as
  command-line options by the docker CLI.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from typing import Any

from aethens._tree import is_inside, refuse_deep, refuse_unreadable, scan_tree
from aethens._yaml import UnreadableYamlError, read_yaml, show
from aethens.errors import (
    DuplicateIdError,
    MissingFileError,
    RunnerError,
    SchemaError,
    SymlinkEscapeError,
    TaskLoadError,
    UnsafePathError,
)
from aethens.limits import resolve_max_file_bytes
from aethens.models import TASK_SCHEMA, Candidate, Label, LabelSource, Task
from aethens.runner import valid_image
from aethens.runner.workdir import check_layers, layer_kinds

DEFAULT_IMAGE = "python:3.12-slim"
DEFAULT_TIMEOUT_S = 60
MAX_TIMEOUT_S = 3600

_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}")  # always with fullmatch: `$` allows "x\n"
_REQUIRED = ("schema", "id", "language", "statement", "starter", "tests", "verifier", "gold")
_OPTIONAL = ("image", "timeout_s")
# The harbor runner profile is selected only with ``aethens audit --profile harbor``.
_CLI_ONLY_KEYS = ("profile", "runner", "runner_profile", "harbor")
_LABEL_SUFFIX = ".label.yaml"
_LABEL_KEYS_REQUIRED = ("label_source",)
_LABEL_KEYS_OPTIONAL = ("note",)


def _read_yaml(path: Path, where: str) -> Any:
    try:
        return read_yaml(path)
    except UnreadableYamlError as exc:
        raise SchemaError(f"{where}: {exc}") from None


def _key_list(keys: Iterable[object]) -> str:
    return f"[{', '.join(sorted(map(show, keys))[:20])}]"


def _rel_path(value: Any, key: str, root: Path, *, want_dir: bool) -> Path:
    if not isinstance(value, str) or not value or "\x00" in value:
        raise SchemaError(f"task.yaml: '{key}' must be a non-empty relative path string")
    pure = PurePosixPath(value)
    if pure.is_absolute() or value.startswith("\\") or re.match(r"^[A-Za-z]:", value):
        raise UnsafePathError(f"task.yaml: '{key}' must be relative, got {show(value)}")
    if ".." in pure.parts:
        raise UnsafePathError(f"task.yaml: '{key}' must not contain '..', got {show(value)}")
    try:
        full = (root / pure).resolve(strict=False)
        exists = full.exists()
    except OSError as exc:  # for example a name that is too long
        raise SchemaError(f"task.yaml: '{key}': {exc.strerror}: {show(value)}") from None
    if not is_inside(full, root):
        raise SymlinkEscapeError(f"task.yaml: '{key}' resolves outside the task directory")
    if not exists:
        raise MissingFileError(f"task.yaml: '{key}' points to {show(value)}, which does not exist")
    if want_dir and not full.is_dir():
        raise SchemaError(f"task.yaml: '{key}' must be a directory")
    if not want_dir and not full.is_file():
        raise SchemaError(f"task.yaml: '{key}' must be a file")
    return Path(pure)


def _load_label(path: Path, root: Path) -> LabelSource:
    where = str(path.relative_to(root))
    data = _read_yaml(path, where)
    if not isinstance(data, dict):
        raise SchemaError(f"{where}: expected a mapping")
    unknown = set(data) - set(_LABEL_KEYS_REQUIRED) - set(_LABEL_KEYS_OPTIONAL)
    if unknown:
        raise SchemaError(f"{where}: unknown keys {_key_list(unknown)}")
    if "label_source" not in data:
        raise SchemaError(f"{where}: missing 'label_source'")
    if "note" in data and not isinstance(data["note"], str):
        raise SchemaError(f"{where}: 'note' must be a string")
    try:
        return LabelSource(data["label_source"])
    except ValueError:
        allowed = ", ".join(s.value for s in LabelSource)
        raise SchemaError(
            f"{where}: label_source {show(data['label_source'])} is not one of: {allowed}"
        ) from None


def _load_candidates(root: Path) -> tuple[Candidate, ...]:
    cdir = root / "candidates"
    if not cdir.exists():
        return ()
    if not cdir.is_dir():
        raise SchemaError("candidates must be a directory")
    for entry in sorted(cdir.iterdir()):
        if entry.name not in ("valid", "invalid") or not entry.is_dir():
            raise SchemaError(
                f"candidates/{entry.name}: only 'valid/' and 'invalid/' directories are allowed"
            )
    found: list[Candidate] = []
    names: set[str] = set()
    for label in (Label.VALID, Label.INVALID):
        ldir = cdir / label.value
        if not ldir.is_dir():
            continue
        entries = sorted(ldir.iterdir())
        dirs = [e for e in entries if e.is_dir()]
        sidecars = {e.name for e in entries if e.is_file() and e.name.endswith(_LABEL_SUFFIX)}
        others = [e for e in entries if not e.is_dir() and e.name not in sidecars]
        if others:
            raise SchemaError(f"candidates/{label.value}/{others[0].name}: unexpected file")
        for d in dirs:
            if not _ID_RE.fullmatch(d.name):
                raise SchemaError(f"candidates/{label.value}/{d.name}: invalid candidate name")
            if d.name in names:
                raise DuplicateIdError(f"candidate name {d.name!r} is used more than once")
            names.add(d.name)
            sidecar = ldir / f"{d.name}{_LABEL_SUFFIX}"
            if sidecar.name not in sidecars:
                raise MissingFileError(
                    f"candidates/{label.value}/{d.name}: missing label sidecar {sidecar.name}"
                )
            found.append(
                Candidate(
                    name=d.name,
                    path=Path("candidates") / label.value / d.name,
                    label=label,
                    label_source=_load_label(sidecar, root),
                )
            )
        orphans = sidecars - {f"{d.name}{_LABEL_SUFFIX}" for d in dirs}
        if orphans:
            raise SchemaError(
                f"candidates/{label.value}/{sorted(orphans)[0]}: no matching directory"
            )
    return tuple(found)


def load_task(path: str | os.PathLike[str], *, max_file_bytes: int | None = None) -> Task:
    """Load and validate one aethens-task/v1 directory. Raises a TaskLoadError subclass."""
    given = Path(path)
    if not given.is_dir():
        raise MissingFileError(f"{given}: task directory does not exist")
    root = given.resolve(strict=True)
    yaml_path = root / "task.yaml"
    if not os.path.lexists(yaml_path):
        raise MissingFileError(f"{root}: no task.yaml")
    try:
        cap = resolve_max_file_bytes(max_file_bytes)
    except ValueError as exc:
        raise SchemaError(str(exc)) from exc
    scan_tree(root, cap)  # rejects an escaping task.yaml symlink before it is read
    data = _read_yaml(yaml_path, "task.yaml")
    if not isinstance(data, dict):
        raise SchemaError("task.yaml: expected a mapping at the top level")
    cli_only = [k for k in _CLI_ONLY_KEYS if k in data]
    if cli_only:
        raise SchemaError(
            "task.yaml: runner profile is selected only on the command line "
            f"(aethens audit --profile harbor); refused keys {cli_only}"
        )
    unknown = set(data) - set(_REQUIRED) - set(_OPTIONAL)
    if unknown:
        raise SchemaError(f"task.yaml: unknown keys {_key_list(unknown)}")
    missing = [k for k in _REQUIRED if k not in data]
    if missing:
        raise SchemaError(f"task.yaml: missing required keys {missing}")
    if data["schema"] != TASK_SCHEMA:
        raise SchemaError(f"task.yaml: schema must be {TASK_SCHEMA!r}, got {show(data['schema'])}")
    task_id = data["id"]
    if not isinstance(task_id, str) or not _ID_RE.fullmatch(task_id):
        raise SchemaError(f"task.yaml: id {show(task_id)} must match {_ID_RE.pattern}")
    if data["language"] != "python":
        raise SchemaError(
            f"task.yaml: language must be 'python' in v0.1, got {show(data['language'])}"
        )
    image = data.get("image", DEFAULT_IMAGE)
    if not isinstance(image, str) or not valid_image(image):
        raise SchemaError(f"task.yaml: image {show(image)} is not a valid image reference")
    timeout = data.get("timeout_s", DEFAULT_TIMEOUT_S)
    if (
        isinstance(timeout, bool)
        or not isinstance(timeout, int)
        or not 1 <= timeout <= MAX_TIMEOUT_S
    ):
        raise SchemaError(f"task.yaml: timeout_s must be an integer from 1 to {MAX_TIMEOUT_S}")
    verifier = data["verifier"]
    if (
        not isinstance(verifier, list)
        or not verifier
        or not all(isinstance(a, str) and a and "\x00" not in a for a in verifier)
    ):
        raise SchemaError("task.yaml: verifier must be a non-empty list of non-empty strings")
    task = Task(
        id=task_id,
        root=root,
        language="python",
        image=image,
        statement=_rel_path(data["statement"], "statement", root, want_dir=False),
        starter=_rel_path(data["starter"], "starter", root, want_dir=True),
        tests=_rel_path(data["tests"], "tests", root, want_dir=True),
        verifier=tuple(verifier),
        timeout_s=timeout,
        gold=_rel_path(data["gold"], "gold", root, want_dir=True),
        candidates=_load_candidates(root),
    )
    _check_layers(task)
    return task


def _check_layers(task: Task) -> None:
    """Refuse a task whose work directory cannot be assembled, before any check runs it."""

    def kinds(layer: Path, dest: Path = Path(".")) -> dict[str, bool]:
        try:
            return layer_kinds(task.root / layer, dest)
        except RunnerError as exc:
            raise SchemaError(f"{layer.as_posix()}: {exc}") from None

    starter, tests = kinds(task.starter), kinds(task.tests, task.tests)
    for overlay in (task.gold, *(c.path for c in task.candidates)):
        layers = (starter, kinds(overlay), tests)
        try:
            check_layers(layers)
        except RunnerError as exc:
            raise SchemaError(f"{overlay.as_posix()}: {exc}") from None


def load_tasks(
    path: str | os.PathLike[str], *, max_file_bytes: int | None = None
) -> tuple[Task, ...]:
    """Load one task directory, or every task directory found under ``path`` (sorted by path).

    Discovery does not follow symlinks, skips hidden directories, and does not descend into a
    directory once it holds a task.yaml or a Harbor ``task.toml``. A directory with task.yaml
    is an aethens-task/v1 task even if task.toml is also present. A directory that cannot be
    read is an error: it may hold tasks.
    """
    from aethens.harbor.loader import is_harbor_task, load_harbor_task

    base = Path(path)
    if not base.is_dir():
        raise MissingFileError(f"{base}: not a directory")
    if os.path.lexists(base / "task.yaml"):
        return (load_task(base, max_file_bytes=max_file_bytes),)
    if is_harbor_task(base):
        return (load_harbor_task(base, max_file_bytes=max_file_bytes).task,)
    roots: list[tuple[Path, str]] = []
    for dirpath, dirnames, filenames in os.walk(base, onerror=refuse_unreadable):
        dirnames[:] = sorted(d for d in dirnames if not d.startswith("."))
        here = Path(dirpath)
        refuse_deep(here, base)
        if "task.yaml" in filenames:
            roots.append((here, "v1"))
            dirnames[:] = []
        elif is_harbor_task(here):
            roots.append((here, "harbor"))
            dirnames[:] = []
    if not roots:
        raise MissingFileError(f"{base}: no task.yaml or Harbor task.toml found")
    tasks: list[Task] = []
    seen: dict[str, Path] = {}
    for r, kind in sorted(roots, key=lambda item: item[0]):
        try:
            if kind == "harbor":
                task = load_harbor_task(r, max_file_bytes=max_file_bytes).task
            else:
                task = load_task(r, max_file_bytes=max_file_bytes)
        except TaskLoadError as exc:
            raise type(exc)(f"{r}: {exc}") from exc
        if task.id in seen:
            raise DuplicateIdError(f"task id {task.id!r} is used by {seen[task.id]} and {r}")
        seen[task.id] = r
        tasks.append(task)
    return tuple(tasks)
