"""Find the tests in a source file and decide, statically, whether each one can fail.

The question for every test is "is there anything in it that could make it fail?", not "are its
assertions good?". The answer is cautious in one direction: anything that might be an assertion
counts as one, such as a helper called ``check_output``, a Go helper that is handed ``t``, or a
``?`` in a Rust test that returns a Result. A false alarm on a sound verifier costs more than a
missed weak test. Python is read with ``ast``. The other languages are read by matching brackets,
after ``aethens.harbor.lexer`` has blanked comments and strings.

Input is hostile: nothing here recurses with the input or rescans it once per test.
"""

from __future__ import annotations

import ast
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field

from aethens.harbor.lexer import closing, code_only, outermost
from aethens.limits import MAX_PARSE_CHARS


@dataclass(frozen=True)
class Case:
    """One test. Offsets are into the text it was read from."""

    name: str
    start: int
    end: int
    can_fail: bool
    # It has assertions, and every one of them is true whatever the solution does.
    trivial: bool = False
    # Offset of a skip that always applies. A conditional skip is normal and is not recorded.
    skip: int | None = None
    # For a test that cannot fail by itself: the names it uses, one of which may be a helper.
    uses: frozenset[str] = field(default=frozenset(), repr=False)

    def fails_with(self, helpers: frozenset[str]) -> bool:
        """Whether the test can fail, given the names of functions that can fail a test."""
        return self.can_fail or not self.uses.isdisjoint(helpers)


class TangledSourceError(ValueError):
    """Bodies nested so deeply that reading each of them would take quadratic time."""


class _Budget:
    """Limits the total length of the bodies looked at.

    Real files stay below 4 times their own length (12,000 files of Go, Rust and TypeScript).
    """

    def __init__(self, code: str) -> None:
        self._left = 10 * len(code) + 100_000

    def spend(self, amount: int) -> None:
        self._left -= amount
        if self._left < 0:
            raise TangledSourceError("test bodies are nested too deeply to read")


@dataclass(frozen=True)
class Function:
    """A function defined in a verifier file, as a possible assertion helper."""

    name: str
    can_fail: bool
    uses: frozenset[str]


# Names that announce a check. Only at the start: isValid() and stringsEqual() return a value.
_CHECKS = (
    r"(?:assert|check|verif|expect|validat|ensure|must|should|compar|requir|raises|warns|fail)"
)
_LITERAL = r"(?:true|false|null|nil|None|-?\d+(?:\.\d+)?|\"[^\"\n]{0,200}\"|'[^'\n]{0,200}')"
_IDENTIFIER = re.compile(r"[A-Za-z_$][\w$]*+")


def _used_names(code: str) -> frozenset[str]:
    """Every identifier. A helper is often passed on instead of called: ``each(checkRow)``."""
    return frozenset(_IDENTIFIER.findall(code))


def _line_starts(text: str) -> list[int]:
    return [0, *(match.end() for match in re.finditer("\n", text))]


@dataclass(frozen=True)
class _Reader:
    """What the bracket-based languages need: how to find tests, functions and assertions."""

    fails: re.Pattern[str]
    trivial: re.Pattern[str]


def _judge(
    reader: _Reader, text: str, code: str, start: int, end: int
) -> tuple[bool, bool, frozenset[str]]:
    """``(can_fail, trivial, uses)`` for the test body ``[start, end)``."""
    body = code[start:end]
    if reader.fails.search(body) is None:
        return False, False, _used_names(body)
    # Take out the assertions that are true by construction and ask again. A match counts only
    # where the code has the same text: inside a string or a comment it is blank there.
    kept, last = [], start
    for match in reader.trivial.finditer(text, start, end):
        if code[match.start()] == text[match.start()]:
            kept += [code[last : match.start()], " "]
            last = match.end()
    if not kept:
        return True, False, frozenset()
    rest = "".join([*kept, code[last:end]])
    if reader.fails.search(rest) is not None:
        return True, False, frozenset()
    return False, True, _used_names(rest)


# --- Go ---------------------------------------------------------------------------------------

