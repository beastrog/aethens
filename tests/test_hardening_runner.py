"""A run either has a trustworthy verdict or it is a tool error; infrastructure is never a verdict.

The docker CLI is a small script here, so every failure of the daemon or the client is exact.
"""

from __future__ import annotations

import json
import stat
import subprocess
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest

from aethens.errors import ContainerStartError, RunnerError
from aethens.runner import DockerRunner, LocalRunner, RunSpec
from aethens.runner import docker as docker_mod
from aethens.runner.base import run_quiet
from aethens.runner.docker import LEDGER

STARTED = "2026-12-22T10:00:00.000000000Z"
NEVER = "0001-01-01T00:00:00Z"


def _state(status: str, code: int = 0, started: str = STARTED) -> str:
    finished = "2026-12-22T10:00:00.100000000Z" if status == "exited" else NEVER
    fields = {"Status": status, "ExitCode": code, "StartedAt": started, "FinishedAt": finished}
    return json.dumps(fields)


@pytest.fixture(autouse=True)
def _fresh_ledger(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    monkeypatch.setattr(docker_mod, "POLL_S", 0.05)
    monkeypatch.setattr(docker_mod, "STARTUP_GRACE_S", 1.0)
    LEDGER.reset()
    yield
    LEDGER.reset()


class FakeDocker:
    """``docker`` as a shell script. ``run`` and ``inspect`` are the interesting parts."""

    def __init__(self, tmp_path: Path) -> None:
        self.runs = tmp_path / "runs"
        self.runs.mkdir()
        self.script = tmp_path / "docker"
        self.src = tmp_path / "src"
        self.src.mkdir()

    def runner(self, *, run: str, inspect: str, kill: str = "exit 0") -> DockerRunner:
        self.script.write_text(
            "#!/bin/bash\n"
            f"cd {self.src.parent}\n"
            'case "$1" in\n'
            "version) echo 29.0 ;;\n"
            f"run) {run} ;;\n"
            f"inspect) {inspect} ;;\n"
            f"kill) {kill} ;;\n"
            "rm) exit 0 ;;\n"
            "esac\n"
        )
        self.script.chmod(0o755)
        return DockerRunner(str(self.script), tmp_root=self.runs)

    def spec(self, timeout_s: float = 5.0) -> RunSpec:
        return RunSpec(
            "python:3.12-slim", ("python", "-c", "1"), ((self.src, Path(".")),), timeout_s
        )


@pytest.fixture
def fake(tmp_path: Path) -> FakeDocker:
    return FakeDocker(tmp_path)


ABSENT = "echo 'Error: No such object: x' >&2; exit 1"


# --- no verdict without a run ------------------------------------------------------------------


def test_a_container_that_was_never_created_is_not_a_timeout(fake: FakeDocker) -> None:
    """A stalled ``docker run`` was reported as a gold solution that timed out."""
    runner = fake.runner(run="exec sleep 30", inspect=ABSENT, kill="pkill -P $PPID sleep")
    with pytest.raises(ContainerStartError, match="did not start"):
        runner.run(fake.spec(0.2))
    assert list(fake.runs.iterdir()) == []


@pytest.mark.parametrize(
    ("run", "state", "problem"),
    [
        ("kill -9 $$", _state("running"), "still running"),
        ("kill -9 $$", _state("exited", 0), "own exit code is 0"),
        ("echo 'error waiting for container' >&2; exit 125", _state("running"), "still running"),
        ("exit 1", _state("exited", 0), "own exit code is 0"),
        ("exit 0", _state("exited", 1), "own exit code is 1"),
        ("exit 0", _state("paused"), "still paused"),
    ],
)
def test_the_docker_cli_ending_is_not_a_verdict_by_itself(
    fake: FakeDocker, run: str, state: str, problem: str
) -> None:
    """A docker CLI killed by the OOM killer came back as "exit code -9" of the verifier."""
    runner = fake.runner(run=run, inspect=f"echo '{state}'")
    with pytest.raises(RunnerError, match=problem):
        runner.run(fake.spec())


@pytest.mark.parametrize("code", [0, 1, 5, 125, 126, 127, 137, 255])
def test_an_exit_code_the_container_confirms_is_the_verdict(fake: FakeDocker, code: int) -> None:
    """Also 125: a verifier may exit 125 itself, and that stays a verifier failure (OD12)."""
    runner = fake.runner(run=f"exit {code}", inspect=f"echo '{_state('exited', code)}'")
    assert runner.run(fake.spec()).exit_code == code


def test_a_daemon_that_records_the_exit_late_gets_a_second_look(fake: FakeDocker) -> None:
    late = (
        f"if [ -e seen ]; then echo '{_state('exited', 3)}'; "
        f"else touch seen; echo '{_state('running')}'; fi"
    )
    assert fake.runner(run="exit 3", inspect=late).run(fake.spec()).exit_code == 3


def test_teardown_after_the_container_stops_is_not_verifier_time(fake: FakeDocker) -> None:
    """``docker run`` can return after timeout_s even when the verifier already exited.

    Polling must keep looking after the first ``running`` sighting; otherwise teardown counts
    as in-container time and a fast run is reported as a timeout.
    """
    inspect = (
        "n=$(cat n 2>/dev/null || echo 0); n=$((n+1)); echo $n > n; "
        f"if [ \"$n\" -le 2 ]; then echo '{_state('running')}'; "
        f"else echo '{_state('exited', 0)}'; fi"
    )
    runner = fake.runner(run="sleep 0.4; exit 0", inspect=inspect)
    ran = runner.run(fake.spec(0.25))
    assert ran.passed and not ran.timed_out and ran.exit_code == 0


def test_a_verifier_that_finished_is_not_timed_out_by_a_hanging_client(fake: FakeDocker) -> None:
    runner = fake.runner(
        run="exec sleep 30",
        inspect=f"echo '{_state('exited', 0)}'",
        kill="pkill -P $PPID sleep",
    )
    with pytest.raises(RunnerError, match="did not return"):
        runner.run(fake.spec(0.2))


# --- a broken docker CLI -----------------------------------------------------------------------


@pytest.mark.parametrize("answer", ["not json", "[" * 100_000, ""])
def test_an_unreadable_inspect_answer_is_a_runner_error(fake: FakeDocker, answer: str) -> None:
    (fake.src.parent / "answer").write_text(answer)
    with pytest.raises(RunnerError, match="docker inspect") as caught:
        fake.runner(run="exit 0", inspect="cat answer").run(fake.spec())
    assert len(str(caught.value)) < 1000


def test_a_docker_kill_that_hangs_does_not_hide_the_timeout(
    fake: FakeDocker, monkeypatch: pytest.MonkeyPatch
) -> None:
    def quiet(argv: list[str], timeout: float = 60.0) -> subprocess.CompletedProcess[str]:
        if argv[1] == "kill":
            subprocess.run(["pkill", "-f", f"^sleep {marker}$"], check=False)
            raise subprocess.TimeoutExpired(argv, timeout)
        return run_quiet(argv, timeout)

    marker = "31.4159"
    monkeypatch.setattr(docker_mod, "run_quiet", quiet)
    runner = fake.runner(run=f"exec sleep {marker}", inspect=f"echo '{_state('running')}'")
    ran = runner.run(fake.spec(0.2))
    assert ran.timed_out and ran.exit_code is None


def test_a_docker_cli_that_disappears_is_a_typed_error_and_the_copy_is_deleted(
    fake: FakeDocker,
) -> None:
    runner = fake.runner(run=f"rm {fake.script}; exit 0", inspect="exit 1")
    with pytest.raises(RunnerError, match="could not run"):
        runner.run(fake.spec())
    assert list(fake.runs.iterdir()) == []
    _started, unconfirmed = LEDGER.snapshot()
    assert len(unconfirmed) == 1  # nobody could check that the container is gone


# --- a root host user --------------------------------------------------------------------------


def test_opening_the_copy_to_nobody_keeps_execute_bits(tmp_path: Path) -> None:
    """As root every file became 0666, so a ``./run.sh`` verifier failed with exit 126.

    The container's user does not own the files, so a bit that only the owner has is not enough:
    with mode 0744 the container did not start.
    """
    (tmp_path / "bin").mkdir(mode=0o700)
    for name, mode in (("bin/run.sh", 0o755), ("data.txt", 0o600), ("bin/tool", 0o500)):
        (tmp_path / name).write_text("")
        (tmp_path / name).chmod(mode)
    docker_mod._open_up(tmp_path)
    modes = {
        path.relative_to(tmp_path).as_posix(): oct(stat.S_IMODE(path.stat().st_mode))
        for path in (tmp_path / "bin", *(p for p in tmp_path.rglob("*") if p.is_file()))
    }
    assert modes == {
        "bin": "0o777",
        "bin/run.sh": "0o777",
        "bin/tool": "0o777",
        "data.txt": "0o666",
    }


# --- local mode --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("command", "problem"),
    [
        ("no-such-program-aethens", "No such file"),
        ("./data.txt", "Permission denied"),
        ("./missing.sh", "No such file"),
    ],
)
def test_a_command_that_cannot_start_is_not_a_failing_verifier(
    tmp_path: Path, command: str, problem: str
) -> None:
    """Without ``python`` on PATH, local mode reported a confirmed "gold fails its verifier"."""
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "data.txt").write_text("not a program")
    (tmp_path / "runs").mkdir()
    runner = LocalRunner(allow_unsafe_local=True, tmp_root=tmp_path / "runs")
    spec = RunSpec("python:3.12-slim", (command, "x"), ((tmp_path / "src", Path(".")),), 20)
    with pytest.raises(RunnerError, match=rf"cannot run .*{command[2:]}.*{problem}"):
        runner.run(spec)
    assert list((tmp_path / "runs").iterdir()) == []


@pytest.mark.parametrize("code", [0, 1, 126, 127])
def test_a_local_verifier_that_starts_keeps_its_exit_code(tmp_path: Path, code: int) -> None:
    (tmp_path / "src").mkdir()
    # The verifier must not see the pipe that reports a failed start.
    probe = (
        "import os, sys\n"
        "extra = []\n"
        "for fd in range(3, 64):\n"
        "    try:\n"
        "        os.fstat(fd)\n"
        "        extra.append(fd)\n"
        "    except OSError:\n"
        "        pass\n"
        f"print('extra', extra); sys.exit({code})\n"
    )
    (tmp_path / "src" / "v.py").write_text(probe)
    runner = LocalRunner(allow_unsafe_local=True)
    layers = ((tmp_path / "src", Path(".")),)
    ran = runner.run(RunSpec("python:3.12-slim", (sys.executable, "v.py"), layers, 20))
    assert ran.exit_code == code and "extra []" in ran.stdout_tail, ran.stderr_tail
