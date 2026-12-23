"""Remove containers and work directories that Aethens itself could not remove.

The runner's ``finally`` blocks clean up after timeouts, errors, Ctrl-C and SIGTERM. They do not run
when the Aethens process is killed outright (SIGKILL, the OOM killer), and a hung verifier would
then live forever. ``Reaper`` starts one small child process in its own session and tells it over a
pipe what exists. When the pipe closes, the child removes whatever is still listed. After a normal
run nothing is listed and it just exits. It cannot help when it is killed together with Aethens.

The child is this module, run with ``python -P -m aethens.runner.reaper DOCKER``. ``-P`` keeps the
current directory, which may be an untrusted checkout, off the import path.
"""

from __future__ import annotations

import contextlib
import json
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import IO

from aethens.runner.workdir import remove_tree

# A docker CLI that outlives Aethens may still be asking the daemon for its container.
LATE_S = 5.0


class Reaper:
    """The parent's end of the pipe. Best effort: a failure here never fails a run."""

    def __init__(self, docker_bin: str) -> None:
        self._lock = threading.Lock()
        self._pipe: IO[bytes] | None = None
        with contextlib.suppress(OSError):
            child = subprocess.Popen(  # noqa: S603 - fixed argument list
                [sys.executable, "-P", "-m", "aethens.runner.reaper", docker_bin],
                stdin=subprocess.PIPE,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )
            self._pipe = child.stdin

    def _tell(self, *message: str) -> None:
        with self._lock:
            if self._pipe is None:
                return
            try:
                self._pipe.write(json.dumps(message).encode() + b"\n")
                self._pipe.flush()
            except OSError:
                self._pipe = None

    def watch(self, name: str, directory: Path) -> None:
        self._tell("+", name, str(directory))

    def release(self, name: str) -> None:
        self._tell("-", name)


_REAPERS: dict[str, Reaper] = {}
_REAPERS_LOCK = threading.Lock()


def reaper_for(docker_bin: str) -> Reaper:
    """One reaper per docker binary, started on first use."""
    with _REAPERS_LOCK:
        if docker_bin not in _REAPERS:
            _REAPERS[docker_bin] = Reaper(docker_bin)
        return _REAPERS[docker_bin]


def _remove(docker_bin: str, container: str) -> bool:
    try:
        # With -f, docker also succeeds when there is no such container.
        done = subprocess.run(  # noqa: S603 - fixed argument list
            [docker_bin, "rm", "-f", "-v", container],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=120,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    return done.returncode == 0


def main(argv: list[str]) -> int:
    for name in ("SIGINT", "SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), signal.SIG_IGN)
    live: dict[str, str] = {}
    for line in sys.stdin.buffer:
        message = json.loads(line)
        if message[0] == "+":
            live[message[1]] = message[2]
        else:
            live.pop(message[1], None)
    for container, directory in live.items():
        remove_tree(Path(directory), repair=_remove(argv[0], container))
    if live:
        time.sleep(LATE_S)
        for container in live:
            _remove(argv[0], container)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
