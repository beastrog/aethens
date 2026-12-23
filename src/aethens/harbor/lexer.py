"""Blank out comments and string contents, so patterns only ever match code.

``// t.Fatal("x")`` and ``"expect(true).toBe(true)"`` are not assertions, and a commented-out
``t.Skip()`` skips nothing. ``code_only`` returns text of the same length with the same line
breaks, so offsets and line numbers still refer to the original.

The input is hostile and may be several megabytes. Every pattern here is linear: loops are
possessive, and an unterminated comment or string runs to the end of its line or of the text
instead of being tried again from the next character.
"""

from __future__ import annotations

import re

_NOT_NEWLINE = re.compile(r"[^\n]")

_LINE_COMMENT = r"(?P<comment>//[^\n]*+"
_BLOCK_COMMENT = r"/\*(?s:.*?)(?:\*/|\Z))"
_DOUBLE = r'"(?:[^"\\\n]++|\\[^\n])*+(?:"|(?=\n)|\Z)'
_SINGLE = r"'(?:[^'\\\n]++|\\[^\n])*+(?:'|(?=\n)|\Z)"
_CHAR = r"'(?:[^'\\\n]|\\[^\n]{1,10}?)'"
_TEMPLATE = r"`(?:[^`\\]++|\\(?s:.))*+(?:`|\Z)"
# A regular expression literal, tried only where an operand may start. Bounded on purpose.
_JS_REGEX = r"/(?![*/])(?:[^\\/\[\n]|\\[^\n]|\[(?:[^\]\\\n]|\\[^\n]){0,80}+\]){1,200}+/[a-z]*+"

_GO = re.compile(rf"{_LINE_COMMENT}|{_BLOCK_COMMENT}|(?P<string>{_DOUBLE}|`[^`]*+(?:`|\Z)|{_CHAR})")
_JS = re.compile(
    rf"{_LINE_COMMENT}|{_BLOCK_COMMENT}|(?P<string>{_DOUBLE}|{_SINGLE}|{_TEMPLATE})|(?P<slash>/)"
)
_RUST = re.compile(
    r"(?P<comment>//[^\n]*+)|(?P<block>/\*)"
    r'|(?P<string>\bb?r(?P<hash>#{0,32}+)"(?s:.*?)(?:"(?P=hash)|\Z)'
    rf'|"(?:[^"\\]++|\\(?s:.))*+(?:"|\Z)|{_CHAR})'
)
_PYTHON = re.compile(
    r"(?P<comment>\#[^\n]*+)"
    r"|(?P<string>\"\"\"(?s:(?:[^\\]|\\.)*?)(?:\"\"\"|\Z)|'''(?s:(?:[^\\]|\\.)*?)(?:'''|\Z)"
    rf"|{_DOUBLE}|{_SINGLE})"
)
_JS_REGEX_RE = re.compile(_JS_REGEX)
_RUST_NEST = re.compile(r"/\*|\*/")
_OPERAND_BEFORE = frozenset("(,=:[!&|?{};+-*%<>~^")
_OPERAND_WORDS = ("return", "typeof", "case", "in", "of", "delete", "void", "throw", "new", "await")
_LAST_WORD = re.compile(r"[A-Za-z_$][\w$]*\Z")


def _blank(text: str) -> str:
    return _NOT_NEWLINE.sub(" ", text)


def _blank_inside(text: str) -> str:
    """Keep the quotes, blank what is between them."""
    if len(text) < 2:
        return text
    last = text[-1] if text[-1] in "\"'`" else " "
    return text[0] + _blank(text[1:-1]) + last


def _regex_may_start(code: str, at: int) -> bool:
    """Whether a ``/`` at ``at`` begins a regular expression rather than a division."""
    before = code[max(0, at - 40) : at].rstrip()
    if not before:
        return True
    if before[-1] in _OPERAND_BEFORE:
        return True
    word = _LAST_WORD.search(before)
    return word is not None and word.group() in _OPERAND_WORDS


def _rust_comment_end(text: str, start: int) -> int:
    """Rust block comments nest."""
    depth = 0
    for match in _RUST_NEST.finditer(text, start):
        depth += 1 if match.group() == "/*" else -1
        if depth == 0:
            return match.end()
    return len(text)


def _scan(pattern: re.Pattern[str], text: str) -> str:
    out: list[str] = []
    done = 0
    while True:
        match = pattern.search(text, done)
        if match is None:
            out.append(text[done:])
            return "".join(out)
        out.append(text[done : match.start()])
        kind = match.lastgroup
        end = match.end()
        if match.group("comment") is not None:
            out.append(_blank(match.group()))
        elif kind == "block":
            end = _rust_comment_end(text, match.start())
            out.append(_blank(text[match.start() : end]))
        elif kind == "slash":
            literal = None
            if _regex_may_start(text, match.start()):
                literal = _JS_REGEX_RE.match(text, match.start())
            if literal is not None:
                end = literal.end()
                out.append(_blank(literal.group()))
            else:
                out.append("/")
        else:
            out.append(_blank_inside(match.group()))
        done = end


_PATTERNS = {
    "go": _GO,
    "javascript": _JS,
    "typescript": _JS,
    "rust": _RUST,
    "python": _PYTHON,
}


def code_only(text: str, language: str) -> str:
    """``text`` with comments and string contents replaced by spaces."""
    return _scan(_PATTERNS[language], text)


_BRACKET = re.compile(r"[(){}\[\]]")
_PAIR = {")": "(", "}": "{", "]": "["}


def closing(code: str, wanted: set[int]) -> dict[int, int]:
    """Position of the bracket that closes each opening bracket in ``wanted``, in one pass.

    An opening bracket that is never closed (a cut-off patch hunk) is left out. Each kind of
    bracket is matched on its own, so one stray bracket does not unbalance the others.
    """
    found: dict[int, int] = {}
    stacks: dict[str, list[int]] = {"(": [], "[": [], "{": []}
    for match in _BRACKET.finditer(code):
        char, at = match.group(), match.start()
        if char in stacks:
            stacks[char].append(at)
        elif stacks[_PAIR[char]]:
            start = stacks[_PAIR[char]].pop()
            if start in wanted:
                found[start] = at
    return found


def outermost(body: str) -> str:
    """``body`` with everything inside nested braces blanked: only unconditional statements."""
    out: list[str] = []
    depth = last = 0
    for match in re.finditer(r"[{}]", body):
        if match.group() == "{":
            if depth == 0:
                out.append(body[last : match.end()])
                last = match.end()
            depth += 1
        elif depth:
            depth -= 1
            if depth == 0:
                out.append(_blank(body[last : match.start()]))
                last = match.start()
    out.append(_blank(body[last:]) if depth else body[last:])
    return "".join(out)
