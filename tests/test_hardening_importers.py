"""Importers report a bad record and never lose, mix up or half-write a task."""

from __future__ import annotations

import json
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from aethens.adapters import load_task
from aethens.cli import main
from aethens.errors import ImporterError
from aethens.importers import TaskDraft, read_jsonl, write_task, write_tasks
from aethens.importers.bigcodebench import bigcodebench_drafts
from aethens.importers.common import safe_id
from aethens.importers.evalplus import humanevalplus_drafts, mbppplus_drafts
from aethens.importers.swebench import swebench_drafts
from test_importers import BCB_ROW, HE_ROW, MBPP_ROW, SWE_ROW

FORMATS: dict[str, tuple[Callable[..., Any], dict[str, Any], tuple[str, ...]]] = {
    "mbppplus": (mbppplus_drafts, MBPP_ROW, ("task_id", "code", "prompt", "test")),
    "humanevalplus": (
        humanevalplus_drafts,
        HE_ROW,
        ("task_id", "prompt", "canonical_solution", "entry_point", "test"),
    ),
    "bigcodebench": (
        bigcodebench_drafts,
        BCB_ROW,
        ("task_id", "complete_prompt", "canonical_solution", "test", "entry_point"),
    ),
    "swebench": (
        swebench_drafts,
        SWE_ROW,
        (
            "instance_id",
            "image",
            "eval_script",
            "log_parser",
            "patch",
            "problem_statement",
            "FAIL_TO_PASS",
            "PASS_TO_PASS",
        ),
    ),
}
FIELDS = [(fmt, field) for fmt, (_, _, fields) in FORMATS.items() for field in fields]


def _draft(**changes: Any) -> TaskDraft:
    values: dict[str, Any] = {
        "id": "t",
        "statement": "s",
        "starter": {},
        "gold": {"x.py": "x = 1\n"},
        "tests": {"t.py": ""},
        "verifier": ("python", "tests/t.py"),
        "image": "python:3.12-slim",
        "timeout_s": 10,
    }
    return TaskDraft(**(values | changes))


@pytest.mark.parametrize(("fmt", "field"), FIELDS)
@pytest.mark.parametrize("value", [None, 5.5, ["x", 1], {"a": 1}, True])
def test_a_field_of_the_wrong_type_is_named(fmt: str, field: str, value: object) -> None:
    drafts, row, _ = FORMATS[fmt]
    with pytest.raises(ImporterError, match=field):
        list(drafts([row | {field: value}]))


@pytest.mark.parametrize(("fmt", "field"), FIELDS)
def test_a_missing_field_is_named(fmt: str, field: str) -> None:
    drafts, row, _ = FORMATS[fmt]
    with pytest.raises(ImporterError, match=f"missing field '{field}'"):
        list(drafts([{k: v for k, v in row.items() if k != field}]))


def test_other_wrong_values_in_a_record() -> None:
    for row in (MBPP_ROW | {"test_list": 5}, MBPP_ROW | {"code": "x = " + "-" * 20_000 + "1\n"}):
        with pytest.raises(ImporterError, match="Mbpp/901"):
            list(mbppplus_drafts([row]))
    for name in ("FAIL_TO_PASS", "PASS_TO_PASS"):
        with pytest.raises(ImporterError, match=name):
            list(swebench_drafts([SWE_ROW | {name: "[" * 100_000}]))


def test_an_unknown_log_parser_is_refused() -> None:
    """The harness inside the container would fail every run, and C001 would blame the gold."""
    with pytest.raises(ImporterError, match="log_parser 'parse_log_nose' is not one of"):
        list(swebench_drafts([SWE_ROW | {"log_parser": "parse_log_nose"}]))


@pytest.mark.parametrize(
    "line",
    [
        b'{"task_id": "\xff"}',
        b"[" * 100_000,
        b'{"task_id": ' + b"9" * 5000 + b"}",
        b"\x00",
        b'{"task_id": 1} {"task_id": 2}',
    ],
    ids=["not UTF-8", "deep", "huge number", "NUL", "two objects"],
)
def test_an_unreadable_line_is_named_by_its_number(line: bytes, tmp_path: Path) -> None:
    source = tmp_path / "rows.jsonl"
    source.write_bytes(b'{"task_id": 1}\r\n\r\n' + line + b"\n")
    with pytest.raises(ImporterError, match=r"rows\.jsonl:3: not JSON: "):
        read_jsonl(source)


def test_an_id_made_of_nothing_usable_is_refused() -> None:
    with pytest.raises(ImporterError, match="cannot make a task id"):
        safe_id("\u65e5\u672c", "mbpp-")


