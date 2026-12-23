"""How text from a task is shown in Markdown, in HTML, in a log and on a terminal.

Task ids, test names, commands and program output come from the audited task. They must not hide or
restyle the rest of a report, load anything when a report is opened, notify people when it is posted
as a comment, reach a terminal as escape sequences, or reach a GitHub Actions log as commands.
"""

from __future__ import annotations

import json
import re
import unicodedata

_NOT_PLAIN_ASCII = re.compile(r"[^ -~]")
_BACKTICKS = re.compile(r"`+")
_ENTITY = re.compile(r"&(?=#?[0-9A-Za-z]+;)")
# An underscore between two letters or digits never starts or ends emphasis, so `test_a_b` stays.
_MARKUP = re.compile(r"[\\`*~\[\]|]|(?<![^\W_])_|_(?![^\W_])")
# What would turn a paragraph into a heading, a quote or a list.
_LINE_START = re.compile(r"^(?:(?=[#>+-])|\d+(?=[.)]))")
# The Actions runner obeys "::command" at the start of a line, after any white space, and
# "##[command]" anywhere in it (actions/runner, ActionCommand.cs).
_LINE_COMMAND = re.compile(r"^([^\S\n]*+:)(?=:)", re.MULTILINE)
_MENTION = re.compile(r"(?<![A-Za-z0-9_])@(?=[A-Za-z0-9])")
_GAP = "\u200b"  # zero width space: takes a command or a mention apart and is not seen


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


def _without_commands(text: str) -> str:
    """``text`` with an invisible gap in whatever the Actions runner would obey in a job log."""
    return _LINE_COMMAND.sub(rf"\1{_GAP}", text).replace("##[", f"##{_GAP}[")


def log_text(message: str) -> str:
    """A message for a terminal or a job log. Only its first line starts a line there.

    Later lines are marked: a file name may hold a line break, and what follows must not pass for a
    message of ours.
    """
    return _without_commands(visible(message, keep="\t\n").replace("\n", "\n  | "))


def json_text(data: object) -> str:
    """JSON that can be printed in a job log. ``json.dumps`` escapes all but plain ASCII."""
    return json.dumps(data, indent=2).replace("##[", "#\\u0023[")


def _one_line(text: str) -> str:
    line = visible(text.replace("\r\n", "\n").replace("\n", " "), keep="\t").strip()
    return _MENTION.sub(f"@{_GAP}", _without_commands(line))


def html_text(text: str) -> str:
    """One line of text inside an HTML element. Markdown is not parsed there."""
    return _one_line(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def md_text(text: str) -> str:
    """One line of Markdown that renders as this text, in a paragraph or a table cell."""
    line = _MARKUP.sub(r"\\\g<0>", _one_line(text))
    line = _ENTITY.sub("&amp;", line).replace("<", "&lt;")
    return _LINE_START.sub(r"\g<0>\\", line)


def _longest_run(text: str) -> int:
    return max((len(run) for run in _BACKTICKS.findall(text)), default=0)


def md_code(text: str) -> str:
    """A code span with this text. Not for table cells: a ``|`` would split the cell."""
    line = _without_commands(visible(text))
    ticks = "`" * (_longest_run(line) + 1)
    pad = " " if line.startswith(("`", " ")) or line.endswith(("`", " ")) or not line else ""
    return f"{ticks}{pad}{line}{pad}{ticks}"


def md_block(text: str, language: str) -> str:
    """A fenced block with this text; the fence is longer than any run of backticks."""
    body = _without_commands(visible(text.replace("\r\n", "\n"), keep="\t\n").rstrip())
    fence = "`" * max(3, _longest_run(body) + 1)
    return f"{fence}{language}\n{body}\n{fence}"
