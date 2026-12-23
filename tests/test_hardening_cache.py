"""The cache may only ever save time: it must not change, lose or crash an audit."""

from __future__ import annotations

import json
import os
import shutil
import time
from collections.abc import Callable
from dataclasses import fields, replace
from pathlib import Path

import pytest

from aethens.adapters import load_task
from aethens.audit import run_audit
from aethens.cache import ResultCache, cache_key, default_cache_dir
from aethens.checks import C001GoldSanity
from aethens.checks.base import CheckContext
from aethens.cli import main
from aethens.errors import CacheError
from aethens.limits import MAX_HASH_BYTES
from aethens.models import Budget, Report, Task
from aethens.runner import RunResult, RunSpec
from fakes import FakeRunner, result
from harbor_fixtures import CLEAN_GO, CLEAN_TEST_SH, write_harbor_task

PLAIN_ADD = Path(__file__).parent / "fixtures" / "plain-add"
FINGERPRINT = "id=sha256:" + "ab" * 32 + ";repo="


def _task(tmp_path: Path) -> Task:
    root = tmp_path / "plain-add"
    if not root.exists():
        shutil.copytree(PLAIN_ADD, root)
    return load_task(root)


def _runner(decide: Callable[[RunSpec, int], RunResult] | None = None) -> FakeRunner:
    """The starter fails and the gold passes, unless ``decide`` says otherwise."""
    runner = FakeRunner(decide or (lambda spec, _i: result(1 if len(spec.layers) == 2 else 0)))
    runner.mode = "docker"
    return runner


def _audit(task: Task, cache: ResultCache, runner: FakeRunner) -> Report:
    ctx = CheckContext(runner=runner, seed=0, budget=Budget.SMOKE)
    return run_audit(
        [task],
        [C001GoldSanity()],
        ctx,
        cache=cache,
        image_fingerprint=lambda _image: FINGERPRINT,
    )


# --- entries that cannot be used ---------------------------------------------------------------


