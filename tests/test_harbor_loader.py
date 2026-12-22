"""Harbor directory loader: languages, safe reads, oversized-file skip."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from aethens.adapters import MAX_FILE_BYTES, load_task, load_tasks
from aethens.errors import MissingFileError, OversizedFileError, SymlinkEscapeError
from aethens.harbor.loader import is_harbor_task, load_harbor_task
from harbor_fixtures import CLEAN_GO, CLEAN_TEST_SH, write_harbor_task
from test_task_loader import make_task


def test_load_harbor_go_task(tmp_path: Path) -> None:
    root = write_harbor_task(
        tmp_path / "go-add",
        language="go",
        test_name="calc_test.go",
        test_body=CLEAN_GO,
        test_sh=CLEAN_TEST_SH,
        extra_files={"tests/go.mod": "module calc\n\ngo 1.22\n"},
    )
    loaded = load_harbor_task(root)
    assert loaded.language == "go"
    assert loaded.task.language == "go"
    assert loaded.task.verifier == ("bash", "tests/test.sh")
    assert any(path.endswith("calc_test.go") for path in loaded.verifier_files)
    assert is_harbor_task(root)


def test_language_from_files_when_metadata_missing(tmp_path: Path) -> None:
    root = write_harbor_task(
        tmp_path / "rs-add",
        language="rust",
        test_name="lib.rs",
        test_body="#[cfg(test)]\nmod tests { #[test] fn t() { assert!(true); } }\n",
        test_sh="#!/bin/bash\ncargo test\necho 1 > /logs/verifier/reward.txt\n",
        extra_files={"tests/Cargo.toml": '[package]\nname = "calc"\nversion = "0.1.0"\n'},
    )
    text = (root / "task.toml").read_text(encoding="utf-8").replace('language = "rust"\n', "")
    (root / "task.toml").write_text(text, encoding="utf-8")
    loaded = load_harbor_task(root)
    assert loaded.language == "rust"


def test_load_tasks_discovers_harbor_directory(tmp_path: Path) -> None:
    write_harbor_task(
        tmp_path / "go-add",
        language="go",
        test_name="calc_test.go",
        test_body=CLEAN_GO,
        test_sh=CLEAN_TEST_SH,
    )
    tasks = load_tasks(tmp_path)
    assert len(tasks) == 1
    assert tasks[0].language == "go"
    assert (tasks[0].root / "task.toml").is_file()


def test_oversized_binary_is_skipped_not_fatal(tmp_path: Path) -> None:
    root = write_harbor_task(
        tmp_path / "go-add",
        language="go",
        test_name="calc_test.go",
        test_body=CLEAN_GO,
        test_sh=CLEAN_TEST_SH,
    )
    blob = root / "environment" / "fixture.bin"
    blob.write_bytes(b"\x00" * (MAX_FILE_BYTES + 1))
    loaded = load_harbor_task(root)
    assert loaded.task.id
    assert any(item.path == "environment/fixture.bin" for item in loaded.skipped_files)
    assert all("fixture.bin" not in path for path in loaded.verifier_files)


def test_max_file_bytes_override_reads_larger_verifier(tmp_path: Path) -> None:
    root = write_harbor_task(
        tmp_path / "go-add",
        language="go",
        test_name="calc_test.go",
        test_body=CLEAN_GO,
        test_sh=CLEAN_TEST_SH,
    )
    big = root / "tests" / "extra_test.go"
    big.write_text(
        'package calc\nimport "testing"\nfunc TestZ(t *testing.T) { t.Fatal("x") }\n',
        encoding="utf-8",
    )
    with open(big, "ab") as fh:
        fh.write(b"\n// " + b"x" * (MAX_FILE_BYTES + 10))
    skipped = load_harbor_task(root, max_file_bytes=MAX_FILE_BYTES)
    assert any(item.path == "tests/extra_test.go" for item in skipped.skipped_files)
    loaded = load_harbor_task(root, max_file_bytes=MAX_FILE_BYTES * 2)
    assert "tests/extra_test.go" in loaded.verifier_files
    assert not any(item.path == "tests/extra_test.go" for item in loaded.skipped_files)


def test_v1_loader_still_rejects_oversized_by_default(tmp_path: Path) -> None:
    root = make_task(tmp_path / "t1")
    with open(root / "tests" / "big.bin", "wb") as fh:
        fh.truncate(MAX_FILE_BYTES + 1)
    with pytest.raises(OversizedFileError):
        load_task(root)


def test_v1_loader_max_file_bytes_override(tmp_path: Path) -> None:
    root = make_task(tmp_path / "t1")
    with open(root / "gold" / "blob.bin", "wb") as fh:
        fh.truncate(MAX_FILE_BYTES + 1)
    task = load_task(root, max_file_bytes=MAX_FILE_BYTES + 2)
    assert task.id == "t1"


def test_harbor_symlink_escape_rejected(tmp_path: Path) -> None:
    root = write_harbor_task(
        tmp_path / "go-add",
        language="go",
        test_name="calc_test.go",
        test_body=CLEAN_GO,
        test_sh=CLEAN_TEST_SH,
    )
    outside = tmp_path / "secret.txt"
    outside.write_text("nope\n", encoding="utf-8")
    os.symlink(outside, root / "tests" / "escape.txt")
    with pytest.raises(SymlinkEscapeError):
        load_harbor_task(root)


def test_missing_test_sh_fails_loudly(tmp_path: Path) -> None:
    root = tmp_path / "broken"
    root.mkdir()
    (root / "task.toml").write_text('[task]\nname = "x"\n', encoding="utf-8")
    (root / "instruction.md").write_text("x\n", encoding="utf-8")
    with pytest.raises(MissingFileError):
        load_harbor_task(root)
