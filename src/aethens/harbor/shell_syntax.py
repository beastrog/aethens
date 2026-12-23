"""Parse the part of bash that verifier scripts use. Nothing is ever run.

The parser is linear in the length of the script, limits nesting and token count, and raises
``ShellSyntaxError`` for anything it does not understand. The caller must then make no claim.
"""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass

MAX_TOKENS = 200_000
MAX_DEPTH = 40


class ShellSyntaxError(ValueError):
    """The script cannot be followed, or not to its end."""


@dataclass(frozen=True)
class Word:
    """``parts`` are ``("text", literal)``, ``("name", variable)`` or ``("code", source)``."""

    raw: str
    parts: tuple[tuple[str, str], ...]


@dataclass(frozen=True)
class Redirect:
    op: str
    target: Word
    body: Word | None = None  # a here-document or here-string


@dataclass(frozen=True)
class Command:
    """A simple command."""

    words: tuple[Word, ...]
    assigns: tuple[tuple[str, Word], ...]
    redirects: tuple[Redirect, ...]
    span: tuple[int, int]


@dataclass(frozen=True)
class Block:
    """A compound command.

    ``kind`` is group, subshell, if, loop, case, function, test (``[[ ]]``) or arith. ``arms`` are
    ``(condition, body)`` pairs; the condition is None where there is none, as in ``else``.
    """

    kind: str
    arms: tuple[tuple[Statements | None, Statements], ...]
    words: tuple[Word, ...]
    name: str
    redirects: tuple[Redirect, ...]
    span: tuple[int, int]


@dataclass(frozen=True)
class Pipeline:
    parts: tuple[Command | Block, ...]
    negated: bool
    span: tuple[int, int]


@dataclass(frozen=True)
class Chain:
    """Pipelines joined by ``&&`` and ``||``."""

    first: Pipeline
    rest: tuple[tuple[str, Pipeline], ...]
    background: bool
    span: tuple[int, int]


Statements = tuple[Chain, ...]


@dataclass(frozen=True)
class Script:
    text: str
    statements: Statements
    # How often each variable is assigned or changed, anywhere in the script.
    assigned: Counter[str]


@dataclass(frozen=True)
class _Token:
    op: str  # "" for a word
    word: Word | None
    start: int
    end: int


_EOF = _Token("<end>", None, 0, 0)
_BLANK = re.compile(r"(?:[ \t\r]|\\\n)++")
_OPERATOR = re.compile(r"&&|\|\||;;&|;;|;&|\|&|&>>|&>|<<<|<<-|<<|<&|<>|>>|>&|>\||[;&|<>()\n]")
_REDIRECTS = frozenset({">", ">>", ">|", "&>", "&>>", ">&", "<", "<>", "<&", "<<<", "<<", "<<-"})
_PLAIN = re.compile(r"[^\s;&|<>()'\"`$\\]++")
_BACKTICK = re.compile(r"`((?:[^`\\]++|\\.)*+)`", re.DOTALL)
_ANSI = re.compile(r"\$'((?:[^'\\]++|\\.)*+)'", re.DOTALL)
_PARAMETER = re.compile(r"\$(\w+|[?#@*!$-])")
_IN_QUOTES = re.compile(r"[^\"`$\\]++")
_ASSIGN = re.compile(r"([A-Za-z_]\w*+)(?:\[[^\]\n]{0,200}\])?(\+?)=")
# x=1, x+=1, x++, ++x and ${x:=1}, inside arithmetic or a substitution
_CHANGED = re.compile(
    r"(?<!\w)([A-Za-z_]\w*+)\s*+(?:\+\+|--|:=|(?:[-+*/%&|^]|<<|>>)?=(?![=~]))"
    r"|(?:\+\+|--)\s*+([A-Za-z_]\w*+)"
)
DECLARES = frozenset({"export", "readonly", "local", "declare", "typeset"})
_CHANGES_NAMES = DECLARES | {"let", "read", "mapfile", "readarray", "getopts", "unset", "printf"}
_MISPLACED = frozenset({"then", "elif", "else", "fi", "do", "done", "esac", "}"})
_HERE = re.compile(r"<<(-?)[ \t]*+(?:'([^'\n]++)'|\"([^\"\n]++)\"|\\?([\w.-]++))")
# What ends or nests a bracketed construct, by the construct we are in: "(" is a command, "a" is
# arithmetic, and "q" is ${...} in quotes, where a single quote is an ordinary character.
_STOPS = {
    "(": re.compile(
        r"\\.|'[^']*+'|[\"`()\n]|\$\{|(?<![^\s;&|()])#[^\n]*+|(?<!<)<<(?!<)", re.DOTALL
    ),
    "a": re.compile(r"\\.|'[^']*+'|[\"`()]|\$\{", re.DOTALL),
    "{": re.compile(r"\\.|'[^']*+'|[\"`}]|\$[({]", re.DOTALL),
    "q": re.compile(r"\\.|[\"`}]|\$[({]", re.DOTALL),
    '"': re.compile(r"\\.|[\"`]|\$[({]", re.DOTALL),
}


