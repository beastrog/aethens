"""Limits on what is read from a task, shared by the loaders and the checks."""

from __future__ import annotations

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_FILE_BYTES_CEILING = 64 * 1024 * 1024
# task.yaml, task.toml and label files. 1 MB of YAML takes PyYAML 8 s and 330 MB of memory.
MAX_META_BYTES = 256 * 1024
# A syntax tree takes far more memory than its source: 4 MB of Python took 3.7 GB.
MAX_PARSE_CHARS = 512 * 1024
# Directories inside each other. Every lookup walks the whole chain (1,900 levels took 13 s to
# load), and ``os.walk`` recurses on Python 3.11.
MAX_DEPTH = 100
# A task tree above this is audited without the cache. A sparse file can claim any size.
MAX_HASH_BYTES = 1024 * 1024 * 1024


def resolve_max_file_bytes(value: int | None) -> int:
    """Return a positive cap, defaulting to ``MAX_FILE_BYTES``."""
    if value is None:
        return MAX_FILE_BYTES
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"max_file_bytes must be an integer >= 1, got {value!r}")
    if value > MAX_FILE_BYTES_CEILING:
        raise ValueError(f"max_file_bytes {value} exceeds the ceiling {MAX_FILE_BYTES_CEILING}")
    return value
