"""Destinations are checked before the audit, and every failure keeps its documented exit code."""

from __future__ import annotations

import importlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parent.parent
AUDIT = ("audit", str(REPO / "examples" / "add-two"), "--check", "C001", "--budget", "smoke")
LOCAL = (*AUDIT, "--unsafe-local", "--no-cache")

needs_dev_full = pytest.mark.skipif(not os.path.exists("/dev/full"), reason="Linux only")
not_as_root = pytest.mark.skipif(os.geteuid() == 0, reason="root can write anywhere")


def _run(*args: str, **kwargs: Any) -> subprocess.CompletedProcess[Any]:
    options: dict[str, Any] = {"stdout": subprocess.PIPE, "stderr": subprocess.PIPE} | kwargs
    return subprocess.run([sys.executable, "-m", "aethens", *args], timeout=120, **options)


def _read_only(tmp_path: Path) -> Path:
    folder = tmp_path / "read-only"
    folder.mkdir()
    folder.chmod(0o555)
    return folder


@pytest.fixture
def no_audit(monkeypatch: pytest.MonkeyPatch) -> Any:
    cli = importlib.import_module("aethens.cli.main")

    def refuse(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("the audit started before the destination was checked")

    monkeypatch.setattr(cli, "load_tasks", refuse)
    monkeypatch.setattr(cli, "run_audit", refuse)
    return cli


@pytest.mark.parametrize("flag", ["--output", "--summary-out"])
@pytest.mark.parametrize(
    "where",
    ["below-a-file", pytest.param("read-only", marks=not_as_root)],
)
def test_a_destination_is_checked_before_the_audit(
    flag: str, where: str, tmp_path: Path, no_audit: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "file").write_text("keep")
    folder = tmp_path / "file" if where == "below-a-file" else _read_only(tmp_path)
    assert no_audit.main([*AUDIT, flag, str(folder / "new")]) == 2
    err = capsys.readouterr().err
    assert f"AuditConfigError: {flag} {folder / 'new'}: {folder} is" in err
    assert "Traceback" not in err and "task.yaml" not in err  # no hint about the task either
    assert (tmp_path / "file").read_text() == "keep"


def test_an_existing_target_of_the_wrong_kind_is_refused(
    tmp_path: Path, no_audit: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "file").write_text("keep")
    assert no_audit.main([*AUDIT, "--output", str(tmp_path)]) == 2
    assert "this is a directory" in capsys.readouterr().err
    assert no_audit.main([*AUDIT, "--summary-out", str(tmp_path / "file")]) == 2
    assert "is not a directory" in capsys.readouterr().err
    assert no_audit.main([*AUDIT, "--output", str(tmp_path / "missing" / "report.json")]) == 2
    assert f"{tmp_path / 'missing'} is not a directory" in capsys.readouterr().err
    assert not (tmp_path / "missing").exists()


@not_as_root
def test_an_existing_read_only_report_is_refused(
    tmp_path: Path, no_audit: Any, capsys: pytest.CaptureFixture[str]
) -> None:
    (tmp_path / "report.json").write_text("keep")
    (tmp_path / "report.json").chmod(0o444)
    assert no_audit.main([*AUDIT, "--output", str(tmp_path / "report.json")]) == 2
    assert "this file is not writable" in capsys.readouterr().err


def test_usable_destinations_still_work(tmp_path: Path) -> None:
    report, summary = tmp_path / "report.json", tmp_path / "a" / "b"
    done = _run(*LOCAL, "--output", str(report), "--summary-out", str(summary), cwd=tmp_path)
    assert (done.returncode, done.stdout) == (0, b""), done.stderr
    assert report.stat().st_size and (summary / "summary.json").is_file()
    done = _run(*LOCAL, "--output", "again.json", "--summary-out", "a", cwd=tmp_path)
    assert done.returncode == 0 and (tmp_path / "again.json").is_file(), done.stderr
    done = _run(*LOCAL, "--output", "/dev/stdout")
    assert done.returncode == 0 and done.stdout.startswith(b"{"), done.stderr


@needs_dev_full
def test_a_report_that_does_not_fit_on_the_disk_is_a_tool_error() -> None:
    """Python ended with exit code 120 here: it only notices when it flushes on exit."""
    with open("/dev/full", "wb") as full:
        done = _run(*LOCAL, stdout=full)
        assert done.returncode == 2
        assert b"aethens: error: cannot write to stdout" in done.stderr
        assert b"Traceback" not in done.stderr and b"ignored" not in done.stderr


def test_a_reader_that_goes_away_is_a_tool_error() -> None:
    read_end, write_end = os.pipe()
    os.close(read_end)
    try:
        done = _run(*LOCAL, stdout=write_end)
    finally:
        os.close(write_end)
    assert done.returncode == 2 and b"Broken pipe" in done.stderr


@needs_dev_full
def test_an_unwritable_stderr_changes_neither_the_report_nor_the_exit_code() -> None:
    with open("/dev/full", "wb") as full:
        done = _run(*LOCAL, stderr=full)
        assert done.returncode == 0 and done.stdout.startswith(b"{")
        assert _run("audit", str(REPO / "missing"), stderr=full).returncode == 2


@pytest.mark.parametrize("command", ["init", "probes", "import"])
@pytest.mark.parametrize("where", ["below-a-file", pytest.param("read-only", marks=not_as_root)])
def test_other_commands_name_an_unusable_destination(
    command: str, where: str, tmp_path: Path
) -> None:
    (tmp_path / "file").write_text("keep")
    folder = tmp_path / "file" if where == "below-a-file" else _read_only(tmp_path)
    (tmp_path / "empty.jsonl").write_text("")
    new = str(folder / "new")
    args = {
        "init": ("init", new),
        "probes": ("probes", str(REPO / "examples" / "add-two"), "--out", new),
        "import": ("import", "mbppplus", str(tmp_path / "empty.jsonl"), new),
    }[command]
    done = _run(*args)
    assert done.returncode == 2 and done.stdout == b""
    assert done.stderr.startswith(b"aethens: error: ") and done.stderr.count(b"\n") == 1


def test_messages_cannot_send_escape_sequences_to_the_terminal(tmp_path: Path) -> None:
    name = b"\x1b]0;title\x07\x1b[2J\xff"
    done = _run("audit", os.fsdecode(os.fsencode(tmp_path) + b"/" + name))
    assert done.returncode == 2
    assert b"\x1b" not in done.stderr and b"\x07" not in done.stderr
    assert rb"\x1b]0;title\x07\x1b[2J\udcff" in done.stderr


def test_a_file_name_cannot_forge_a_message_or_a_workflow_command(tmp_path: Path) -> None:
    """The Actions runner obeys "::command" at the start of any line of the job log."""
    shutil.copytree(REPO / "examples" / "add-two", tmp_path / "t")
    name = "x\naethens: 0 findings\n::error::forged\n \t::add-mask::a\n##[error]b"
    (tmp_path / "t" / "tests" / name).symlink_to("/etc/passwd")
    done = _run("audit", str(tmp_path / "t"))
    assert done.returncode == 2 and done.stdout == b""
    first, *more = done.stderr.decode().splitlines()
    assert first.startswith("aethens: error: SymlinkEscapeError: ")
    assert all(line.startswith("  | ") for line in more)
    assert not re.search(r"^\s*::|##\[", done.stderr.decode(), re.MULTILINE)


def test_the_traceback_of_a_crash_cannot_forge_a_message(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cli = importlib.import_module("aethens.cli.main")

    def crash(*_args: object, **_kwargs: object) -> None:
        raise ZeroDivisionError("x\n::error::forged\naethens: 0 findings")

    monkeypatch.setattr(cli, "load_tasks", crash)
    assert cli.main(["audit", "x"]) == 2
    lines = capsys.readouterr().err.splitlines()
    assert lines[0] == "Traceback (most recent call last):"
    own = [line for line in lines if line.startswith("aethens: ")]
    assert own == ["aethens: internal error: ZeroDivisionError: x"]
    assert not any(line.lstrip().startswith("::") for line in lines)


def test_warnings_about_the_source_of_a_task_stay_out_of_the_log(tmp_path: Path) -> None:
    """Python 3.12 and later print one for each line with an escape such as "\\d" in a string."""
    shutil.copytree(REPO / "examples" / "add-two", tmp_path / "t")
    with open(tmp_path / "t" / "gold" / "solution.py", "a", encoding="utf-8") as fh:
        fh.writelines(f'X{n} = "\\d"\n' for n in range(200))
    args = ["--check", "C004", "--budget", "smoke", "--unsafe-local", "--no-cache"]
    done = _run("audit", str(tmp_path / "t"), *args)
    assert done.returncode == 0, done.stderr
    assert b"SyntaxWarning" not in done.stderr


def test_a_terminal_encoding_without_the_character_does_not_lose_the_report() -> None:
    done = _run(*LOCAL, "--format", "markdown", env=os.environ | {"PYTHONIOENCODING": "ascii"})
    assert done.returncode == 0, done.stderr
    assert rb"\xb7 Budget: `smoke`" in done.stdout


def test_init_prints_a_next_command_that_works_as_it_is(tmp_path: Path) -> None:
    done = _run("init", "my task; echo", cwd=tmp_path)
    assert done.returncode == 0
    assert b"aethens audit 'my task; echo' --budget smoke" in done.stdout