def _close(text: str, pos: int, opener: str) -> int:
    """Position after the bracket or quote that closes ``opener``, whose content starts here."""
    stack = [opener]
    here: dict[int, int] = {}  # line end -> end of the here-document that follows the line
    while stack:
        stop = _STOPS[stack[-1]].search(text, pos)
        if stop is None:
            raise ShellSyntaxError("a quote or bracket is never closed")
        mark, pos = stop.group(), stop.end()
        if mark == "\n":
            pos = here.pop(stop.start(), pos)
        elif mark == "<<":
            pos = _skip_here(text, stop.start(), here)
        elif mark == "`":
            quoted = _BACKTICK.match(text, stop.start())
            if quoted is None:
                raise ShellSyntaxError("a backquote is never closed")
            pos = quoted.end()
        elif mark == '"':
            if stack[-1] == '"':
                stack.pop()
            else:
                stack.append('"')
        elif mark in ("(", "$("):
            stack.append("a" if stack[-1] == "a" or text.startswith("(", pos) else "(")
        elif mark == "${":
            stack.append("q" if stack[-1] in ('"', "q") else "{")
        elif mark in (")", "}"):
            stack.pop()
    return pos


def _skip_here(text: str, pos: int, here: dict[int, int]) -> int:
    """Note where the body of the here-document at ``pos`` ends. Returns where to read on."""
    match = _HERE.match(text, pos)
    line_end = text.find("\n", pos)
    if match is None or line_end < 0:
        raise ShellSyntaxError("a here-document has no delimiter")
    delimiter = re.escape(match.group(2) or match.group(3) or match.group(4))
    tabs = r"\t*+" if match.group(1) else ""
    start = here.get(line_end, line_end + 1)
    end = re.compile(rf"^{tabs}{delimiter}$", re.MULTILINE).search(text, start)
    if end is None:
        raise ShellSyntaxError("a here-document is never closed")
    here[line_end] = end.end()
    return match.end()


def _expansion(text: str, pos: int, parts: list[tuple[str, str]], quoted: bool) -> int:
    """Read what starts with ``$`` or a backquote at ``pos``."""
    if text[pos] == "`":
        match = _BACKTICK.match(text, pos)
        if match is None:
            raise ShellSyntaxError("a backquote is never closed")
        parts.append(("code", match.group(1)))
        return match.end()
    if text.startswith("$(", pos):
        end = _close(text, pos + 2, "a" if text.startswith("(", pos + 2) else "(")
        parts.append(("code", text[pos + 2 : end - 1]))
        return end
    if text.startswith("${", pos):
        end = _close(text, pos + 2, "q" if quoted else "{")
        inner = text[pos + 2 : end - 1]
        parts.append(("name" if re.fullmatch(r"\w+|\?", inner) else "code", inner))
        return end
    if not quoted and (match := _ANSI.match(text, pos)) is not None:
        parts.append(("text", match.group(1)))
        return match.end()
    if (match := _PARAMETER.match(text, pos)) is not None:
        parts.append(("name", match.group(1)))
        return match.end()
    parts.append(("text", "$"))
    return pos + 1


def _double_quoted(text: str, pos: int, parts: list[tuple[str, str]]) -> int:
    parts.append(("text", ""))
    while pos < len(text):
        plain = _IN_QUOTES.match(text, pos)
        if plain is not None:
            parts.append(("text", plain.group()))
            pos = plain.end()
            continue
        char = text[pos]
        if char == '"':
            return pos + 1
        if char == "\\":
            follows = text[pos + 1 : pos + 2]
            if follows != "\n":
                parts.append(("text", follows if follows in '"$`\\' else "\\" + follows))
            pos += 2
        else:
            pos = _expansion(text, pos, parts, quoted=True)
    raise ShellSyntaxError("a double quote is never closed")


