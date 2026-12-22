"""Exec wrapper for local mode: apply rlimits, then exec the verifier.

Invoked as ``python -I path/to/_limiter.py MEM_BYTES FSIZE_BYTES STATUS_FD -- CMD...`` in a fresh
process group. Using a wrapper instead of ``preexec_fn`` keeps it safe when the parent has threads.

STATUS_FD is a pipe that a successful exec closes unused. If the command cannot be started, the
reason goes there: otherwise a missing command would look like a verifier that ran and failed.
"""

from __future__ import annotations

import contextlib
import os
import resource
import sys


def main(argv: list[str]) -> None:
    mem, fsize, status_fd = int(argv[0]), int(argv[1]), int(argv[2])
    if argv[3] != "--":
        raise SystemExit("usage: _limiter MEM FSIZE STATUS_FD -- CMD...")
    cmd = argv[4:]
    os.set_inheritable(status_fd, False)
    for lim, value in ((resource.RLIMIT_AS, mem), (resource.RLIMIT_FSIZE, fsize)):
        # Not every OS supports every limit (macOS ignores RLIMIT_AS); see docs/STATUS.md.
        with contextlib.suppress(ValueError, OSError):
            resource.setrlimit(lim, (value, value))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    try:
        os.execvp(cmd[0], cmd)  # noqa: S606 - argument list, no shell
    except OSError as exc:
        os.write(status_fd, (exc.strerror or str(exc)).encode())
        raise SystemExit(127) from None


if __name__ == "__main__":
    main(sys.argv[1:])