@pytest.mark.parametrize(
    "damage",
    [
        pytest.param(lambda good: b"", id="empty"),
        pytest.param(lambda good: good[: len(good) // 2], id="half of it"),
        pytest.param(lambda good: b"\0" * 4096, id="zeros"),
        pytest.param(lambda good: good[:50] + b"\xff\xfe\x00" + good[50:], id="not UTF-8"),
        pytest.param(lambda good: b"[" * 100_000, id="deep list"),
        pytest.param(lambda good: b'{"a":' * 100_000, id="deep object"),
        pytest.param(lambda good: b"[]", id="a list"),
        pytest.param(lambda good: b"null", id="null"),
        pytest.param(lambda good: b"9" * 10_000, id="huge number"),
        pytest.param(
            lambda good: json.dumps({**json.loads(good), "findings": ["x"]}).encode(),
            id="finding is a string",
        ),
        pytest.param(
            lambda good: json.dumps({**json.loads(good), "findings": [{"id": 1}]}).encode(),
            id="finding without fields",
        ),
        pytest.param(
            lambda good: json.dumps({**json.loads(good), "coverage": [None]}).encode(),
            id="coverage is null",
        ),
        pytest.param(
            lambda good: json.dumps({**json.loads(good), "task_id": "another"}).encode(),
            id="another task",
        ),
    ],
)
def test_a_damaged_entry_is_a_miss_and_is_replaced(
    tmp_path: Path, damage: Callable[[bytes], bytes]
) -> None:
    task, cache = _task(tmp_path), ResultCache(tmp_path / "cache")
    clean = _audit(task, cache, _runner())
    (entry,) = cache.root.rglob("*.json")
    good = entry.read_bytes()
    entry.write_bytes(damage(good))
    runner = _runner()
    again = _audit(task, cache, runner)
    assert len(runner.specs) == 2 and again.findings == clean.findings
    assert entry.read_bytes() == good
    assert list(cache.root.rglob(".*tmp*")) == []


def test_an_entry_that_cannot_be_opened_is_a_miss(tmp_path: Path) -> None:
    task, cache = _task(tmp_path), ResultCache(tmp_path / "cache")
    _audit(task, cache, _runner())
    (entry,) = cache.root.rglob("*.json")
    entry.unlink()
    entry.mkdir()
    runner = _runner()
    report = _audit(task, cache, runner)
    assert len(runner.specs) == 2 and report.task_ids == ("plain-add",)
    assert cache.not_stored[0].startswith("plain-add: cannot write cache entry")
    assert list(cache.root.rglob(".*tmp*")) == []


# --- a finished result is never thrown away ----------------------------------------------------


def test_a_full_disk_does_not_lose_the_finished_audit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def no_space(_src: object, _dst: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("aethens.cache.os.replace", no_space)
    cache = ResultCache(tmp_path / "cache")
    always_pass = _runner(lambda _spec, _i: result(0))
    report = _audit(_task(tmp_path), cache, always_pass)
    assert [f.check_id for f in report.findings] == ["C001"]
    assert "No space left on device" in cache.not_stored[0]
    assert [p for p in cache.root.rglob("*") if p.is_file()] == []


def test_the_cli_reports_the_audit_and_says_it_was_not_stored(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def no_space(_src: object, _dst: object) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr("aethens.cache.os.replace", no_space)
    task = _task(tmp_path)
    args = ["audit", str(task.root), "--unsafe-local", "--check", "C001", "--budget", "smoke"]
    code = main([*args, "--format", "json", "--cache-dir", str(tmp_path / "cache")])
    out, err = capsys.readouterr()
    assert code == 0 and json.loads(out)["task_ids"] == ["plain-add"]
    assert "warning: 1 result(s) could not be stored for the next run, first: plain-add" in err


def test_a_task_too_large_to_hash_is_audited_without_the_cache(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A Harbor task may hold large assets, and a sparse file can claim any size."""
    root = write_harbor_task(
        tmp_path / "h",
        language="go",
        test_name="calc_test.go",
        test_body=CLEAN_GO,
        test_sh=CLEAN_TEST_SH,
    )
    args = ["audit", str(root), "--format", "json", "--cache-dir", str(tmp_path / "cache")]
    with open(root / "weights.bin", "wb") as fh:
        fh.truncate(MAX_HASH_BYTES - 1024**2)
    started = time.monotonic()
    assert main(args) == 0
    assert "(0 from cache, 1 ran)" in capsys.readouterr().err
    assert main(args) == 0  # still small enough to have an entry
    assert "(1 from cache, 0 ran)" in capsys.readouterr().err
    assert time.monotonic() - started < 60

    with open(root / "weights.bin", "wb") as fh:
        fh.truncate(2 * 1024**4)
    for _ in range(2):
        assert main(args) == 0
        out, err = capsys.readouterr()
        assert json.loads(out)["findings"] == []
        assert "(0 from cache, 1 ran)" in err
        assert "could not be stored for the next run, first: demo: the task holds more than" in err


# --- an entry belongs to exactly the task that was run -----------------------------------------


def test_a_task_yaml_edited_after_loading_does_not_get_the_old_result(tmp_path: Path) -> None:
    """The checks ran the parsed task, and the result was stored under the edited file."""
    cache = ResultCache(tmp_path / "cache")
    loaded_before = _task(tmp_path)
    config = loaded_before.root / "task.yaml"
    config.write_text(config.read_text().replace("timeout_s: 30", "timeout_s: 31"))
    loaded_after = _task(tmp_path)
    assert (loaded_before.timeout_s, loaded_after.timeout_s) == (30, 31)
    _audit(loaded_before, cache, _runner())
    runner = _runner()
    _audit(loaded_after, cache, runner)
    assert [spec.timeout_s for spec in runner.specs] == [31, 31]


def test_every_parsed_field_is_part_of_the_key_except_the_location(tmp_path: Path) -> None:
    task = _task(tmp_path)
    ctx = CheckContext(runner=_runner(), seed=0, budget=Budget.SMOKE)

    def key(one: Task) -> str:
        return cache_key(one, [C001GoldSanity()], ctx, environment=FINGERPRINT)

    changed: dict[str, object] = {
        "id": "other",
        "language": "other",
        "image": "other",
        "statement": Path("other"),
        "starter": Path("other"),
        "tests": Path("other"),
        "verifier": ("other",),
        "timeout_s": 7,
        "gold": Path("other"),
        "candidates": (),
    }
    assert {f.name for f in fields(Task)} == set(changed) | {"root"}
    if not task.candidates:
        del changed["candidates"]
    keys = {name: key(replace(task, **{name: value})) for name, value in changed.items()}  # type: ignore[arg-type]
    assert len({key(task), *keys.values()}) == len(keys) + 1

    moved = tmp_path / "elsewhere" / "plain-add"
    shutil.copytree(task.root, moved)
    assert key(load_task(moved)) == key(task)


def test_files_that_change_while_the_checks_run_are_not_stored(tmp_path: Path) -> None:
    task, cache = _task(tmp_path), ResultCache(tmp_path / "cache")
    gold = task.root / "gold" / "solution.py"
    good = gold.read_text()

    def edit_between_the_runs(spec: RunSpec, index: int) -> RunResult:
        if index == 0:
            gold.write_text("def add(a, b):\n    return 0\n")
        return result(1 if len(spec.layers) == 2 else 0)

    report = _audit(task, cache, _runner(edit_between_the_runs))
    assert report.task_ids == ("plain-add",)
    assert cache.not_stored == ["plain-add: its files changed during the audit"]
    gold.write_text(good)
    runner = _runner()
    _audit(task, cache, runner)
    assert len(runner.specs) == 2


def test_a_task_deleted_during_the_audit_keeps_its_result(tmp_path: Path) -> None:
    task, cache = _task(tmp_path), ResultCache(tmp_path / "cache")

    def delete_at_the_end(spec: RunSpec, index: int) -> RunResult:
        if index == 1:
            shutil.rmtree(task.root)
        return result(1 if len(spec.layers) == 2 else 0)

    assert _audit(task, cache, _runner(delete_at_the_end)).task_ids == ("plain-add",)
    assert len(cache.not_stored) == 1
    assert list(cache.root.rglob("*.json")) == []


# --- where it lives ----------------------------------------------------------------------------


def test_no_home_directory_is_a_typed_error(monkeypatch: pytest.MonkeyPatch) -> None:
    """A container with an arbitrary uid has neither HOME nor a password database entry."""
    monkeypatch.delenv("XDG_CACHE_HOME", raising=False)
    monkeypatch.delenv("HOME", raising=False)
    monkeypatch.setattr(os, "getuid", lambda: 4_000_000)
    with pytest.raises(CacheError, match="no default cache directory"):
        default_cache_dir()