_GO_TEST = re.compile(
    r"\bfunc\s+((?:Test|Fuzz)\w*)\s*\(\s*(\w+)\s+\*\s*(?:\w+\s*\.\s*)?[TF]\s*\)\s*\{"
)
_GO_FUNC = re.compile(r"\bfunc\s+(?:\([^)\n]{0,200}\)\s*)?(\w+)\s*(?:\[[^\]\n]{0,200}\]\s*)?\(")
_GO_HANDLE = re.compile(r"(\w+)\s+(?:\*\s*)?(?:\w+\s*\.\s*)?(?:T|TB|F)\b(?=\s*[,)])")
_GO_FAILS = (
    r"(?<![\w.])(?!\w*[eE]rr\b)\w+(?:\s*\.\s*T\(\))?\s*\.\s*"
    r"(?:Errorf?|Fatalf?|Fail|FailNow)\s*\("
    r"|\bpanic\s*\(|\bos\s*\.\s*Exit\s*\(|\blog\s*\.\s*(?:Fatal|Panic)\w*\s*\("
    # A subtest given as a value, not written inline: its body is somewhere else.
    r"|\.\s*Run\s*\([^,\n]{0,200},\s*(?!func\b)\w"
)
_GO_TRIVIAL = re.compile(
    r"\b(?:assert|require)\s*\.\s*(?:True\s*\(\s*\w+\s*,\s*true|False\s*\(\s*\w+\s*,\s*false"
    rf"|(?:Equal|EqualValues|Exactly)\s*\(\s*\w+\s*,\s*(?P<a>{_LITERAL})\s*,\s*(?P=a))(?=\s*[,)])"
)
_RETURN = re.compile(r"\breturn\b")
_GO_SKIP = re.compile(r"\.\s*Skip(?:Now|f)?\s*\(")


def _go_reader(handles: Iterable[str]) -> _Reader:
    # Any function that is handed the *testing.T can fail the test: testify, gomega, a suite
    # runner, a helper in another file.
    names = "|".join(sorted({re.escape(h) for h in handles if h != "_"}))
    passed = rf"|[(,]\s*(?:{names})\s*(?=[,)])" if names else ""
    return _Reader(re.compile(_GO_FAILS + passed), _GO_TRIVIAL)


def _go_plain(code: str) -> str:
    # interface{} and struct{} in a signature would be taken for the start of the body.
    return re.sub(r"\b(?:interface|struct)\s*\{\s*\}", lambda m: " " * len(m.group()), code)


def _go_cases(text: str, code: str) -> list[Case]:
    code = _go_plain(code)
    found = list(_GO_TEST.finditer(code))
    ends = closing(code, {m.end() - 1 for m in found})
    budget = _Budget(code)
    cases = []
    for match in found:
        end = ends.get(match.end() - 1)
        if end is None:
            continue
        budget.spend(end - match.end())
        body = code[match.end() : end]
        reader = _go_reader({match.group(2), *_GO_HANDLE.findall(body)})
        can_fail, trivial, uses = _judge(reader, text, code, match.end(), end)
        skip = _GO_SKIP.search(outermost(body))
        if skip is not None and _RETURN.search(body, 0, skip.start()):
            skip = None  # switch runtime.GOOS { case "linux": ...; return }; t.Skip(...)
        cases.append(
            Case(
                name=match.group(1),
                start=match.start(),
                end=end,
                can_fail=can_fail,
                trivial=trivial,
                skip=match.end() + skip.start() if skip else None,
                uses=uses,
            )
        )
    return cases


# --- Rust -------------------------------------------------------------------------------------

