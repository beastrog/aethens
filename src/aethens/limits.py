"""Per-file size cap shared by the aethens-task/v1 and Harbor loaders."""

from __future__ import annotations

MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_FILE_BYTES_CEILING = 64 * 1024 * 1024


def resolve_max_file_bytes(value: int | None) -> int:
    """Return a positive cap, defaulting to ``MAX_FILE_BYTES``."""
    if value is None:
        return MAX_FILE_BYTES
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(f"max_file_bytes must be an integer >= 1, got {value!r}")
    if value > MAX_FILE_BYTES_CEILING:
        raise ValueError(f"max_file_bytes {value} exceeds the ceiling {MAX_FILE_BYTES_CEILING}")
    return value
