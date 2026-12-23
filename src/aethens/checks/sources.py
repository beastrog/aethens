"""Reading a task's Python files on the host, where C004, C006, C007 and the probes parse them.

The files come from the task, so any of them can be in an old encoding, start with a byte order
mark, or be more than the parser can take. A file that cannot be used is left out. It never stops
the audit.
"""

from __future__ import annotations

import ast
import codecs
import io
import re
import tokenize
from pathlib import Path

from aethens.limits import MAX_PARSE_CHARS

# What ast and compile raise for source they cannot handle. A NUL byte is a ValueError before
# Python 3.12, an integer with more than 4300 digits is one when it is printed, and nesting that is
# too deep is a RecursionError or a MemoryError.
UNPARSABLE = (SyntaxError, ValueError, RecursionError, MemoryError)

# Python accepts every text codec here. These are the ones real projects use. Some of the others
# take quadratic time (punycode), and this code runs outside the sandbox.
_ENCODINGS = frozenset(
    codecs.lookup(name).name
    for name in (
        *("utf-8", "utf-8-sig", "ascii", "latin-1", "iso8859-2", "iso8859-15"),
        *("cp1250", "cp1251", "cp1252", "koi8-r"),
        *("gbk", "gb2312", "gb18030", "big5", "shift_jis", "euc-jp", "euc-kr"),
    )
)
_COOKIE = re.compile(r"[ \t\f]*#.*?coding[:=][ \t]*([-\w.]+)")


def parse_python(source: str) -> ast.Module:
    """``ast.parse`` for a file of a task. Raises one of ``UNPARSABLE``, also for a large file."""
    if len(source) > MAX_PARSE_CHARS:
        raise ValueError(f"more than {MAX_PARSE_CHARS} characters of Python")
    return ast.parse(source)


def python_lines(source: str) -> list[str]:
    """``source`` split where Python counts lines, line ends kept.

    ``str.splitlines`` also splits at a form feed, at U+2028 and at a few more, so its line numbers
    are not those of ``ast``.
    """
    return list(io.StringIO(source, newline=""))


def decode_python(data: bytes) -> str | None:
    """The text of a Python file, decoded the way Python does it (PEP 263), or None.

    Aethens writes source as UTF-8, so a declaration of another encoding is changed to say that.
    """
    try:
        found, _lines = tokenize.detect_encoding(io.BytesIO(data).readline)
        encoding = codecs.lookup(found).name
        if encoding not in _ENCODINGS:
            return None
        text = data.decode(encoding)
    except (SyntaxError, UnicodeError, LookupError):
        return None
    if encoding in ("utf-8", "utf-8-sig", "ascii"):
        return text
    lines = python_lines(text)
    for n, line in enumerate(lines[:2]):
        cookie = _COOKIE.match(line)
        if cookie:
            lines[n] = line[: cookie.start(1)] + "utf-8" + line[cookie.end(1) :]
            break
    return "".join(lines)


def python_sources(root: Path) -> tuple[dict[str, str], list[str]]:
    """Text of every Python file under ``root``, and the names of those that are not Python text."""
    texts: dict[str, str] = {}
    unreadable: list[str] = []
    for path in sorted(root.rglob("*.py")):
        if not path.is_file():
            continue
        name = path.relative_to(root).as_posix()
        text = decode_python(path.read_bytes())
        if text is None:
            unreadable.append(name)
        else:
            texts[name] = text.replace("\r\n", "\n").replace("\r", "\n")
    return texts, unreadable