_RUST_FN = re.compile(r"\bfn\s+(\w+)")
_RUST_MACRO = re.compile(r"\bmacro_rules\s*!\s*(\w+)")
_RUST_IS_TEST = re.compile(
    r"#\[\s*(?:\w+\s*::\s*)*(?:test|rstest|test_case|wasm_bindgen_test|quickcheck)\b"
)
_RUST_IGNORED = re.compile(r"#\[\s*ignore\b")
_RUST_CAN_PANIC = re.compile(r"#\[\s*should_panic\b")
_RUST_FAILS = re.compile(
    # A macro that is not known to be harmless may assert: assert_eq!, prop_assert!, a local one.
    r"\b(?!(?:e?print(?:ln)?|format(?:_args)?|vec|write(?:ln)?|dbg|matches|concat|stringify|env"
    r"|option_env|include\w*|line|file|column|module_path|cfg|thread_local|json|info|debug|warn"
    r"|error|trace|log|span|\w*map|\w*set|macro_rules)\s*!)[A-Za-z_]\w*\s*!(?=\s*[(\[{])"
    r"|\.\s*(?:unwrap|expect)(?:_err|_none)?\s*\("
    r"|\bErr\s*\(|\bprocess\s*::\s*exit\s*\(|\btrybuild\b|\bloom\s*::\s*model\b"
    rf"|\b_*{_CHECKS}\w*\s*(?:::\s*<[^{{}}\n]{{0,200}}>\s*)?\("
    r"|\b(?:test|run)_\w*\s*\("
)
_RUST_QUESTION = re.compile(r"\?\s*[;.),\n}]")
_RUST_TRIVIAL = re.compile(
    r"\b(?:debug_)?assert\s*!\s*\(\s*true(?=\s*[,)])"
    rf"|\b(?:debug_)?assert_eq\s*!\s*\(\s*(?P<a>{_LITERAL})\s*,\s*(?P=a)(?=\s*[,)])"
)
_RUST = _Reader(_RUST_FAILS, _RUST_TRIVIAL)


def _rust_functions(code: str) -> Iterator[tuple[re.Match[str], str, int, int]]:
    """``(match, attributes, body start, body end)`` for every function with a complete body."""
    found = []
    for match in _RUST_FN.finditer(code):
        opens = code.find("{", match.end(), match.end() + 2000)
        if opens >= 0 and code.find(";", match.end(), opens) < 0:
            found.append((match, opens))
    ends = closing(code, {opens for _match, opens in found})
    budget = _Budget(code)
    for match, opens in found:
        if opens not in ends:
            continue
        budget.spend(ends[opens] - opens)
        # Attributes and visibility: everything since the previous item ended.
        before = code[max(0, match.start() - 2000) : match.start()]
        attributes = before[max(before.rfind(mark) for mark in ";{}") + 1 :]
        yield match, attributes, opens + 1, ends[opens]


def _rust_cases(text: str, code: str) -> list[Case]:
    cases = []
    for match, attributes, start, end in _rust_functions(code):
        if not _RUST_IS_TEST.search(attributes):
            continue
        can_fail, trivial, uses = _judge(_RUST, text, code, start, end)
        signature = code[match.end() : start]
        if not trivial and not can_fail:
            can_fail = _RUST_CAN_PANIC.search(attributes) is not None or (
                "->" in signature and _RUST_QUESTION.search(code, start, end) is not None
            )
        ignored = _RUST_IGNORED.search(attributes)
        first = match.start() - len(attributes)
        cases.append(
            Case(
                name=match.group(1),
                start=match.start(),
                end=end,
                can_fail=can_fail,
                trivial=trivial,
                skip=first + ignored.start() if ignored else None,
                uses=uses,
            )
        )
    return cases


# --- JavaScript and TypeScript ----------------------------------------------------------------

