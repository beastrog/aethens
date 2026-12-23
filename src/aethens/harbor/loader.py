"""Load a Harbor task directory for static verifier analysis.

A Harbor task is ``task.toml`` plus ``tests/test.sh``. The loader never executes
task code. Oversized or binary files are skipped and recorded; they do not fail
the whole task. Symlink escapes, dangling links, special files and an oversized
``task.toml`` still fail.
"""

from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from aethens._tree import scan_tree
from aethens.errors import MissingFileError, OversizedFileError, SchemaError
from aethens.harbor.detect import detect_language, language_from_toml
from aethens.harbor.languages import LANGUAGES, SOURCE_SUFFIXES, is_fixture
from aethens.harbor.limits import MAX_HARBOR_READ_BYTES, looks_binary
from aethens.limits import MAX_META_BYTES, resolve_max_file_bytes
from aethens.models import Task
from aethens.runner import valid_image

_ID_SAFE = re.compile(r"[^A-Za-z0-9._-]+")
_PRUNED = frozenset({".git", "node_modules", "target"})
TEST_SH = "tests/test.sh"


@dataclass(frozen=True)
class SkippedFile:
    path: str
    reason: str
    size: int


@dataclass(frozen=True)
class HarborLoad:
    task: Task
    language: str
    test_sh: str
    sources: dict[str, str]
    verifier_files: tuple[str, ...]
    skipped_files: tuple[SkippedFile, ...]

    @property
    def unread_sources(self) -> tuple[SkippedFile, ...]:
        """Skipped files that could hold tests. Nothing is known about what they check."""
        return tuple(s for s in self.skipped_files if _is_verifier_source(s.path))


def is_harbor_task(path: Path) -> bool:
    return (path / "task.toml").is_file() and (path / "tests" / "test.sh").is_file()


def timeout_sec(verifier: object, *, default: int = 60) -> int:
    """Clamp ``[verifier].timeout_sec`` to 1..3600. Non-finite or huge values stay at *default*."""
    if not isinstance(verifier, dict):
        return default
    raw = verifier.get("timeout_sec")
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return default
    if raw != raw or raw in (float("inf"), float("-inf")):  # NaN or ±inf
        return default
    try:
        return max(1, min(3600, int(raw)))
    except (OverflowError, ValueError):
        return default


def is_harbor_only(path: Path) -> bool:
    """A Harbor directory that ``load_tasks`` loads as one: with a task.yaml it is a v1 task."""
    return is_harbor_task(path) and not os.path.lexists(path / "task.yaml")


def _safe_id(raw: str) -> str:
    cleaned = _ID_SAFE.sub("-", raw).strip("-.")
    if not cleaned or not cleaned[0].isalnum():
        cleaned = "harbor-task"
    return cleaned[:100]


def _is_verifier_path(rel: str) -> bool:
    if rel.startswith("tests/"):
        return True
    name = rel.rsplit("/", 1)[-1]
    return any(spec.test_file.search(rel) or name in spec.manifest_names for spec in LANGUAGES)


def _is_verifier_source(rel: str) -> bool:
    return _is_verifier_path(rel) and rel.endswith(SOURCE_SUFFIXES) and not is_fixture(rel)


def load_toml(path: Path) -> dict[str, object]:
    """Parse a ``task.toml``. Whatever is wrong with it is a TaskLoadError subclass."""
    try:
        with open(path, "rb") as fh:
            data = fh.read(MAX_META_BYTES + 1)
        if len(data) > MAX_META_BYTES:
            raise OversizedFileError(f"{path} is larger than {MAX_META_BYTES} bytes")
        return tomllib.loads(data.decode("utf-8"))
    except (OSError, ValueError, RecursionError) as exc:
        # ValueError covers TOML and Unicode errors, and an integer past the digit limit.
        # RecursionError: deeply nested tables or arrays.
        raise SchemaError(f"{path}: {exc or type(exc).__name__}") from exc


def _walk_files(root: Path) -> dict[str, Path]:
    """Every file by relative path, without the directories that hold no tests of the task."""
    files: dict[str, Path] = {}
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in _PRUNED)
        for name in sorted(filenames):
            path = Path(dirpath) / name
            files[path.relative_to(root).as_posix()] = path
    return files


