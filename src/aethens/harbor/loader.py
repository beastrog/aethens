"""Load a Harbor task directory for static verifier analysis.

A Harbor task is ``task.toml`` plus ``tests/test.sh``. The loader never executes
task code. Oversized or binary files are skipped and recorded; they do not fail
the whole task. Symlink escapes, dangling links and special files still fail.
"""

from __future__ import annotations

import os
import re
import stat
import tomllib
from dataclasses import dataclass
from pathlib import Path

from aethens.errors import (
    MissingFileError,
    SchemaError,
    SymlinkEscapeError,
    TaskLoadError,
)
from aethens.harbor.detect import detect_language, language_from_toml
from aethens.harbor.languages import LANGUAGES
from aethens.harbor.limits import MAX_HARBOR_READ_BYTES, looks_binary
from aethens.limits import resolve_max_file_bytes
from aethens.models import Task
from aethens.runner import valid_image

_ID_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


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


def is_harbor_task(path: Path) -> bool:
    return (path / "task.toml").is_file() and (path / "tests" / "test.sh").is_file()


def _inside(path: Path, root: Path) -> bool:
    return path == root or path.is_relative_to(root)


def _safe_id(raw: str) -> str:
    cleaned = _ID_SAFE.sub("-", raw).strip("-.")
    if not cleaned or not cleaned[0].isalnum():
        cleaned = "harbor-task"
    return cleaned[:100]


def _scan_harbor_tree(root: Path) -> None:
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in sorted(dirnames + filenames):
            p = Path(dirpath) / name
            st = p.lstat()
            if stat.S_ISLNK(st.st_mode):
                target = p.resolve(strict=False)
                if not _inside(target, root):
                    raise SymlinkEscapeError(
                        f"{p.relative_to(root)} points outside the task directory"
                    )
                if not target.exists():
                    raise MissingFileError(f"{p.relative_to(root)} is a dangling symlink")
                st = target.stat()
            if stat.S_ISDIR(st.st_mode):
                continue
            if not stat.S_ISREG(st.st_mode):
                raise SchemaError(f"{p.relative_to(root)} is not a regular file or directory")


def _is_verifier_path(rel: str) -> bool:
    if rel in {"tests/test.sh", "tests/test.bat", "tests/grader.py", "tests/config.json"}:
        return True
    if rel.startswith("tests/"):
        return True
    name = rel.rsplit("/", 1)[-1]
    return any(spec.test_file.search(rel) or name in spec.manifest_names for spec in LANGUAGES)


def _read_capped(path: Path, cap: int) -> bytes:
    with path.open("rb") as fh:
        data = fh.read(cap + 1)
    return data


def load_harbor_task(
    path: str | os.PathLike[str], *, max_file_bytes: int | None = None
) -> HarborLoad:
    """Load one Harbor task. Raises a TaskLoadError subclass on unsafe trees."""
    given = Path(path)
    if not given.is_dir():
        raise MissingFileError(f"{given}: task directory does not exist")
    root = given.resolve(strict=True)
    toml_path = root / "task.toml"
    test_sh_path = root / "tests" / "test.sh"
    if not toml_path.is_file():
        raise MissingFileError(f"{root}: no task.toml (not a Harbor task)")
    if not test_sh_path.is_file():
        raise MissingFileError(f"{root}: no tests/test.sh")
    instruction = root / "instruction.md"
    if not instruction.is_file():
        raise MissingFileError(f"{root}: no instruction.md")
    try:
        cap = resolve_max_file_bytes(max_file_bytes)
    except ValueError as exc:
        raise SchemaError(str(exc)) from exc
    _scan_harbor_tree(root)
    try:
        meta = tomllib.loads(toml_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        raise SchemaError(f"{toml_path}: {exc}") from exc
    if not isinstance(meta, dict):
        raise SchemaError(f"{toml_path}: expected a table")

    skipped: list[SkippedFile] = []
    sources: dict[str, str] = {}
    read_budget = 0
    relative_files: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in {".git", "node_modules", "target"})
        for name in sorted(filenames):
            file_path = Path(dirpath) / name
            rel = file_path.relative_to(root).as_posix()
            relative_files.append(rel)
            try:
                size = file_path.stat().st_size
            except OSError as exc:
                raise TaskLoadError(f"{rel}: cannot stat: {exc}") from exc
            verifier = _is_verifier_path(rel)
            if size > cap:
                skipped.append(SkippedFile(rel, f"{size} bytes exceeds max_file_bytes {cap}", size))
                continue
            if not verifier and not rel.endswith((".patch", ".diff", ".sh", ".py", ".toml")):
                # Non-verifier assets are not needed for static analysis.
                if size > 0:
                    sample = _read_capped(file_path, min(8192, cap))
                    if looks_binary(name, sample[:8192]):
                        skipped.append(SkippedFile(rel, "binary non-verifier asset", size))
                continue
            sample = _read_capped(file_path, cap)
            if len(sample) > cap:
                skipped.append(
                    SkippedFile(rel, f"grew past max_file_bytes {cap} while reading", size)
                )
                continue
            if looks_binary(name, sample[:8192]) and not rel.endswith((".patch", ".diff")):
                skipped.append(SkippedFile(rel, "binary file skipped", size))
                continue
            if read_budget + len(sample) > MAX_HARBOR_READ_BYTES:
                skipped.append(SkippedFile(rel, "Harbor read budget exhausted", size))
                continue
            try:
                text = sample.decode("utf-8")
            except UnicodeError:
                skipped.append(SkippedFile(rel, "not valid UTF-8", size))
                continue
            sources[rel] = text
            read_budget += len(sample)

    test_sh = sources.get("tests/test.sh")
    if test_sh is None:
        raise MissingFileError(f"{root}: tests/test.sh could not be read as UTF-8 text")

    language = detect_language(
        metadata_language=language_from_toml(meta),
        test_sh=test_sh,
        relative_files=relative_files,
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
    timeout = 60
    verifier_tbl = meta.get("verifier")
    if isinstance(verifier_tbl, dict):
        raw_timeout = verifier_tbl.get("timeout_sec")
        if isinstance(raw_timeout, (int, float)) and not isinstance(raw_timeout, bool):
            timeout = max(1, min(3600, int(raw_timeout)))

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
        verifier=("bash", "tests/test.sh"),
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