_JS_CHAIN = r"((?:\s*\.\s*\w+){0,5})"
_JS_TEST = re.compile(
    rf"(?<![\w.$])(?:(Deno)\s*\.\s*test|(test|it|specify|xit|xtest|xspecify)){_JS_CHAIN}"
    r"(\s*`[^`]*+`)?\s*\("
)
_JS_SUITE = re.compile(
    rf"(?<![\w.$])(describe|context|suite|xdescribe|xcontext){_JS_CHAIN}\s*\(\s*[\"'`]"
)
_JS_TITLE = re.compile(r"\s*(?:[\"'`]|[\w.$]+\s*,)")
_JS_SKIP_OPTION = re.compile(r",\s*\{[^{}]{0,300}\b(?:skip|todo)\s*:\s*(?:true\b|[\"'`])")
_JS_INLINE = re.compile(r"=>|\bfunction\b")
_JS_FUNC = re.compile(
    r"\bfunction\s*\*?\s*([\w$]+)\s*(?:<[^(){}]{0,300}>\s*)?(?=\()"
    r"|\b(?:const|let|var)\s+([\w$]+)\s*(?::[^=\n]{0,200})?=\s*(?:async\b\s*)?"
    r"(?:function\b[^(\n]{0,80}(?=\()|(?:<[^(){}]{0,300}>\s*)?(?=\()|[\w$]+\s*(?==>))"
)
_JS_ARROW = re.compile(r"\s*(?::[^\n]{0,200}?)?=>\s*")
_JS_FAILS = re.compile(
    # expect(x) alone checks nothing: a matcher has to follow it.
    r"\.\s*to[A-Z]\w*\s*\(|\)\s*\.\s*(?:not\s*\.\s*)?(?:to|be|have|deep|and|equals?|eql?|include"
    r"|contain|exist|match|throws?|satisfy|resolves|rejects|not)\b"
    r"|\bexpect\s*\.\s*(?:assertions|hasAssertions|fail|unreachable)\s*\("
    r"|\b(?:expectTypeOf|assertType|expectType)\b"
    r"|(?<![\w$])assert\w*\s*[.(<]"
    # node:assert functions imported by name
    r"|(?<![\w.$])(?:(?:not)?(?:[sS]trict|[dD]eep|[dD]eepStrict)?[eE]qual|ok|throws|doesNotThrow"
    r"|rejects|doesNotReject|ifError|match|doesNotMatch|fail)\s*\("
    # ava, tape, tap and node:test contexts
    r"|(?<![\w.$])t\s*\.\s*(?:is|not|like|true|false|truthy|falsy|regex|snapshot|pass|assert|ok"
    r"|same|error|end|plan|expect|\w*(?:[eE]qual|[tT]hrows|[mM]atch|[rR]ejects|[rR]esolves)\w*)\b"
    r"|\.\s*(?:should|expect|verify)\s*[.(]|\bshould\s*[.(]"
    r"|\bthrow\b|\breject\s*\(|\bprocess\s*\.\s*exit\s*\("
    # done(error), or done handed on: the test fails when it is called with an error or never
    r"|\bdone\s*\(\s*[^)\s]|[(,]\s*done\s*[,)]"
    # child processes that throw when the command fails
    r"|\bexec(?:Sync|File|FileSync|a)\b"
    rf"|(?<![\w.$])_*(?!expect\s*\(){_CHECKS}\w*\s*\("
)
_JS_TRIVIAL = re.compile(
    rf"\bexpect\s*\(\s*(?P<a>{_LITERAL})\s*\)\s*\.\s*(?:to\s*\.\s*)?(?:deep\s*\.\s*)?"
    r"(?:be|toBe|toEqual|toStrictEqual|equal|equals|eql|eq)\s*\(\s*(?P=a)\s*\)"
    r"|\bexpect\s*\(\s*(?:true|[1-9]\d{0,9})\s*\)\s*\.\s*"
    r"(?:(?:toBeTruthy|toBeDefined)\s*\(\s*\)|to\s*\.\s*be\s*\.\s*(?:true|ok)\b)"
    r"|\bexpect\s*\(\s*false\s*\)\s*\.\s*(?:toBeFalsy\s*\(\s*\)|to\s*\.\s*be\s*\.\s*false\b)"
    r"|\b(?:assert|t)(?:\s*\.\s*(?:ok|true|truthy|isTrue))?\s*\(\s*(?:true|1)(?=\s*[,)])"
    rf"|\b(?:assert|t)\s*\.\s*\w*(?:[eE]qual|is)\w*\s*\(\s*(?P<b>{_LITERAL})\s*,\s*(?P=b)"
    r"(?=\s*[,)])"
    r"|\bt\s*\.\s*pass\s*\("
)
_JS = _Reader(_JS_FAILS, _JS_TRIVIAL)
_JS_AGAIN = re.compile(r"\)\s*(?=\()")
_JS_EXPECT = re.compile(r"\bexpect\s*(?=\()")
_JS_CURRIED = frozenset({"each", "skipIf", "runIf", "for"})


