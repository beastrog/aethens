"""How text from a task is shown in Markdown, in HTML and on a terminal.

Task ids, test names, commands and program output come from the audited task. They must not hide or
restyle the rest of a report, load anything when a report is opened, or reach a terminal as escape
sequences. The JSON output needs none of this: ``json.dumps`` escapes everything but plain ASCII.
"""

from __future__ import annotations

import re
import unicodedata

_NOT_PLAIN_ASCII = re.compile(r"[^ -~]")
_BACKTICKS = re.compile(r"`+")
_ENTITY = re.compile(r"&(?=#?[0-9A-Za-z]+;)")
# An underscore between two letters or digits never starts or ends emphasis, so `test_a_b` stays.
_MARKUP = re.compile(r"[\\`*~\[\]|]|(?<![^\W_])_|_(?![^\W_])")
# What would turn a paragraph into a heading, a quote or a list.
_LINE_START = re.compile(r"^(?:(?=[#>+-])|\d+(?=[.)]))")


def visible(text: str, keep: str = "") -> str:
    """``text`` with control, invisible and text-direction characters written as escapes.

    That covers terminal escape sequences, lone carriage returns, right-to-left overrides and the
    undecodable bytes of a file name (surrogates), which no UTF-8 output can hold.
    """

    def show(match: re.Match[str]) -> str:
        c = match[0]
        if c in keep or c.isprintable() or unicodedata.category(c) == "Zs":
            return c
        return c.encode("unicode_escape").decode("ascii")

    return _NOT_PLAIN_ASCII.sub(show, text)


def _one_line(text: str) -> str:
    return visible(text.replace("\r\n", "\n").replace("\n", " "), keep="\t").strip()


def html_text(text: str) -> str:
    """One line of text inside an HTML element. Markdown is not parsed there."""
    return _one_line(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def md_text(text: str) -> str:
    """One line of Markdown that renders as exactly this text, in a paragraph or a table cell."""
    line = _MARKUP.sub(r"\\\g<0>", _one_line(text))
    line = _ENTITY.sub("&amp;", line).replace("<", "&lt;")
    return _LINE_START.sub(r"\g<0>\\", line)


def _longest_run(text: str) -> int:
    return max((len(run) for run in _BACKTICKS.findall(text)), default=0)


def md_code(text: str) -> str:
    """A code span with exactly this text. Not for table cells: a ``|`` would split the cell."""
    line = visible(text)
    ticks = "`" * (_longest_run(line) + 1)
    pad = " " if line.startswith(("`", " ")) or line.endswith(("`", " ")) or not line else ""
    return f"{ticks}{pad}{line}{pad}{ticks}"


def md_block(text: str, language: str) -> str:
    """A fenced block with exactly this text; the fence is longer than any run of backticks."""
    body = visible(text.replace("\r\n", "\n"), keep="\t\n").rstrip()
    fence = "`" * max(3, _longest_run(body) + 1)
    return f"{fence}{language}\n{body}\n{fence}"
