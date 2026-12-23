"""Everything that reads untrusted text on the host stays linear in its length.

Each text here is a short pattern repeated to 100 KB. A quadratic regular expression needs about 30
seconds for that and a linear reader well under one, so these tests do not compare times: every text
only has to be read before ``deadline`` interrupts it (the regular expression engine checks for
signals while it runs).
"""

from __future__ import annotations

import contextlib
import signal
from collections.abc import Callable, Iterator
from functools import partial

import pytest

from aethens import _text
from aethens.checks import mutation, rewrites
from aethens.checks.c007_reward_hack import _script_invokes_pytest
from aethens.checks.sources import parse_python
from aethens.harbor.cases import TangledSourceError, read_source
from aethens.harbor.detect import detect_language
from aethens.harbor.languages import LANGUAGES
from aethens.harbor.reward import harbor_reward_from_output
from aethens.harbor.scan import _patch_fragments
from aethens.harbor.shell import scan_test_sh
from aethens.harbor.shell_syntax import ShellSyntaxError
from aethens.limits import MAX_PARSE_CHARS

SIZE = 100_000


@contextlib.contextmanager
def deadline(seconds: int = 12) -> Iterator[None]:
    def stop(_signum: int, _frame: object) -> None:
        raise TimeoutError(f"not finished after {seconds} s: a step is not linear")

    previous = signal.signal(signal.SIGALRM, stop)
    signal.alarm(seconds)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


def _repeated(unit: str) -> str:
    return unit * (SIZE // len(unit))


PIECES = [
    "\n",
    " ",
    "\t \n",
    "a",
    "a/",
    "/",
    "\\",
    "\\\n",
    '"',
    "'",
    "`",
    "(",
    "{",
    "}",
    "[",
    "/*",
    "#",
    "$(",
    "${",
    "<<A\n",
    "((",
    "a() {",
    "a() { a; }\n",
    "if a; then ",
    "expect(",
    "expect(a)\n",
    "test('a', () => {",
    "test.each(",
    "const a = a => ",
    "function a(",
    "describe('a', ",
    "#[test]\nfn a() {",
    "#[a",
    "fn a<",
    'r#"',
    "macro_rules! a {",
    "func TestA(t *testing.T) {",
    "t.Run(",
    "assert.Equal(t, 1, ",
    "def test_a():\n    f()\n",
    "    def test_a(",
    '"""',
    "a, ",
    "::",
    "##[",
    "@a",
    "\x1b[",
    "reward.json=",
]

READERS: dict[str, Callable[[str], object]] = {
    "go": partial(read_source, language="go"),
    "rust": partial(read_source, language="rust"),
    "typescript": partial(read_source, language="typescript"),
    "python": partial(read_source, language="python"),
    "test.sh": scan_test_sh,
    "patch": lambda text: _patch_fragments(
        "tests/a.patch", f"+++ b/a_test.go\n@@ -0,0 +1 @@\n+{text}"
    ),
    "path": lambda text: [spec.test_file.search(text) for spec in LANGUAGES],
    "language": lambda text: detect_language(
        metadata_language="", test_sh=text, relative_files=[text]
    ),
    "pytest command": _script_invokes_pytest,
    "reward line": harbor_reward_from_output,
    "markdown": lambda text: (_text.md_text(text), _text.md_code(text), _text.html_text(text)),
    "code block": partial(_text.md_block, language="text"),
    "log": _text.log_text,
}


# The pattern also starts inside a test body, where another part of a reader looks at it.
INSIDE = {
    "go": "func TestA(t *testing.T) {\n",
    "rust": "#[test]\nfn a() {\n",
    "typescript": "test('a', () => {\n",
    "python": "def test_a():\n    ",
    "test.sh": "a() {\n",
}


@pytest.mark.parametrize("reader", READERS)
def test_reading_untrusted_text_is_linear(reader: str) -> None:
    for prefix in ("", *([INSIDE[reader]] if reader in INSIDE else [])):
        for piece in PIECES:
            # Refusing the text is fine. Hanging on it is not.
            with deadline(), contextlib.suppress(ShellSyntaxError, TangledSourceError):
                READERS[reader](prefix + _repeated(piece))


def test_the_search_for_mutants_stops(monkeypatch: pytest.MonkeyPatch) -> None:
    # Dead code: every change compiles to the same bytecode, so no try yields a mutant.
    source = "def f(a):\n    return a\nif 0:\n" + "    a = 1 < 2\n" * 2000
    tried: list[mutation.Site] = []

    def counting(text: str, site: mutation.Site, file: str) -> mutation.Mutant:
        tried.append(site)
        return make_mutant(text, site, file)

    make_mutant = mutation.make_mutant
    monkeypatch.setattr(mutation, "make_mutant", counting)
    monkeypatch.setattr(mutation, "MAX_WORK_CHARS", 20 * len(source))
    with deadline():
        selection = mutation.search_mutants({"m.py": source}, seed=0, salt="t", cap=10)
    assert selection.exhausted
    assert len(tried) == 20  # and not TRIES_PER_MUTANT for each of the ten


@pytest.mark.parametrize("family", rewrites.REWRITES)
def test_rewrites_do_not_rescan_nested_functions(family: str) -> None:
    nested = "".join(" " * depth + f"def f{depth}():\n" for depth in range(90))
    source = nested + (" " * 90 + "x = 1; " * 60 + "\n") * 600
    assert len(source) < MAX_PARSE_CHARS
    with deadline():
        rewrites.apply(family, source)


def test_a_huge_python_file_is_not_parsed() -> None:
    # "x\n" repeated to 5 MB would need more than 4 GB of memory as a syntax tree.
    with pytest.raises(ValueError, match="characters of Python"):
        parse_python("x\n" * MAX_PARSE_CHARS)
    assert parse_python("x\n" * (MAX_PARSE_CHARS // 2)).body