def _js_words(chain: str) -> set[str]:
    return set(re.findall(r"\w+", chain))


def _has_comma(code: str, start: int, end: int) -> bool:
    """Whether the bracket at ``start`` that closes at ``end`` holds more than one argument."""
    depth = 0
    for match in re.compile(r"[()\[\]{},]").finditer(code, start, end):
        if match.group() == ",":
            if depth == 1:
                return True
        else:
            depth += 1 if match.group() in "([{" else -1
    return False


def _js_cases(text: str, code: str) -> list[Case]:
    found = list(_JS_TEST.finditer(code))
    suites = list(_JS_SUITE.finditer(code))
    # it.each([...])("name", fn): the second pair of parentheses is the test.
    calls = {m.end() - 1 for m in found} | {m.end() for m in _JS_AGAIN.finditer(code)}
    calls |= {m.end() for m in _JS_EXPECT.finditer(code)}
    ends = closing(code, calls)
    budget = _Budget(code)
    cases = [
        Case(
            name=suite.group(1),
            start=suite.start(),
            end=suite.end(),
            can_fail=True,
            skip=suite.start(),
        )
        for suite in suites
        if suite.group(1).startswith("x") or "skip" in _js_words(suite.group(2))
    ]
    for match in found:
        start = match.end() - 1
        end = ends.get(start)
        words = _js_words(match.group(3))
        if end is not None and words & _JS_CURRIED and match.group(4) is None:
            again = _JS_AGAIN.match(code, end)
            if again is None:
                continue
            start = again.end()
            end = ends.get(start)
        if end is None or not _JS_TITLE.match(code, start + 1):
            continue  # cut off, or some other function called test() or it()
        budget.spend(end - start)
        titled = code[start + 1 : start + 40].lstrip()[:1] in ("'", '"', "`")
        inline = _JS_INLINE.search(code, start, end)
        # Options stand before the function. Inside it, { todo: true } can be anything.
        options = min(inline.start() if inline else end, start + 600)
        skipped = titled and (
            (match.group(2) or "").startswith("x")
            or bool(words & {"skip", "todo"})
            or _JS_SKIP_OPTION.search(code, start, options) is not None
        )
        if inline is None:
            # test("name", helper): the body is elsewhere. test("name"): nothing to run.
            can_fail, trivial = True, False
            uses: frozenset[str] = frozenset()
        else:
            can_fail, trivial, uses = _judge(_JS, text, code, start, end)
            if not can_fail and not trivial:
                # The "unexpected" library: expect(value, "to equal", other)
                expects = [m.end() for m in _JS_EXPECT.finditer(code, start, end)]
                can_fail = any(_has_comma(code, at, ends.get(at, at)) for at in expects)
        title = text[start + 1 : start + 81].strip().split("\n", 1)[0]
        cases.append(
            Case(
                name=title.split(",", 1)[0].strip("\"'` "),
                start=match.start(),
                end=end,
                can_fail=can_fail,
                trivial=trivial,
                skip=match.start() if skipped else None,
                uses=uses,
            )
        )
    return cases


# --- Python -----------------------------------------------------------------------------------

_PY_CHECK_NAME = re.compile(
    rf"_*(?:{_CHECKS}|snapshot|testmod|testfile|run_path|run_module|exec$|exit$|_exit$)",
    re.IGNORECASE,
)
_PY_DEF = re.compile(r"^([ \t]*)(?:async[ \t]+)?def[ \t]+(test\w*)[ \t]*\(", re.MULTILINE)
_PY_TEXT_FAILS = re.compile(
    r"\bassert\b|\braise\b|\byield\b|\bexec\s*\(|\bcheck\s*=\s*True\b"
    rf"|(?<![\w])_*{_CHECKS}\w*\s*\("
)

