"""Local runner: NO isolation from the host. Only with an explicit opt-in (``--unsafe-local``).

What it does do: a disposable copy of the task, a scrubbed environment (PATH, a temporary HOME,
and the run's own variables; nothing else is inherited), a new process group that is killed with
SIGKILL on timeout, and rlimits on address space and file size where the OS supports them. A
command that cannot be started is a ``RunnerError``, as in Docker mode, never a failed verifier.
"""

from __future__ import annotations

import contextlib
import os
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from aethens._signals import hold_signals
from aethens.errors import RunnerError, UnsafeLocalNotAllowedError
from aethens.runner.base import (
    CANCEL_POLL_S,
    RunResult,
    RunSpec,
    TailPump,
    raise_if_cancelled,
    validate_env,
)
from aethens.runner.docker import LEDGER
from aethens.runner.workdir import build_workdir, remove_tree

_FSIZE_BYTES = 256 * 1024 * 1024
_LIMITER = Path(__file__).resolve().with_name("_limiter.py")


class LocalRunner:
    mode = "local"

    def __init__(self, *, allow_unsafe_local: bool = False, tmp_root: Path | None = None) -> None:
        if allow_unsafe_local is not True:
            raise UnsafeLocalNotAllowedError(
                "local execution runs task code on the host without isolation; "
                "it needs the explicit --unsafe-local opt-in"
            )
        self.tmp_root = tmp_root

    def run(self, spec: RunSpec) -> RunResult:
        raise_if_cancelled(spec)
        validate_env(spec.env)
        tmp = Path(tempfile.mkdtemp(prefix="aethens-local-", dir=self.tmp_root))
        try:
            work, home = tmp / "work", tmp / "home"
            work.mkdir()
            home.mkdir()
            build_workdir(spec.layers, work)
            env = {
                "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                "HOME": str(home),
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONUNBUFFERED": "1",
            }
            env.update(spec.env)
            return self._execute(spec, work, env)
        finally:
            with hold_signals():
                if not remove_tree(tmp):
                    LEDGER.left_behind(tmp)

    def _execute(self, spec: RunSpec, work: Path, env: dict[str, str]) -> RunResult:
        limit = spec.limits.max_output_bytes
        start = time.monotonic()
        status_read, status_write = os.pipe()
        proc: subprocess.Popen[bytes] | None = None
        timed_out = False
        try:
            argv = [
                sys.executable,
                "-I",  # isolated: ignores PYTHON* variables and user site; stdlib only
                str(_LIMITER),
                str(spec.limits.memory_mb * 1024 * 1024),
                str(_FSIZE_BYTES),
                str(status_write),
                "--",
                *spec.command,
            ]
            with hold_signals():  # a signal must not land between the fork and the assignment
                proc = subprocess.Popen(  # noqa: S603 - argument list, never a shell
                    argv,
                    cwd=work,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE,
                    start_new_session=True,
                    pass_fds=(status_write,),
                )
            assert proc.stdout is not None and proc.stderr is not None
            out, err = TailPump(proc.stdout, limit), TailPump(proc.stderr, limit)
            timed_out = not _wait(proc, spec, start)
        finally:
            with hold_signals():
                os.close(status_write)
                if proc is not None:
                    # Kill the whole group: children must not outlive the run (also on success).
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
                with os.fdopen(status_read, "rb") as status:
                    not_started = status.read().decode("utf-8", errors="replace")
        raise_if_cancelled(spec)
        if not_started:
            raise RunnerError(f"cannot run {spec.command[0]!r}: {not_started}")
        duration = time.monotonic() - start
        out.join()
        err.join()
        stdout, t1 = out.result()
        stderr, t2 = err.result()
        return RunResult(
            exit_code=None if timed_out else proc.returncode,
            timed_out=timed_out,
            oom_killed=False,
            stdout_tail=stdout,
            stderr_tail=stderr,
            duration_s=round(duration, 3),
            truncated=t1 or t2,
            mode=self.mode,
            argv=tuple(spec.command),
        )


def _wait(proc: subprocess.Popen[bytes], spec: RunSpec, start: float) -> bool:
    """True if the process exited by itself within the timeout."""
    longest_wait = CANCEL_POLL_S if spec.cancel is not None else float("inf")
    while True:
        remaining = start + spec.timeout_s - time.monotonic()
        if remaining <= 0:
            return False
        with contextlib.suppress(subprocess.TimeoutExpired):
            proc.wait(timeout=min(remaining, longest_wait))
            return True
        raise_if_cancelled(spec)
