"""Host-side limit on what one run may write to its work directory.

``/work`` is a bind mount of a host directory, so neither the read-only root filesystem nor the
``/tmp`` size limit applies to it. The runner asks a ``DiskGuard`` a few times per second and stops
the container when it says so. This bounds the damage; it is not a quota: a fast writer can go past
the limit by what it writes in one polling interval.
"""

from __future__ import annotations

import os
import stat
from pathlib import Path

from aethens.runner.base import Limits

MIB = 1024 * 1024
# Stop a run when the filesystem is nearly full and has shrunk noticeably since the run started,
# even if the files cannot be attributed to it (for example an open file that was deleted).
MIN_FREE_BYTES = 1024 * MIB
NOTICEABLE_BYTES = 256 * MIB


def usage(root: Path, stop_bytes: int, stop_files: int) -> tuple[int, int]:
    """``(allocated bytes, entries)`` under ``root``; stops counting once either limit is passed.

    A directory that we cannot read, because it is closed or its path is too long, counts as over
    the limit: the disk has already lost more than that since the run started, and a verifier could
    hide its files there.
    """
    size = entries = 0
    stack = [str(root)]
    while stack:
        try:
            with os.scandir(stack.pop()) as it:
                for entry in it:
                    entries += 1
                    st = entry.stat(follow_symlinks=False)
                    size += st.st_blocks * 512
                    if stat.S_ISDIR(st.st_mode):
                        stack.append(entry.path)
                    if size > stop_bytes or entries > stop_files:
                        return size, entries
        except (FileNotFoundError, NotADirectoryError):
            continue  # removed while we look
        except OSError:
            return stop_bytes + 1, entries
    return size, entries


class DiskGuard:
    """Cheap while a run behaves: a full count happens only after the free space has dropped."""

    def __init__(self, path: Path, limits: Limits) -> None:
        self._path = path
        self._bytes = limits.work_mb * MIB
        self._files = limits.work_files
        self._start = os.statvfs(path)

    def exceeded(self) -> bool:
        try:
            now = os.statvfs(self._path)
        except OSError:
            return False
        grown = (self._start.f_bavail - now.f_bavail) * now.f_frsize
        added = self._start.f_favail - now.f_favail
        if now.f_bavail * now.f_frsize < MIN_FREE_BYTES and grown > NOTICEABLE_BYTES:
            return True
        if grown <= self._bytes and added <= self._files:
            return False
        size, files = usage(self._path, self._bytes, self._files)
        return size > self._bytes or files > self._files