_PyFunc = ast.FunctionDef | ast.AsyncFunctionDef


def _py_name(node: ast.AST) -> str:
    """The last identifier of a call or decorator: ``pytest.mark.skip(...)`` -> ``skip``."""
    if isinstance(node, ast.Call):
        node = node.func
    if isinstance(node, ast.Attribute):
        return node.attr
    return node.id if isinstance(node, ast.Name) else ""


def _py_always_true(node: ast.AST) -> bool:
    """An assertion that holds whatever the solution does."""
    if isinstance(node, ast.Assert):
        test = node.test
        if isinstance(test, ast.Constant):
            return bool(test.value)
        if isinstance(test, ast.Tuple):  # assert (x, "message") tests the tuple
            return bool(test.elts)
        if isinstance(test, ast.Compare) and len(test.ops) == 1:
            left, right = test.left, test.comparators[0]
            return (
                isinstance(test.ops[0], (ast.Eq, ast.Is))
                and isinstance(left, ast.Constant)
                and isinstance(right, ast.Constant)
                and type(left.value) is type(right.value)
                and left.value == right.value
            )
        return False
    if isinstance(node, ast.Call):
        name, args = _py_name(node), node.args
        if name == "assertTrue" and args and isinstance(args[0], ast.Constant):
            return bool(args[0].value)
        if name == "assertEqual" and len(args) >= 2:
            a, b = args[0], args[1]
            return (
                isinstance(a, ast.Constant)
                and isinstance(b, ast.Constant)
                and type(a.value) is type(b.value)
                and a.value == b.value
            )
    return False


def _py_can_fail(node: ast.AST) -> bool:
    if isinstance(node, (ast.Assert, ast.Raise, ast.Yield, ast.YieldFrom)):
        return True
    if isinstance(node, (ast.Import, ast.ImportFrom)):
        return True  # an import inside a test checks that the module is there
    if not isinstance(node, ast.Call):
        return False
    name = _py_name(node)
    if _PY_CHECK_NAME.match(name):
        return True
    if name in ("simplefilter", "filterwarnings") and node.args:
        first = node.args[0]
        return isinstance(first, ast.Constant) and first.value == "error"
    return any(
        k.arg == "check" and isinstance(k.value, ast.Constant) and k.value.value is True
        for k in node.keywords
    )


def _py_judge(func: _PyFunc) -> tuple[bool, bool, frozenset[str]]:
    trivial, uses = False, set()
    for node in ast.walk(func):
        if _py_always_true(node):
            trivial = True
        elif _py_can_fail(node):
            return True, False, frozenset()
        elif isinstance(node, ast.Name):
            uses.add(node.id)
        elif isinstance(node, ast.Attribute):
            uses.add(node.attr)
    return False, trivial, frozenset(uses)


def _py_returns_value(func: _PyFunc) -> bool:
    return any(isinstance(n, ast.Return) and not _py_none(n.value) for n in ast.walk(func))


def _py_none(node: ast.expr | None) -> bool:
    return node is None or (isinstance(node, ast.Constant) and node.value is None)


def _py_skip_marker(node: ast.expr) -> bool:
    """A decorator or ``pytestmark`` value that always skips."""
    if isinstance(node, (ast.List, ast.Tuple)):
        return any(_py_skip_marker(item) for item in node.elts)
    name = _py_name(node)
    if name == "skip":
        return True
    condition = node.args[0] if isinstance(node, ast.Call) and node.args else None
    if not isinstance(condition, ast.Constant):
        return False
    return (name in ("skipif", "skipIf") and bool(condition.value)) or (
        name == "skipUnless" and not condition.value
    )


