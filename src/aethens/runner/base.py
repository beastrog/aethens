"""Runner data types and shared helpers."""

from __future__ import annotations

import re
import subprocess
import threading
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import IO, Protocol

from aethens.errors import RunCancelledError, RunnerError

_ENV_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
# Starts with a letter or digit, so the docker CLI can never read an image name as an option.
_IMAGE_NAME = re.compile(r"[a-z0-9][A-Za-z0-9._/:@-]{0,254}")
# How often a run looks at ``RunSpec.cancel``.
CANCEL_POLL_S = 0.5


@dataclass(frozen=True)
class Limits:
    """Resource limits for one verifier run (owner-tunable defaults, see docs/DECISIONS.md)."""

    memory_mb: int = 1024
    cpus: float = 1.0
    pids: int = 256
    max_output_bytes: int = 65536
    tmpfs_mb: int = 256
    # Host-side limits on the work directory (aethens.runner.disk). SWE-style tasks copy a whole
    # repository into it, so these are far above normal use.
    work_mb: int = 8192
    work_files: int = 1_000_000


@dataclass(frozen=True)
class RunSpec:
    """One verifier run.

    ``layers`` are (source directory, destination relative to the work directory) pairs, copied in
    order; later layers overwrite earlier files. A runner stops the run, cleans up and raises
    ``RunCancelledError`` soon after ``cancel`` is set. It is not part of what is run, so two specs
    that differ only in ``cancel`` are equal.
    """

    image: str
    command: tuple[str, ...]
    layers: tuple[tuple[Path, Path], ...]
    timeout_s: float
    env: Mapping[str, str] = field(default_factory=dict)
    limits: Limits = field(default_factory=Limits)
    cancel: threading.Event | None = field(default=None, compare=False, repr=False)


@dataclass(frozen=True)
class RunResult:
    exit_code: int | None
    timed_out: bool
    oom_killed: bool
    stdout_tail: str
    stderr_tail: str
    duration_s: float
    truncated: bool
    mode: str
    argv: tuple[str, ...]
    disk_exceeded: bool = False  # stopped because it wrote too much (see runner.disk)

    @property
    def passed(self) -> bool:
        return self.exit_code == 0 and not self.timed_out


class Runner(Protocol):
    mode: str

    def run(self, spec: RunSpec) -> RunResult: ...


def valid_image(image: str) -> bool:
    return _IMAGE_NAME.fullmatch(image) is not None


def validate_image(image: str) -> None:
    """Raise unless ``image`` is safe to put on a docker command line.

    The runner checks this itself, whatever the loader did: the image comes from the task, and
    ``docker run --volume=/:/host ...`` would give a task the host.
    """
    if not valid_image(image):
        raise RunnerError(f"not a valid image reference: {image[:300]!r}")


def validate_env(env: Mapping[str, str]) -> None:
    for k, v in env.items():
        if not _ENV_NAME.fullmatch(k) or "\x00" in v:
            raise RunnerError(f"invalid environment variable for a run: {k!r}")


def raise_if_cancelled(spec: RunSpec) -> None:
    if spec.cancel is not None and spec.cancel.is_set():
        raise RunCancelledError("the audit was interrupted before this run finished")


def tail_text(data: bytes, limit: int) -> tuple[str, bool]:
    """Return the last ``limit`` bytes as text and whether anything was cut."""
    if len(data) <= limit:
        return data.decode("utf-8", errors="replace"), False
    cut = data[-limit:]
    return f"[... {len(data) - limit} bytes truncated ...]\n" + cut.decode(
        "utf-8", errors="replace"
    ), True


class TailPump:
    """Read a pipe to EOF in a thread, keeping only the last ``limit`` bytes in memory."""

    def __init__(self, stream: IO[bytes], limit: int) -> None:
        self._stream = stream
        self._limit = limit
        self._buf = bytearray()
        self.total = 0
        self._thread = threading.Thread(target=self._pump, daemon=True)
        self._thread.start()

    def _pump(self) -> None:
        while True:
            chunk = self._stream.read(65536)
            if not chunk:
                break
            self.total += len(chunk)
            self._buf += chunk
            if len(self._buf) > 2 * self._limit:
                del self._buf[: len(self._buf) - self._limit]

    def join(self, timeout: float = 10.0) -> None:
        self._thread.join(timeout)

    def tail(self) -> bytes:
        return bytes(self._buf[-self._limit :])

    def result(self) -> tuple[str, bool]:
        data = self.tail()
        text = data.decode("utf-8", errors="replace")
        if self.total > len(data):
            return f"[... {self.total - len(data)} bytes truncated ...]\n" + text, True
        return text, False


def run_quiet(argv: list[str], timeout: float = 60.0) -> subprocess.CompletedProcess[str]:
    """Run a short helper command (docker inspect/rm/kill) with an argument list.

    It gets its own session: Ctrl-C goes to the terminal's whole process group, and must not kill
    the ``docker rm`` that is cleaning up after it.
    """
    return subprocess.run(  # noqa: S603 - argument list, never a shell
        argv,
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
        start_new_session=True,
    )