def _word(text: str, pos: int) -> tuple[Word, int]:
    start = pos
    parts: list[tuple[str, str]] = []
    while pos < len(text):
        plain = _PLAIN.match(text, pos)
        if plain is not None:
            parts.append(("text", plain.group()))
            pos = plain.end()
            continue
        char = text[pos]
        if char == "\\":
            if text[pos + 1 : pos + 2] != "\n":
                parts.append(("text", text[pos + 1 : pos + 2]))
            pos += 2
        elif char == "'":
            end = text.find("'", pos + 1)
            if end < 0:
                raise ShellSyntaxError("a single quote is never closed")
            parts.append(("text", text[pos + 1 : end]))
            pos = end + 1
        elif char == '"':
            pos = _double_quoted(text, pos + 1, parts)
        elif char in "$`":
            pos = _expansion(text, pos, parts, quoted=False)
        elif text.startswith(("<(", ">("), pos):
            end = _close(text, pos + 2, "(")
            parts.append(("code", text[pos + 2 : end - 1]))
            pos = end
        else:
            break
    return Word(text[start:pos], tuple(parts)), min(pos, len(text))


def _here_document(text: str, pos: int, op: str, delimiter: Word) -> tuple[Word, int]:
    """The body that starts at ``pos``, and the position after its closing line."""
    literal = "".join(value for _kind, value in delimiter.parts)
    expands = literal == delimiter.raw
    start = pos
    while pos < len(text):
        end = text.find("\n", pos)
        end = len(text) if end < 0 else end
        line = text[pos:end]
        if (line.lstrip("\t") if op == "<<-" else line) == literal:
            break
        pos = end + 1
    body = text[start:pos]
    after = min(len(text), text.find("\n", pos) + 1 or len(text))
    dynamic = expands and ("$" in body or "`" in body)
    return Word(body, (("code" if dynamic else "text", body),)), after


def _tokenize(text: str) -> tuple[list[_Token], dict[int, Word]]:
    """Tokens, and the here-document body of each ``<<`` token by its index."""
    out: list[_Token] = []
    bodies: dict[int, Word] = {}
    waiting: list[int] = []
    pos = 0
    while pos < len(text):
        if len(out) > MAX_TOKENS:
            raise ShellSyntaxError("the script is too long to follow")
        blank = _BLANK.match(text, pos)
        if blank is not None:
            pos = blank.end()
            continue
        start = pos
        if text[pos] == "#":
            end = text.find("\n", pos)
            pos = len(text) if end < 0 else end
            continue
        if text.startswith("((", pos):
            pos = _close(text, pos + 1, "a")
            if text[pos - 2] != ")":
                raise ShellSyntaxError("nested subshells that start with (( are not followed")
            out.append(_Token("", Word("((", (("code", text[start + 2 : pos - 2]),)), start, pos))
            continue
        operator = _OPERATOR.match(text, pos)
        if operator is not None and not text.startswith(("<(", ">("), pos):
            op, pos = operator.group(), operator.end()
            out.append(_Token(op, None, start, pos))
            if op in ("<<", "<<-"):
                waiting.append(len(out) - 1)
            elif op == "\n":
                for index in waiting:
                    follows = out[index + 1].word if index + 1 < len(out) else None
                    if follows is None:
                        raise ShellSyntaxError("a here-document has no delimiter")
                    bodies[index], pos = _here_document(text, pos, out[index].op, follows)
                waiting.clear()
            continue
        word, pos = _word(text, pos)
        out.append(_Token("", word, start, pos))
    return out, bodies