def _read_sources(files: dict[str, Path], cap: int) -> tuple[dict[str, str], list[SkippedFile]]:
    """Read ``test.sh``, then test sources, then other text files, within the read budget.

    In that order, so bulky data files cannot use up the budget before the tests are read. A test
    source is decoded whatever bytes it holds: a stray NUL or a Latin-1 comment must not take the
    file out of the scan.
    """
    sources: dict[str, str] = {}
    skipped: list[SkippedFile] = []
    budget = MAX_HARBOR_READ_BYTES
    for rel in sorted(files, key=lambda r: (r != TEST_SH, not _is_verifier_source(r), r)):
        path, source = files[rel], _is_verifier_source(rel)
        wanted = _is_verifier_path(rel) or rel.endswith((".patch", ".diff", ".sh", ".py", ".toml"))
        try:
            size = path.stat().st_size
            if size > cap:
                reason = f"{size} bytes exceeds max_file_bytes {cap}"
                skipped.append(SkippedFile(rel, reason, size))
                continue
            with open(path, "rb") as fh:
                data = fh.read(cap + 1 if wanted else min(8192, cap))
        except OSError as exc:
            skipped.append(SkippedFile(rel, f"cannot read: {exc.strerror or exc}", 0))
            continue
        if not wanted:
            # Assets are not needed for static analysis; only note what they are.
            if looks_binary(path.name, data):
                skipped.append(SkippedFile(rel, "binary non-verifier asset", size))
        elif len(data) > cap:
            reason = f"grew past max_file_bytes {cap} while reading"
            skipped.append(SkippedFile(rel, reason, size))
        elif not source and looks_binary(path.name, data[:8192]):
            skipped.append(SkippedFile(rel, "binary file skipped", size))
        elif len(data) > budget:
            skipped.append(SkippedFile(rel, "Harbor read budget exhausted", size))
        else:
            try:
                text = data.decode("utf-8", "replace" if source else "strict")
            except UnicodeDecodeError:
                skipped.append(SkippedFile(rel, "not valid UTF-8", size))
                continue
            sources[rel] = text.replace("\x00", " ")
            budget -= len(data)
    return dict(sorted(sources.items())), sorted(skipped, key=lambda item: item.path)


def load_harbor_task(
    path: str | os.PathLike[str], *, max_file_bytes: int | None = None
) -> HarborLoad:
    """Load one Harbor task. Raises a TaskLoadError subclass on unsafe trees."""
    given = Path(path)
    if not given.is_dir():
        raise MissingFileError(f"{given}: task directory does not exist")
    root = given.resolve(strict=True)
    toml_path = root / "task.toml"
    if not toml_path.is_file():
        raise MissingFileError(f"{root}: no task.toml (not a Harbor task)")
    if not (root / TEST_SH).is_file():
        raise MissingFileError(f"{root}: no tests/test.sh")
    instruction = root / "instruction.md"
    if not instruction.is_file():
        raise MissingFileError(f"{root}: no instruction.md")
    try:
        cap = resolve_max_file_bytes(max_file_bytes)
    except ValueError as exc:
        raise SchemaError(str(exc)) from exc
    scan_tree(root)
    meta = load_toml(toml_path)
    files = _walk_files(root)
    sources, skipped = _read_sources(files, cap)
    test_sh = sources.get(TEST_SH)
    if test_sh is None:
        reason = next((s.reason for s in skipped if s.path == TEST_SH), "not read")
        raise MissingFileError(f"{root}: tests/test.sh could not be read ({reason})")

    language = detect_language(
        metadata_language=language_from_toml(meta),
        test_sh=test_sh,
        relative_files=files,
    )
    task_table = meta.get("task")
    raw_id = root.name
    if isinstance(task_table, dict) and isinstance(task_table.get("name"), str):
        raw_id = str(task_table["name"]).rsplit("/", 1)[-1]
    metadata = meta.get("metadata")
    if isinstance(metadata, dict) and isinstance(metadata.get("task_id"), str):
        raw_id = str(metadata["task_id"])
    env = meta.get("environment")
    image = "python:3.12-slim"
    if isinstance(env, dict) and isinstance(env.get("docker_image"), str) and env["docker_image"]:
        image = str(env["docker_image"])
        if not valid_image(image):
            raise SchemaError(
                f"task.toml: docker_image {image[:300]!r} is not a valid image reference"
            )
    timeout = timeout_sec(meta.get("verifier"), default=60)

    starter = Path("environment") if (root / "environment").is_dir() else Path("tests")
    gold = Path("solution") if (root / "solution").is_dir() else Path("tests")
    tests = Path("tests")
    task = Task(
        id=_safe_id(raw_id),
        root=root,
        language=language if language != "unknown" else "python",
        image=image,
        statement=Path("instruction.md"),
        starter=starter,
        tests=tests,
        verifier=("bash", TEST_SH),
        timeout_s=timeout,
        gold=gold,
        candidates=(),
    )
    verifier_files = tuple(sorted(rel for rel in sources if _is_verifier_path(rel)))
    return HarborLoad(
        task=task,
        language=language,
        test_sh=test_sh,
        sources=sources,
        verifier_files=verifier_files,
        skipped_files=tuple(skipped),
    )
