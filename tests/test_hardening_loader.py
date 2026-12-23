"""Hostile or broken task directories: every one is a typed, short error, never a traceback."""

from __future__ import annotations

import json
import os
import shutil
import time
from collections.abc import Iterator
from pathlib import Path

import pytest

from aethens.adapters import load_harbor_task, load_task, load_tasks
from aethens.errors import FieldMapError, SchemaError, TaskLoadError
from aethens.importers.swe_jsonl import load_field_map
from aethens.limits import MAX_DEPTH, MAX_META_BYTES
from aethens.runner.workdir import remove_tree

FIELDS = {
    "schema": "aethens-task/v1",
    "id": "t",
    "language": "python",
    "statement": "statement.md",
    "starter": "starter",
    "tests": "tests",
    "gold": "gold",
    "verifier": '["python", "-c", "1"]',
}
not_root = pytest.mark.skipif(os.getuid() == 0, reason="root ignores file modes")


def _task(root: Path, extra: str = "", **changed: str) -> Path:
    for sub in ("starter", "gold", "tests"):
        (root / sub).mkdir(parents=True)
        (root / sub / "m.py").write_text("x = 1\n", encoding="utf-8")
    (root / "statement.md").write_text("do it\n", encoding="utf-8")
    lines = [f"{key}: {value}\n" for key, value in (FIELDS | changed).items()]
    (root / "task.yaml").write_text(extra + "".join(lines), encoding="utf-8")
    return root


def _harbor_task(root: Path) -> Path:
    (root / "tests").mkdir(parents=True)
    (root / "instruction.md").write_text("do it\n", encoding="utf-8")
    (root / "task.toml").write_text("", encoding="utf-8")
    (root / "tests" / "test.sh").write_text("pytest\n", encoding="utf-8")
    return root


# --- task.yaml content -------------------------------------------------------------------------

# 30 levels of ten aliases each: a kilobyte of YAML that would print as 10**30 items.
_BILLION = "a0: &a0 [lol, lol]\n" + "".join(
    f"a{n}: &a{n} [{', '.join([f'*a{n - 1}'] * 10)}]\n" for n in range(1, 30)
)


@pytest.mark.parametrize("field", ["schema", "id", "language", "image", "statement", "gold"])
def test_a_nested_alias_value_is_a_short_error(tmp_path: Path, field: str) -> None:
    """``image`` used to answer with a 580 MB message after 7 seconds, at 8 levels."""
    root = _task(tmp_path / "t", _BILLION, **{field: "*a29"})
    started = time.monotonic()
    with pytest.raises(SchemaError) as caught:
        load_task(root)
    assert len(str(caught.value)) < 5000
    assert time.monotonic() - started < 5


def test_a_nested_alias_label_is_a_short_error(tmp_path: Path) -> None:
    root = _task(tmp_path / "t")
    (root / "candidates" / "valid" / "c").mkdir(parents=True)
    (root / "candidates" / "valid" / "c.label.yaml").write_text(
        "label_source: [&a [x, x], &b [*a, *a], &c [*b, *b], &d [*c, *c], &e [*d, *d]]\n"
    )
    with pytest.raises(SchemaError, match="label_source") as caught:
        load_task(root)
    assert len(str(caught.value)) < 5000