def _py_skip_statement(body: list[ast.stmt]) -> ast.stmt | None:
    """A skip that is always reached: not under an ``if``, and with no ``return`` before it."""
    for statement in body:
        value: ast.AST | None = None
        if isinstance(statement, ast.Expr):
            value = statement.value
            names = {"skip", "skipTest"}
        elif isinstance(statement, ast.Raise):
            value = statement.exc
            names = {"SkipTest", "Exception"}
        if value is None:
            if any(isinstance(node, ast.Return) for node in ast.walk(statement)):
                return None
            continue
        name = _py_name(value)
        if name in names and (name != "Exception" or "skip" in ast.dump(value)[:200]):
            return statement
    return None


def _py_functions(tree: ast.Module) -> Iterator[tuple[_PyFunc, ast.expr | None]]:
    """``(function, skip marker on its class)`` for module-level functions and methods."""
    pending: list[tuple[list[ast.stmt], ast.expr | None]] = [(tree.body, None)]
    while pending:
        body, inherited = pending.pop()
        for node in body:
            if isinstance(node, ast.ClassDef):
                marker = next((d for d in node.decorator_list if _py_skip_marker(d)), inherited)
                pending.append((node.body, marker))
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                yield node, inherited


def _py_is_test(func: _PyFunc) -> bool:
    fixture = any(_py_name(d).endswith("fixture") for d in func.decorator_list)
    return func.name.startswith("test") and not fixture


def _python_cases(text: str, tree: ast.Module) -> list[Case]:
    starts = _line_starts(text)

    def at(line: int) -> int:
        return starts[min(line, len(starts)) - 1]

    module_skip: ast.AST | None = _py_skip_statement(tree.body)
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == "pytestmark" for t in node.targets
        ):
            module_skip = module_skip or (node if _py_skip_marker(node.value) else None)
    cases = []
    called = {_py_name(node) for node in ast.walk(tree) if isinstance(node, ast.Call)}
    for func, on_class in _py_functions(tree):
        if not _py_is_test(func):
            continue
        can_fail, trivial, uses = _py_judge(func)
        if not can_fail and func.name in called and _py_returns_value(func):
            can_fail, trivial = True, False  # a script: sys.exit(0 if test_answer() else 1)
        skip = (
            next((d for d in func.decorator_list if _py_skip_marker(d)), None)
            or on_class
            or _py_skip_statement(func.body)
            or module_skip
        )
        end = func.end_lineno or func.lineno
        cases.append(
            Case(
                name=func.name,
                start=at(func.lineno),
                end=at(end + 1) if end < len(starts) else len(text),
                can_fail=can_fail,
                trivial=trivial,
                skip=at(getattr(skip, "lineno", func.lineno)) if skip is not None else None,
                uses=uses,
            )
        )
    return cases


def _python_text_cases(text: str, *, complete: bool) -> list[Case]:
    """For text ``ast`` cannot take: a patch hunk, Python 2, a huge file. Bodies by indentation.

    In a hunk, a body that runs to the end of the text may be cut off, so it is left out.
    """
    code = code_only(text, "python")
    lines = code.splitlines(keepends=True)
    offsets = [0]
    for line in lines:
        offsets.append(offsets[-1] + len(line))
    cases = []
    index = 0
    while index < len(lines):
        match = _PY_DEF.match(lines[index])
        if match is None:
            index += 1
            continue
        first, indent = index, len(match.group(1).expandtabs())
        index += 1
        while index < len(lines):
            line = lines[index]
            stripped = line.strip()
            if (
                stripped
                and stripped[0] not in ")]}"
                and len(line.expandtabs()) - len(line.expandtabs().lstrip()) <= indent
            ):
                break
            index += 1
        if index == len(lines) and not complete:
            break
        body = code[offsets[first] + match.end() : offsets[index]]
        cases.append(
            Case(
                name=match.group(2),
                start=offsets[first],
                end=offsets[index],
                can_fail=_PY_TEXT_FAILS.search(body) is not None,
                uses=_used_names(body),
            )
        )
    return cases


# --- entry points -----------------------------------------------------------------------------

_BRACKETED: dict[str, Callable[[str, str], list[Case]]] = {
    "go": _go_cases,
    "rust": _rust_cases,
    "javascript": _js_cases,
    "typescript": _js_cases,
}