@pytest.mark.parametrize("ids", [("a/b", "a b"), ("x" * 120 + "1", "x" * 120 + "2")])
def test_two_records_that_become_one_task_id_are_an_error(
    ids: tuple[str, str], tmp_path: Path
) -> None:
    """With --overwrite the second one replaced the first, and both were counted as imported."""
    drafts = bigcodebench_drafts([BCB_ROW | {"task_id": task_id} for task_id in ids])
    with pytest.raises(ImporterError, match="more than one record becomes this task id"):
        write_tasks(drafts, tmp_path, overwrite=True)


@pytest.mark.parametrize(
    "image", ["python:3.12-slim #comment", "a\ntimeout_s: 3600\n#", "BAD", "--privileged", ""]
)
def test_the_image_of_a_record_is_checked_before_anything_is_written(
    image: str, tmp_path: Path
) -> None:
    """`x #y` used to be cut at the comment, so the audit ran another image than the record's."""
    out = tmp_path / "out"
    with pytest.raises(ImporterError, match="not a valid image reference"):
        write_task(_draft(image=image), out)
    assert not out.exists()


def test_values_that_yaml_reads_as_something_else_stay_strings(tmp_path: Path) -> None:
    for task_id in ("1e5", "null", "2026-01-01"):
        assert load_task(write_task(_draft(id=task_id, image="123"), tmp_path)).id == task_id


@pytest.mark.parametrize(
    "broken",
    [
        {"gold": {}, "verifier": ("",)},
        {"statement": "\ud800"},
        {"gold": {"../x.py": ""}},
        {"image": "BAD"},
        {"timeout_s": 10**9},
    ],
    ids=["verifier", "surrogate", "path", "image", "timeout"],
)
def test_a_failed_import_leaves_the_old_task_and_no_partial_one(
    broken: dict[str, Any], tmp_path: Path
) -> None:
    dest = write_task(_draft(), tmp_path)
    before = {p: p.read_bytes() for p in dest.rglob("*") if p.is_file()}
    with pytest.raises(ImporterError):
        write_task(_draft(**broken), tmp_path, overwrite=True)
    with pytest.raises(ImporterError):
        write_task(_draft(id="new", **broken), tmp_path)
    assert [p.name for p in tmp_path.iterdir()] == ["t"]
    assert {p: p.read_bytes() for p in dest.rglob("*") if p.is_file()} == before


def test_overwrite_replaces_the_whole_task_and_never_follows_a_link(tmp_path: Path) -> None:
    out, elsewhere = tmp_path / "out", tmp_path / "elsewhere"
    dest = write_task(_draft(), out)
    (dest / "gold" / "stale.py").write_text("")
    write_task(_draft(gold={"y.py": ""}), out, overwrite=True)
    assert [p.name for p in (dest / "gold").iterdir()] == ["y.py"]
    assert dest.stat().st_mode & 0o777 == (out.stat().st_mode & 0o777)
    elsewhere.mkdir()
    (elsewhere / "keep").write_text("keep")
    for target in (elsewhere, tmp_path / "missing"):
        (out / "link").symlink_to(target)
        with pytest.raises(ImporterError, match="already exists"):
            write_task(_draft(id="link"), out)
        assert not write_task(_draft(id="link"), out, overwrite=True).is_symlink()
        assert (elsewhere / "keep").read_text() == "keep" and not (tmp_path / "missing").exists()
        write_task(_draft(id="link"), out, overwrite=True).rename(tmp_path / f"was-{target.name}")
    assert [p.name for p in out.iterdir()] == ["t"]


def _import(tmp_path: Path, rows: list[dict[str, Any]], *args: str) -> tuple[int, list[str]]:
    source, out = tmp_path / "rows.jsonl", tmp_path / "out"
    source.write_text("".join(json.dumps(row) + "\n" for row in rows))
    code = main(["import", "mbppplus", str(source), str(out), *args])
    return code, sorted(p.name for p in out.iterdir()) if out.exists() else []


def test_an_import_that_selects_nothing_is_an_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = [MBPP_ROW, MBPP_ROW | {"task_id": 902}]
    assert _import(tmp_path, []) == (2, [])
    assert "no records" in capsys.readouterr().err
    assert _import(tmp_path, rows, "--only", "902,9999,777") == (2, [])
    assert "--only: no record with the id 777, 9999" in capsys.readouterr().err
    assert _import(tmp_path, rows, "--only", " 902 , ") == (0, ["mbpp-902"])
    assert _import(tmp_path, rows, "--only", "901") == (0, ["mbpp-901", "mbpp-902"])