@pytest.mark.parametrize(
    ("content", "problem"),
    [
        (b"id: \xff\xfe\n", "not valid UTF-8"),
        (b"timeout_s: 2026-13-45\n", "ValueError"),
        (b"timeout_s: 9" + b"0" * 5000 + b"\n", "ValueError"),
        (b"timeout_s: !!int ''\n", "IndexError"),
        (b"timeout_s: !!bool maybe\n", "KeyError"),
        (b"timeout_s: !!timestamp never\n", "AttributeError"),
        (b"? [a, b]\n: 1\n", "not a plain value"),
        (b"? {a: b}\n: 1\n", "not a plain value"),
        (b"verifier: " + b"[" * 5000 + b"\n", "invalid YAML"),
        (b"verifier: " + b"[" * 5000 + b"]" * 5000 + b"\n", "nested too deeply"),
        (b'verifier: ["\\ud800"]\n', "not valid Unicode"),
        (b"a: &a {x: 1}\nb: {<<: *a}\n", "invalid YAML"),
        (b"!!python/object/apply:os.system ['true']\n", "invalid YAML"),
        (b"timeout_s: 0x" + b"f" * 5000 + b"\n", "missing required keys"),
        (b"? 0x" + b"f" * 5000 + b"\n: 1\n", "unknown keys"),
        (b"", "expected a mapping"),
        (b"\x00", "invalid YAML"),
    ],
)
def test_broken_yaml_is_a_schema_error(tmp_path: Path, content: bytes, problem: str) -> None:
    root = _task(tmp_path / "t")
    (root / "task.yaml").write_bytes(content)
    with pytest.raises(SchemaError, match=rf"task\.yaml: .*{problem}") as caught:
        load_task(root)
    assert len(str(caught.value)) < 5000


def test_task_yaml_that_is_a_directory_is_a_schema_error(tmp_path: Path) -> None:
    root = _task(tmp_path / "t")
    (root / "task.yaml").unlink()
    (root / "task.yaml").mkdir()
    with pytest.raises(SchemaError, match="cannot read the file"):
        load_task(root)


def test_a_json_style_emoji_in_the_verifier_survives(tmp_path: Path) -> None:
    """``json.dumps`` writes a surrogate pair. Kept as two halves, no process could get it."""
    command = ["python", "-c", "print('\N{GRINNING FACE}')"]
    assert "\\ud83d\\ude00" in json.dumps(command)
    task = load_task(_task(tmp_path / "t", verifier=json.dumps(command)))
    assert list(task.verifier) == command
    assert os.fsencode(task.verifier[2])


@pytest.mark.parametrize("field", ["statement", "starter", "tests", "gold"])
def test_a_path_that_is_too_long_is_a_schema_error(tmp_path: Path, field: str) -> None:
    with pytest.raises(SchemaError, match=field):
        load_task(_task(tmp_path / "t", **{field: "a" * 300}))


def test_a_broken_field_map_is_a_field_map_error(tmp_path: Path) -> None:
    path = tmp_path / "map.yaml"
    nested = b"x: " + b"[" * 5000 + b"]" * 5000
    for content in (b"\xff", b"? [a]\n: 1\n", b"x: 2026-13-45\n", nested):
        path.write_bytes(content)
        with pytest.raises(FieldMapError, match=r"map\.yaml"):
            load_field_map(path)
    path.write_text(_BILLION + "schema: *a29\n", encoding="utf-8")
    with pytest.raises(FieldMapError, match="schema") as caught:
        load_field_map(path)
    assert len(str(caught.value)) < 5000


@pytest.mark.parametrize("name", ["task.yaml", "task.toml", "a.label.yaml", "map.yaml"])
def test_metadata_has_a_limit_of_its_own(tmp_path: Path, name: str) -> None:
    """1 MB of YAML keeps PyYAML busy for 8 seconds; the limit for other files is 5 MB."""
    root = _harbor_task(tmp_path / "t") if name == "task.toml" else _task(tmp_path / "t")
    path = root / name
    if name == "a.label.yaml":
        (root / "candidates" / "valid" / "a").mkdir(parents=True)
        path = root / "candidates" / "valid" / name
        path.write_text("label_source: human\n", encoding="utf-8")

    def read() -> object:
        return load_field_map(path) if name == "map.yaml" else load_tasks(root)

    if name != "map.yaml":
        filler = MAX_META_BYTES - path.stat().st_size - 2
        path.write_bytes(path.read_bytes() + b"#" + b"x" * filler + b"\n")
        assert read()
    path.write_bytes(b"#" + b"x" * MAX_META_BYTES)
    with pytest.raises((TaskLoadError, FieldMapError), match="larger than"):
        read()


