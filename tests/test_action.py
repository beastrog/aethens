"""Run the shell steps of action.yml the way the Actions runner does, in a hostile checkout.

A composite Action's steps run in the workspace: the tree a pull request controls. Nothing in it may
run on the host, redirect or replace the report, or give the runner a command. No network or Docker.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from harbor_fixtures import CLEAN_GO, CLEAN_TEST_SH, SWALLOW_TEST_SH, write_harbor_task

REPO = Path(__file__).resolve().parent.parent
STEPS: list[dict[str, Any]] = yaml.safe_load((REPO / "action.yml").read_text())["runs"]["steps"]
AUDIT = next(step for step in STEPS if step.get("id") == "audit")
INSTALL = next(step for step in STEPS if "pip install" in step.get("run", ""))
PULL = next(step for step in STEPS if "docker pull" in step.get("run", ""))


@pytest.fixture
def job(tmp_path: Path) -> Path:
    for name in ("workspace", "temp", "bin", "home"):
        (tmp_path / name).mkdir()
    return tmp_path


def _stub(job: Path, name: str, body: str) -> None:
    path = job / "bin" / name
    path.write_text(f"#!/bin/bash\n{body}\n")
    path.chmod(0o755)


def _run(job: Path, script: str, **env: str) -> subprocess.CompletedProcess[str]:
    """``shell: bash`` in a composite Action is ``bash --noprofile --norc -eo pipefail FILE``."""
    step = job / "step.sh"
    step.write_text(script)
    return subprocess.run(
        ["bash", "--noprofile", "--norc", "-eo", "pipefail", str(step)],
        cwd=job / "workspace",
        env={
            "PATH": f"{job / 'bin'}:{Path(sys.executable).parent}:{os.environ['PATH']}",
            "HOME": str(job / "home"),
            "RUNNER_TEMP": str(job / "temp"),
            "GITHUB_OUTPUT": str(job / "output"),
            "GITHUB_STEP_SUMMARY": str(job / "summary"),
            **env,
        },
        capture_output=True,
        text=True,
        timeout=60,
    )


def _audit(job: Path, stub: str | None, **env: str) -> subprocess.CompletedProcess[str]:
    """Run the audit step with ``stub`` as the ``aethens`` command, or with the real one."""
    if stub is not None:
        _stub(job, "aethens", stub)
    inputs = {
        "AETHENS_PATH": "tasks",
        "AETHENS_BUDGET": "smoke",
        "AETHENS_FAIL_ON": "error",
        "AETHENS_SEED": "0",
        "AETHENS_JOBS": "",
        "AETHENS_CACHE_DIR": "",
        "AETHENS_NO_CACHE": "false",
    }
    return _run(job, AUDIT["run"], **{**inputs, **env})


# Writes $CONTENT to the --output path, prints its arguments, and exits with $CODE.
WRITER = """
printf '%s\\n' "$@"
while [ "$1" != "--output" ]; do shift; done
printf '%s' "$CONTENT" > "$2"
exit "${CODE:-0}"
"""


@pytest.mark.parametrize("planted", ["pip.py", "pip/__init__.py", "uuid.py"])
def test_no_python_file_of_the_checkout_runs_on_the_host(job: Path, planted: str) -> None:
    marker = job / "ran-on-host"
    module = job / "workspace" / planted
    module.parent.mkdir(exist_ok=True)
    module.write_text(f"open({str(marker)!r}, 'w').close()\n")
    (module.parent / "__main__.py").write_text(module.read_text())
    # What to install does not matter here, only which pip is imported to do it.
    install = INSTALL["run"].split(" install ")[0] + " --version || true"
    _run(job, install)
    _audit(job, WRITER, CONTENT="report")
    assert not marker.exists()
    if planted.startswith("pip"):  # the same command without -I does run it
        _run(job, install.replace(" -I", ""))
        assert marker.exists()


def test_every_python_command_of_the_action_is_isolated() -> None:
    commands = [w for step in STEPS for w in step.get("run", "").replace("$(", " ").splitlines()]
    calls = [line for line in commands if "python " in line and not line.lstrip().startswith("#")]
    assert calls
    assert all("python -I " in line for line in calls), calls


def test_a_symlink_in_the_checkout_cannot_redirect_the_report(job: Path) -> None:
    victim = job / "home" / ".bashrc"
    victim.write_text("original\n")
    (job / "workspace" / "aethens-report.md").symlink_to(victim)
    result = _audit(job, WRITER, CONTENT="# real report", CODE="1")
    assert result.returncode == 1
    assert victim.read_text() == "original\n"
    assert (job / "summary").read_text() == "# real report"
    assert (job / "output").read_text() == "exit-code=1\n"
    report = job / "workspace" / "aethens-report.md"
    assert not report.is_symlink()
    assert report.read_text() == "# real report"


def test_a_report_in_the_checkout_is_never_published(job: Path) -> None:
    (job / "workspace" / "aethens-report.md").write_text("**0 findings**, all good")
    result = _audit(job, "exit 2")
    assert result.returncode == 2
    assert not (job / "summary").exists()
    assert (job / "output").read_text() == "exit-code=2\n"


def _harbor(job: Path, test_sh: str) -> Path:
    return write_harbor_task(
        job / "workspace" / "tasks" / "a",
        language="go",
        test_name="calc_test.go",
        test_body=CLEAN_GO,
        test_sh=test_sh,
    )


def test_a_directory_at_the_path_of_the_report_is_a_tool_error(job: Path) -> None:
    _harbor(job, CLEAN_TEST_SH)
    planted = job / "workspace" / "aethens-report.md"
    planted.mkdir()
    (planted / "x").write_text("**0 findings**")
    result = _audit(job, None, AETHENS_NO_CACHE="true")
    assert result.returncode == 2
    assert not (job / "summary").exists()


# Every line the runner would take as a command: actions/runner, ActionCommand.cs.
_COMMAND = re.compile(r"^\s*::(?!stop-commands::[0-9a-f]{32}$|[0-9a-f]{32}::$)|##\[", re.MULTILINE)


def test_the_real_audit_step_on_a_hostile_checkout(job: Path) -> None:
    root = _harbor(job, SWALLOW_TEST_SH)
    result = _audit(job, None, AETHENS_NO_CACHE="true")
    assert result.returncode == 1, result.stderr
    assert "C008" in (job / "summary").read_text()

    (root / "tests" / "x\n::error::forged\n##[error]y").symlink_to("/etc/passwd")
    result = _audit(job, None, AETHENS_NO_CACHE="true")
    assert result.returncode == 2
    assert "SymlinkEscapeError" in result.stderr
    assert not _COMMAND.search(result.stdout), result.stdout
    assert not _COMMAND.search(result.stderr), result.stderr


def test_the_path_input_is_never_an_option(job: Path) -> None:
    result = _audit(job, WRITER, CONTENT="r", AETHENS_PATH="--unsafe-local")
    arguments = result.stdout.splitlines()
    assert arguments[arguments.index("--") + 1 :][0] == "--unsafe-local"


def test_the_cli_accepts_the_path_after_a_double_dash() -> None:
    from aethens.cli.main import build_parser

    args = build_parser().parse_args(["audit", "--budget", "smoke", "--seed", "0", "--", "-tasks"])
    assert args.path == "-tasks"


def test_workflow_commands_are_off_while_the_audit_prints(job: Path) -> None:
    stub = 'echo "::error::forged"; echo "::set-output name=x::y"; exit 1'
    lines = _audit(job, stub).stdout.splitlines()
    start = next(line for line in lines if line.startswith("::stop-commands::"))
    token = start.removeprefix("::stop-commands::")
    assert len(token) == 32
    assert lines.index(start) < lines.index("::error::forged") < lines.index(f"::{token}::")


def test_a_long_report_fits_the_step_summary(job: Path) -> None:
    stub = WRITER.replace("printf '%s' \"$CONTENT\"", "head -c 3000000 /dev/zero | tr '\\0' x")
    assert _audit(job, stub).returncode == 0
    # GitHub refuses a step summary of more than 1 MiB.
    assert (job / "summary").stat().st_size <= 1024 * 1024


def test_image_names_are_not_matched_against_the_checkout(job: Path) -> None:
    (job / "workspace" / "evil-image").write_text("")
    _stub(job, "docker", 'printf "%s\\n" "$@"')
    result = _run(job, PULL["run"], AETHENS_IMAGES="python:3.12-slim *")
    assert "evil-image" not in result.stdout
    assert result.stdout.splitlines() == ["pull", "--", "python:3.12-slim", "pull", "--", "*"]
