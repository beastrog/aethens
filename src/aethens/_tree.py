"""The safety scan that both task loaders run before they read anything else."""

from __future__ import annotations

import os
import stat
from pathlib import Path
from typing import NoReturn

from aethens.errors import MissingFileError, OversizedFileError, SchemaError, SymlinkEscapeError
from aethens.limits import MAX_DEPTH


def is_inside(path: Path, root: Path) -> bool:
    return path == root or path.is_relative_to(root)


def refuse_unreadable(exc: OSError) -> NoReturn:
    """``onerror`` for ``os.walk``, which otherwise skips a directory it cannot list."""
    raise SchemaError(f"cannot read {exc.filename}: {exc.strerror or exc}") from exc


def refuse_deep(path: Path, root: Path) -> None:
    if len(path.parts) - len(root.parts) > MAX_DEPTH:
        raise SchemaError(f"{root} has directories nested deeper than {MAX_DEPTH} levels")


def scan_tree(root: Path, max_file_bytes: int | None = None) -> None:
    """Reject escaping or dangling symlinks, special files, unreadable paths and deep nesting.

    With ``max_file_bytes`` a larger file is rejected too. ``root`` must be resolved.
    """
    for dirpath, dirnames, filenames in os.walk(root, onerror=refuse_unreadable):
        refuse_deep(Path(dirpath), root)
        for name in sorted(dirnames + filenames):
            path = Path(dirpath) / name
            rel = path.relative_to(root)
            try:
                info = path.lstat()
            except OSError as exc:
                refuse_unreadable(exc)
            if stat.S_ISLNK(info.st_mode):
                info = _link_target(path, root)
            if stat.S_ISDIR(info.st_mode):
                continue
            if not stat.S_ISREG(info.st_mode):
                raise SchemaError(f"{rel} is not a regular file or directory")
            if max_file_bytes is not None and info.st_size > max_file_bytes:
                raise OversizedFileError(
                    f"{rel} is {info.st_size} bytes; the limit is {max_file_bytes}"
                )


def _link_target(link: Path, root: Path) -> os.stat_result:
    rel = link.relative_to(root)
    try:
        target = link.resolve(strict=False)
    except (OSError, RuntimeError):  # RuntimeError: a symlink loop, before Python 3.13
        raise MissingFileError(f"{rel} is a symlink loop") from None
    if not is_inside(target, root):
        raise SymlinkEscapeError(f"{rel} points outside the task directory")
    try:
        return target.stat()
    except OSError:
        raise MissingFileError(f"{rel} is a dangling symlink") from None