def test_a_task_toml_that_only_claims_a_size_is_not_read(tmp_path: Path) -> None:
    root = _harbor_task(tmp_path / "t")
    with open(root / "task.toml", "ab") as fh:
        fh.truncate(8 * 1024**3)  # sparse: reading it whole needs 8 GB of memory
    with pytest.raises(TaskLoadError, match="larger than"):
        load_harbor_task(root)


# --- directory trees ---------------------------------------------------------------------------


def _nest(directory: Path, levels: int) -> None:
    here = os.open(directory, os.O_RDONLY)
    for _ in range(levels):
        os.mkdir("d", dir_fd=here)
        below = os.open("d", os.O_RDONLY, dir_fd=here)
        os.close(here)
        here = below
    os.close(here)


@pytest.mark.parametrize("kind", ["v1", "harbor", "beside a task"])
def test_deep_directories_are_a_typed_error(tmp_path: Path, kind: str) -> None:
    """``os.walk`` raises RecursionError for this on Python 3.11, and every lookup gets slower."""
    root = _harbor_task(tmp_path / "t") if kind == "harbor" else _task(tmp_path / "t")
    deep = root / "tests"
    if kind == "beside a task":
        root, deep = tmp_path, tmp_path / "notes"
        deep.mkdir()
    _nest(deep, MAX_DEPTH - 1)
    assert load_tasks(root)
    shutil.rmtree(deep / "d")
    _nest(deep, 1100)
    try:
        with pytest.raises(SchemaError, match="nested deeper") as caught:
            load_tasks(root)
        assert len(str(caught.value)) < 500
    finally:
        assert remove_tree(deep / "d")  # shutil.rmtree cannot do it on Python 3.11 and 3.12


@pytest.mark.parametrize("kind", ["v1", "harbor"])
def test_a_symlink_loop_is_a_typed_error(tmp_path: Path, kind: str) -> None:
    """``Path.resolve`` raises a bare RuntimeError for this before Python 3.13."""
    root = _task(tmp_path / "t") if kind == "v1" else _harbor_task(tmp_path / "t")
    (root / "tests" / "a").symlink_to("b")
    (root / "tests" / "b").symlink_to("a")
    with pytest.raises(TaskLoadError, match=r"tests/a is a .*symlink"):
        load_tasks(root)


@pytest.fixture
def unreadable() -> Iterator[list[Path]]:
    """Paths the test locked; unlocked again afterwards so that pytest can delete them."""
    locked: list[Path] = []
    yield locked
    for path in locked:
        path.chmod(0o755)


def _lock(directory: Path, locked: list[Path], mode: int = 0) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "x.py").write_text("x = 1\n", encoding="utf-8")
    directory.chmod(mode)
    locked.append(directory)


@not_root
@pytest.mark.parametrize("mode", [0o000, 0o600])
@pytest.mark.parametrize("sub", ["gold/deep", "tests/deep", "notes"])
def test_an_unreadable_directory_in_a_task_is_an_error(
    tmp_path: Path, unreadable: list[Path], sub: str, mode: int
) -> None:
    """``os.walk`` skips it, so the audit used to go on without those files."""
    root = _task(tmp_path / "t")
    _lock(root / sub, unreadable, mode)
    with pytest.raises(SchemaError, match=rf"cannot read .*{sub}"):
        load_task(root)


@not_root
def test_an_unreadable_directory_in_a_harbor_task_is_an_error(
    tmp_path: Path, unreadable: list[Path]
) -> None:
    root = _harbor_task(tmp_path / "t")
    _lock(root / "tests" / "deep", unreadable)
    with pytest.raises(SchemaError, match=r"cannot read .*tests/deep"):
        load_harbor_task(root)


@not_root
def test_an_unreadable_task_is_not_silently_dropped_from_a_batch(
    tmp_path: Path, unreadable: list[Path]
) -> None:
    _task(tmp_path / "suite" / "good")
    _lock(tmp_path / "suite" / "locked", unreadable)
    with pytest.raises(SchemaError, match=r"cannot read .*suite/locked"):
        load_tasks(tmp_path / "suite")
