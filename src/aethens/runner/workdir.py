"""Build, and afterwards remove, the disposable work directory for one run.

Both ends handle untrusted input: the task directory being copied, and whatever the verifier left
in the copy.

- Symlinks are followed, so the container never sees one. The loader proved that they stay inside
  the task directory, but following them can still loop, or turn a few files into millions. A
  cycle is an error, and links may add at most ``MAX_LINKED_ENTRIES`` entries and
  ``MAX_LINKED_BYTES`` bytes to one layer. Real files are never counted against those limits.
- A file in one layer where another layer has a directory is an error, never a silent ``foo/foo``.
- File modes are kept. Directories stay writable by their owner, so a read-only task directory
  neither stops the next layer nor stops the verifier from creating files.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import stat
import uuid
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path, PurePosixPath

from aethens.errors import RunnerError
from aethens.limits import MAX_DEPTH

MAX_LINKED_ENTRIES = 10_000
MAX_LINKED_BYTES = 256 * 1024 * 1024


@dataclass(frozen=True)
class TreeEntry:
    """A file or directory of a layer, symlinks followed. ``rel`` is ``.`` for the layer itself."""

    rel: str
    path: Path
    is_dir: bool


def iter_tree(root: Path) -> Iterator[TreeEntry]:
    """Everything under ``root``, symlinks followed, each directory before its content.

    Raises :class:`RunnerError` for a symlink cycle, for links that add more than the limits, for
    more than ``MAX_DEPTH`` nested directories, for anything that is neither a file nor a
    directory, and for a path that cannot be read.
    """
    linked_entries = linked_bytes = 0
    # (relative path, path, identities of the directories above it, reached through a symlink).
    pending: list[tuple[str, Path, tuple[tuple[int, int], ...], bool]] = [(".", root, (), False)]
    while pending:
        rel, path, above, linked = pending.pop()
        try:
            info = path.stat()
            with os.scandir(path) as listing:
                children = sorted(listing, key=lambda entry: entry.name)
        except OSError as exc:
            raise RunnerError(f"cannot read directory {rel!r}: {exc.strerror or exc}") from exc
        here = (info.st_dev, info.st_ino)
        if here in above:
            raise RunnerError(f"{rel!r} is part of a symlink cycle, so it cannot be copied")
        if len(above) > MAX_DEPTH:
            raise RunnerError(f"{rel[:80]!r}... is nested deeper than {MAX_DEPTH} directories")
        yield TreeEntry(rel, path, True)
        below = (*above, here)
        subdirs: list[tuple[str, Path, tuple[tuple[int, int], ...], bool]] = []
        for child in children:
            name = child.name if rel == "." else f"{rel}/{child.name}"
            try:
                is_link = child.is_symlink()
                target = child.stat()
            except OSError as exc:
                raise RunnerError(f"cannot read {name!r}: {exc.strerror or exc}") from exc
            linked_entries += linked
            if stat.S_ISDIR(target.st_mode):
                subdirs.append((name, Path(child.path), below, linked or is_link))
            elif not stat.S_ISREG(target.st_mode):
                raise RunnerError(f"{name!r} is not a regular file or directory")
            elif linked or is_link:
                linked_bytes += target.st_size
            if linked_entries > MAX_LINKED_ENTRIES or linked_bytes > MAX_LINKED_BYTES:
                raise RunnerError(
                    f"following symlinks (at {name!r}) adds more than {MAX_LINKED_ENTRIES} entries "
                    f"or {MAX_LINKED_BYTES} bytes to the copy; replace the links with real files"
                )
            if not stat.S_ISDIR(target.st_mode):
                yield TreeEntry(name, Path(child.path), False)
        pending.extend(reversed(subdirs))


def layer_kinds(src: Path, dest: Path = Path(".")) -> dict[str, bool]:
    """What copying ``src`` to ``dest`` creates: relative path to "is a directory"."""
    base = _safe_destination(dest)
    kinds = {parent.as_posix(): True for parent in (base, *base.parents)}
    kinds.update({(base / entry.rel).as_posix(): entry.is_dir for entry in iter_tree(src)})
    return kinds


def check_layers(layers: Iterable[Mapping[str, bool]]) -> None:
    """Raise :class:`RunnerError` if one layer has a file where another has a directory."""
    merged: dict[str, bool] = {}
    for kinds in layers:
        clashes = [rel for rel in kinds.keys() & merged.keys() if kinds[rel] != merged[rel]]
        if clashes:
            raise RunnerError(_clash(min(clashes)))
        merged.update(kinds)


def _clash(rel: str) -> str:
    return f"{rel!r} is a file in one of the copied directories and a directory in another"


def _safe_destination(rel: Path) -> PurePosixPath:
    pure = PurePosixPath(rel.as_posix())
    if pure.is_absolute() or ".." in pure.parts:
        raise RunnerError(f"unsafe layer destination {rel}")
    return pure


def build_workdir(layers: tuple[tuple[Path, Path], ...], dest: Path) -> None:
    """Copy each (source, relative destination) layer into ``dest`` in order.

    Destinations must be relative and free of '..'. Later layers overwrite earlier files.
    """
    for src, rel in layers:
        _copy_layer(src, dest, _safe_destination(rel))


def copy_tree(src: Path, dest: Path) -> None:
    """Copy one directory under the same rules as a layer, creating ``dest``."""
    _copy_layer(src, dest, PurePosixPath("."))


def _copy_layer(src: Path, dest: Path, at: PurePosixPath) -> None:
    directories: list[tuple[Path, Path]] = []
    for entry in iter_tree(src):
        rel = (at / entry.rel).as_posix()
        target = dest / rel
        try:
            if entry.is_dir:
                if target.exists() and not target.is_dir():
                    raise RunnerError(_clash(rel))
                target.mkdir(parents=entry.rel == ".", exist_ok=True)
                _make_owner_writable(target)
                directories.append((entry.path, target))
                continue
            if target.is_dir():
                raise RunnerError(_clash(rel))
            target.unlink(missing_ok=True)  # an earlier layer's copy may be read-only
            shutil.copy2(entry.path, target)
        except OSError as exc:
            raise RunnerError(f"cannot copy {rel!r}: {exc.strerror or exc}") from exc
    # Last, and children first: setting a directory's times before filling it would be undone.
    for source, target in reversed(directories):
        try:
            shutil.copystat(source, target)
            _make_owner_writable(target)
        except OSError as exc:
            raise RunnerError(f"cannot copy the mode of {source}: {exc.strerror or exc}") from exc


def _make_owner_writable(directory: Path) -> None:
    mode = stat.S_IMODE(directory.stat().st_mode)
    if mode & stat.S_IRWXU != stat.S_IRWXU:
        directory.chmod(mode | stat.S_IRWXU)


def replace_text(path: Path, text: str) -> None:
    """Overwrite a file of a private copy, keeping its mode, even when that mode is read-only."""
    mode = stat.S_IMODE(path.stat().st_mode)
    path.chmod(mode | stat.S_IWUSR)
    path.write_text(text, encoding="utf-8")
    path.chmod(mode)


def remove_tree(root: Path, *, repair: bool = True) -> bool:
    """Delete a work directory whatever the verifier did to it. True once nothing is left.

    ``shutil.rmtree`` stops at a directory the verifier made unreadable or read-only, and before
    Python 3.13 it recurses, so a deep enough tree raises RecursionError even with
    ``ignore_errors=True``. ``repair`` handles both by changing modes and moving directories. Turn
    it off if the verifier may still be running: it could put a symlink where a directory was.
    """
    with contextlib.suppress(OSError, RecursionError):
        shutil.rmtree(root)
    if repair and os.path.lexists(root):
        _remove_stubborn(root)
    return not os.path.lexists(root)


def _remove_stubborn(root: Path) -> None:
    """Repair modes, and move each subdirectory up to ``root`` so that paths stay short."""
    token = uuid.uuid4().hex
    visited: list[Path] = []
    pending = [root]
    while pending:
        current = pending.pop()
        visited.append(current)
        with contextlib.suppress(OSError):  # somebody else's directory: remove_tree reports it
            current.chmod(stat.S_IRWXU)
        try:
            with os.scandir(current) as listing:
                children = list(listing)
        except OSError:
            continue
        for child in children:
            with contextlib.suppress(OSError):
                if not child.is_dir(follow_symlinks=False):
                    os.unlink(child.path)
                    continue
                # Renaming a directory into another parent needs write access to the directory.
                with contextlib.suppress(OSError):
                    os.chmod(child.path, stat.S_IRWXU)
                target = root / f"{token}-{len(visited) + len(pending)}"
                os.rename(child.path, target)
                pending.append(target)
    for directory in reversed(visited):
        with contextlib.suppress(OSError):
            directory.rmdir()
