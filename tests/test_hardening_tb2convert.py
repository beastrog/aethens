"""Benchmark checkouts are untrusted input too.

``convert-tb2`` copies a task's files into a new directory that people share, and keeps what docker
prints. The Harbor scan reads the same files. A fake docker command, no network.
"""

from __future__ import annotations

import subprocess
import time
from pathlib import Path
from typing import Any

import pytest

from aethens import tb2convert
from aethens.errors import ImporterError
from aethens.importers.harbor import scan_harbor_task

# --- convert-tb2

FAKE_DOCKER = """#!/usr/bin/env python3
import io, os, sys, tarfile
args = sys.argv[1:]
if args[:2] == ["image", "inspect"]:
    answers = {"RepoDigests": "x@sha256:" + "0" * 64, "WorkingDir": "/app"}
    print(next((a for key, a in answers.items() if key in " ".join(args)), ""))
elif args[0] == "cp" and args[-1] == "-":
    for _ in range(int(os.environ.get("FAKE_FLOOD_MIB", "0"))):
        sys.stdout.buffer.write(bytes(2**20))
    with tarfile.open(fileobj=sys.stdout.buffer, mode="w|") as tar:
        info = tarfile.TarInfo("app/a.txt")
        info.size = 1
        tar.addfile(info, io.BytesIO(b"x"))
elif args[0] == "exec" and "solve.sh" in args[-1]:
    sys.stderr.write("e" * int(os.environ.get("FAKE_STDERR", "0")))
elif args[0] == "exec" and args[-2] == "cat":
    print(1)
"""


@pytest.fixture
def checkout(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "bin").mkdir()
    (tmp_path / "bin" / "docker").write_text(FAKE_DOCKER)
    (tmp_path / "bin" / "docker").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:/usr/local/bin:/usr/bin:/bin")
    task = tmp_path / "tb2" / "a-task"
    for name, text in {
        "task.toml": '[environment]\ndocker_image = "x/y:1"\n',
        "instruction.md": "x\n",
        "solution/solve.sh": "true\n",
        "tests/test.sh": "uvx -p 3.13 -w pytest==8.4.1 pytest /tests/test_outputs.py\n",
        "tests/test_outputs.py": "def test_a():\n    assert True\n",
    }.items():
        (task / name).parent.mkdir(parents=True, exist_ok=True)
        (task / name).write_text(text)
    return tmp_path / "tb2"


def _convert(checkout: Path) -> dict[str, Any]:
    [row] = tb2convert.convert_tree(checkout, checkout.parent / "out").values()
    return dict(row)


def test_an_ordinary_task_is_converted(checkout: Path) -> None:
    row = _convert(checkout)
    assert row["status"] == "converted", row
    assert row["oracle_reward"] == "1"


@pytest.mark.parametrize("name", ["tests/notes.txt", "tests/test.sh", "task.toml"])
def test_a_link_out_of_the_checkout_is_neither_copied_nor_quoted(checkout: Path, name: str) -> None:
    # The log is part of what people share. It used to quote the first line of such a test.sh.
    secret = checkout.parent / "id_rsa"
    secret.write_text("not a real key")
    link = checkout / "a-task" / name
    link.unlink(missing_ok=True)
    link.symlink_to(secret)
    row = _convert(checkout)
    assert row["status"] == "error"
    assert "SymlinkEscapeError" in row["reason"]
    out = checkout.parent / "out"
    assert [path.name for path in out.rglob("*")] == ["conversion.json"]
    assert "not a real key" not in (out / "conversion.json").read_text()


@pytest.mark.parametrize("name", ["task.toml", "tests/test.sh"])
def test_a_file_that_only_claims_a_size_is_not_read(checkout: Path, name: str) -> None:
    with open(checkout / "a-task" / name, "ab") as fh:
        fh.truncate(8 * 1024**3)  # sparse: reading it whole needs 8 GB of memory
    row = _convert(checkout)
    assert row["status"] == "error"
    assert "is larger than" in row["reason"]


def test_a_huge_copy_out_of_a_container_is_stopped(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tb2convert, "MAX_TAR_BYTES", 4 * 2**20)
    monkeypatch.setenv("FAKE_FLOOD_MIB", "2000")
    started = time.monotonic()
    row = _convert(checkout)
    assert row == {"status": "skipped", "reason": "/app copy is over the 4 MiB stream cap"}
    assert time.monotonic() - started < 30


def test_only_the_end_of_other_output_is_kept(
    checkout: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(tb2convert, "_OUTPUT_BYTES", 1000)
    monkeypatch.setenv("FAKE_STDERR", "5000000")
    done = tb2convert.Docker([]).run(["exec", "c", "bash", "/solution/solve.sh"])
    assert len(done.stderr) == 1000


def test_a_command_that_hangs_is_stopped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    (tmp_path / "docker").write_text("#!/bin/sh\nexec sleep 300\n")
    (tmp_path / "docker").chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")
    started = time.monotonic()
    with pytest.raises(subprocess.TimeoutExpired):
        tb2convert.Docker([]).run(["version"], timeout=0.5)
    assert time.monotonic() - started < 20


# --- the static scan of a Harbor task


@pytest.mark.parametrize(
    "toml",
    [
        "[environment]\ngpus = 'two'\n",
        "[environment]\ngpus = inf\n",
        "x = \n",
        "#" + "x" * 300_000 + "\n",
    ],
)
def test_the_harbor_scan_reports_bad_metadata(checkout: Path, toml: str) -> None:
    (checkout / "a-task" / "task.toml").write_text(toml)
    with pytest.raises(ImporterError):
        scan_harbor_task(checkout / "a-task")


def test_the_harbor_scan_reads_scripts_that_are_not_utf8(checkout: Path) -> None:
    (checkout / "a-task" / "tests" / "test.sh").write_bytes(b"# caf\xe9\ncurl x\n")
    assert scan_harbor_task(checkout / "a-task").tests_need_network