@dataclass(frozen=True)
class Source:
    """What one piece of source text defines: tests, and functions a test could use to assert."""

    cases: tuple[Case, ...]
    functions: tuple[Function, ...]


def _parse_python(text: str) -> ast.Module | None:
    if len(text) > MAX_PARSE_CHARS:
        return None
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def read_source(text: str, language: str, *, complete: bool = True) -> Source:
    """Read every test whose whole body is there. Raises TangledSourceError."""
    if language == "python":
        tree = _parse_python(text)
        if tree is None:
            return Source(tuple(_python_text_cases(text, complete=complete)), ())
        cases, functions = _python_cases(text, tree), _py_helpers(tree)
    else:
        code = code_only(text, language)
        cases, functions = _BRACKETED[language](text, code), _bracketed_helpers(code, language)
    return Source(tuple(sorted(cases, key=lambda case: case.start)), tuple(functions))


def _py_helpers(tree: ast.Module) -> list[Function]:
    out = []
    for func, _marker in _py_functions(tree):
        can_fail, _trivial, uses = _py_judge(func)
        out.append(Function(func.name, can_fail, uses))
    return out


def _bracketed_helpers(code: str, language: str) -> list[Function]:
    if language == "rust":
        bodies = [(m.group(1), start, end) for m, _attributes, start, end in _rust_functions(code)]
        bodies += _braced(code, _RUST_MACRO)
        fails = _RUST_FAILS
    elif language == "go":
        code = _go_plain(code)
        bodies, fails = _braced(code, _GO_FUNC), re.compile(_GO_FAILS)
    else:
        bodies, fails = _js_functions(code), _JS_FAILS
    budget = _Budget(code)
    out = []
    for name, start, end in bodies:
        budget.spend(end - start)
        can_fail = fails.search(code, start, end) is not None
        uses = frozenset() if can_fail else _used_names(code[start:end])
        out.append(Function(name, can_fail, uses))
    return out


def _braced(code: str, pattern: re.Pattern[str]) -> list[tuple[str, int, int]]:
    """``(name, start, end)`` of the ``{ }`` after each match."""
    found = [
        (m.group(1), opens)
        for m in pattern.finditer(code)
        if (opens := code.find("{", m.end(), m.end() + 2000)) >= 0
    ]
    ends = closing(code, {opens for _name, opens in found})
    return [(name, opens, ends[opens]) for name, opens in found if opens in ends]


def _js_functions(code: str) -> list[tuple[str, int, int]]:
    heads = [(m.group(1) or m.group(2), m.end()) for m in _JS_FUNC.finditer(code)]
    lists = closing(code, {at for _name, at in heads if code[at] == "("})
    starts: list[tuple[str, int]] = []
    for name, at in heads:
        after = lists.get(at, -1) + 1 if code[at] == "(" else at
        if after <= 0:
            continue
        arrow = _JS_ARROW.match(code, after)
        opens = arrow.end() if arrow else code.find("{", after, after + 2000)
        if 0 <= opens < len(code):
            starts.append((name, opens))
    ends = closing(code, {opens for _name, opens in starts if code[opens] in "({["})
    out = []
    for name, opens in starts:
        end = ends.get(opens)
        if end is None and code[opens] not in "({[":
            line = code.find("\n", opens, opens + 2000)  # x => expect(x).toBe(1)
            end = line if line >= 0 else min(len(code), opens + 2000)
        if end is None:
            continue
        # function f(): { ok: boolean } { ... }: the first braces are the return type.
        if (body := re.compile(r"\}\s*\{").match(code, end)) is not None:
            end = min(len(code), body.end() + 5000)
        out.append((name, opens, end))
    return out


def assertion_helpers(functions: Iterable[Function]) -> frozenset[str]:
    """Names of functions that can fail a test, directly or through another function."""
    known = list(functions)
    failing = {f.name for f in known if f.can_fail}
    for _round in range(5):
        more = {f.name for f in known if f.name not in failing and not failing.isdisjoint(f.uses)}
        if not more:
            break
        failing |= more
    return frozenset(failing)
