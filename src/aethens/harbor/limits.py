"""Read caps for Harbor static loading."""

from __future__ import annotations

MAX_HARBOR_READ_BYTES = 32 * 1024 * 1024

_BINARY_SUFFIXES = frozenset(
    {
        ".bin",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".pdf",
        ".zip",
        ".gz",
        ".tgz",
        ".bz2",
        ".xz",
        ".7z",
        ".tar",
        ".whl",
        ".so",
        ".dylib",
        ".dll",
        ".exe",
        ".o",
        ".a",
        ".class",
        ".pyc",
        ".wasm",
        ".ico",
        ".woff",
        ".woff2",
        ".ttf",
        ".mp3",
        ".mp4",
        ".webm",
    }
)


def looks_binary(path_name: str, sample: bytes) -> bool:
    suffix = path_name[path_name.rfind(".") :].lower() if "." in path_name else ""
    if suffix in _BINARY_SUFFIXES:
        return True
    return b"\x00" in sample