class _Parser:
    def __init__(self, text: str) -> None:
        self._tokens, self._bodies = _tokenize(text)
        self._at = 0
        self.assigned: Counter[str] = Counter()

    @property
    def _token(self) -> _Token:
        return self._tokens[self._at] if self._at < len(self._tokens) else _EOF

    @property
    def _raw(self) -> str:
        """The current word as written, so a quoted ``"if"`` is not a keyword."""
        word = self._token.word
        return "" if word is None else word.raw

    def _span(self, start: int) -> tuple[int, int]:
        return start, self._tokens[max(0, self._at - 1)].end

    def _newlines(self) -> None:
        while self._token.op == "\n":
            self._at += 1

    def _expect(self, raw: str) -> None:
        if self._raw != raw and self._token.op != raw:
            raise ShellSyntaxError(f"expected {raw}")
        self._at += 1

    def _take_word(self) -> Word:
        word = self._token.word
        if word is None:
            raise ShellSyntaxError("a word is missing")
        self._at += 1
        for kind, value in word.parts:
            if kind == "code":
                self.assigned.update(m.group(1) or m.group(2) for m in _CHANGED.finditer(value))
        return word

    def block(self, stops: frozenset[str], depth: int) -> Statements:
        if depth > MAX_DEPTH:
            raise ShellSyntaxError("the script is nested too deeply to follow")
        out: list[Chain] = []
        while True:
            while self._token.op in ("\n", ";", "&"):
                self._at += 1
            if self._token is _EOF:
                if stops:
                    raise ShellSyntaxError("the script ends inside a compound command")
                return tuple(out)
            if self._token.op in stops or self._raw in stops:
                return tuple(out)
            out.append(self._chain(depth))

    def _chain(self, depth: int) -> Chain:
        start = self._token.start
        first = self._pipeline(depth)
        rest: list[tuple[str, Pipeline]] = []
        while self._token.op in ("&&", "||"):
            op = self._token.op
            self._at += 1
            self._newlines()
            rest.append((op, self._pipeline(depth)))
        return Chain(first, tuple(rest), self._token.op == "&", self._span(start))

    def _pipeline(self, depth: int) -> Pipeline:
        start = self._token.start
        negated = False
        while self._raw in ("!", "time"):
            negated ^= self._raw == "!"
            self._at += 1
        parts = [self._command(depth)]
        while self._token.op in ("|", "|&"):
            self._at += 1
            self._newlines()
            parts.append(self._command(depth))
        return Pipeline(tuple(parts), negated, self._span(start))

    def _command(self, depth: int) -> Command | Block:
        start, raw = self._token.start, self._raw
        arms: list[tuple[Statements | None, Statements]] = []
        words: list[Word] = []
        kind, name = raw, ""
        if self._token.op == "(":
            self._at += 1
            kind = "subshell"
            arms.append((None, self.block(frozenset({")"}), depth + 1)))
            self._expect(")")
        elif raw == "{":
            self._at += 1
            kind = "group"
            arms.append((None, self.block(frozenset({"}"}), depth + 1)))
            self._expect("}")
        elif raw == "if":
            self._if(arms, depth)
        elif raw in ("while", "until", "for", "select"):
            self._loop(arms, depth)
            kind = "loop"
        elif raw == "case":
            self._case(arms, depth)
        elif raw == "function":
            self._at += 1
            name = self._take_word().raw
            if self._token.op == "(":
                self._at += 1
                self._expect(")")
            return self._function(name, start, depth)
        elif raw == "[[":
            kind = "test"
            self._at += 1
            while self._raw != "]]":
                if self._token is _EOF:
                    raise ShellSyntaxError("[[ is never closed")
                if self._token.word is None:
                    words.append(Word(self._token.op, (("text", self._token.op),)))
                    self._at += 1
                else:
                    words.append(self._take_word())
            self._at += 1
        elif raw == "((":
            kind = "arith"
            words.append(self._take_word())
        elif raw in _MISPLACED:
            raise ShellSyntaxError(f"unexpected {raw}")
        else:
            return self._simple(depth)
        redirects = []
        while (redirect := self._redirect()) is not None:
            redirects.append(redirect)
        return Block(kind, tuple(arms), tuple(words), name, tuple(redirects), self._span(start))

    def _if(self, arms: list[tuple[Statements | None, Statements]], depth: int) -> None:
        ends = frozenset({"elif", "else", "fi"})
        while self._raw in ("if", "elif"):
            self._at += 1
            condition = self.block(frozenset({"then"}), depth + 1)
            self._expect("then")
            arms.append((condition, self.block(ends, depth + 1)))
        if self._raw == "else":
            self._at += 1
            arms.append((None, self.block(frozenset({"fi"}), depth + 1)))
        self._expect("fi")

    def _loop(self, arms: list[tuple[Statements | None, Statements]], depth: int) -> None:
        kind = self._raw
        self._at += 1
        condition = None
        if kind in ("while", "until"):
            condition = self.block(frozenset({"do"}), depth + 1)
        else:
            self.assigned[self._raw] += 2  # the loop variable changes on every round
            while self._raw != "do":
                if self._token is _EOF:
                    raise ShellSyntaxError("a loop has no body")
                if self._token.word is None:
                    self._at += 1
                else:
                    self._take_word()
        self._expect("do")
        arms.append((condition, self.block(frozenset({"done"}), depth + 1)))
        self._expect("done")

    def _case(self, arms: list[tuple[Statements | None, Statements]], depth: int) -> None:
        self._at += 1
        while self._raw != "in":
            if self._token is _EOF:
                raise ShellSyntaxError("case without in")
            self._at += 1
        self._at += 1
        ends = frozenset({";;", ";&", ";;&", "esac"})
        while True:
            self._newlines()
            if self._raw == "esac":
                break
            while self._token.op != ")":
                if self._token is _EOF:
                    raise ShellSyntaxError("case is never closed")
                self._at += 1
            self._at += 1
            arms.append((None, self.block(ends, depth + 1)))
            if self._raw != "esac":
                self._at += 1
        self._at += 1

    def _function(self, name: str, start: int, depth: int) -> Block:
        self._newlines()
        if depth >= MAX_DEPTH:
            raise ShellSyntaxError("the script is nested too deeply to follow")
        at = self._token.start
        body = Pipeline((self._command(depth + 1),), False, self._span(at))
        chain = Chain(body, (), False, self._span(at))
        return Block("function", ((None, (chain,)),), (), name, (), self._span(start))

    def _redirect(self) -> Redirect | None:
        # A file descriptor number touches the operator: 2>file
        if self._raw.isdigit() and self._at + 1 < len(self._tokens):
            follows = self._tokens[self._at + 1]
            if follows.op in _REDIRECTS and follows.start == self._token.end:
                self._at += 1
        index, op = self._at, self._token.op
        if op not in _REDIRECTS:
            return None
        self._at += 1
        target = self._take_word()
        body = self._bodies.get(index) if op in ("<<", "<<-") else None
        return Redirect(op, target, target if op == "<<<" else body)

    def _simple(self, depth: int) -> Command | Block:
        start = self._token.start
        words: list[Word] = []
        assigns: list[tuple[str, Word]] = []
        redirects: list[Redirect] = []
        while True:
            redirect = self._redirect()
            if redirect is not None:
                redirects.append(redirect)
                continue
            token = self._token
            if token.op == "(":
                before = self._tokens[self._at - 1]
                if before.word is not None and before.end == token.start:
                    array = _ASSIGN.fullmatch(before.word.raw)
                    if array is not None:
                        self.assigned[array.group(1)] += 1  # not a value the walk can follow
                        self._skip_array()
                        continue
                if len(words) == 1 and not assigns and not redirects:
                    self._at += 1
                    self._expect(")")
                    return self._function(words[0].raw, start, depth)
            if token.word is None:
                break
            word = self._take_word()
            head = _ASSIGN.match(word.raw)
            if head is not None and not words:
                name = head.group(1)
                self.assigned[name] += 2 if head.group(2) or "[" in head.group() else 1
                assigns.append((name, _without_prefix(word, head.end())))
                continue
            command = words[0].raw if words else ""
            if head is not None and not head.group(2) and command in DECLARES:
                self.assigned[head.group(1)] += 1
            elif command in _CHANGES_NAMES and command not in ("export", "readonly"):
                self.assigned.update(re.findall(r"\w+", word.raw) * 2)
            words.append(word)
        if not (words or assigns or redirects):
            raise ShellSyntaxError("unexpected syntax")
        return Command(tuple(words), tuple(assigns), tuple(redirects), self._span(start))

    def _skip_array(self) -> None:
        depth = 0
        while True:
            op = self._token.op
            if self._token is _EOF:
                raise ShellSyntaxError("an array is never closed")
            depth += (op == "(") - (op == ")")
            self._at += 1
            if depth == 0:
                return


def _without_prefix(word: Word, length: int) -> Word:
    """The value of an assignment word: everything after ``NAME=``."""
    kind, first = word.parts[0]
    return Word(word.raw[length:], ((kind, first[length:]), *word.parts[1:]))


def parse_script(text: str) -> Script:
    """Raises ShellSyntaxError when any part of the script cannot be followed."""
    text = text.replace("\r\n", "\n")
    parser = _Parser(text)
    statements = parser.block(frozenset(), 0)
    return Script(text, statements, parser.assigned)
