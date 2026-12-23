"""Static structural checks of Harbor verifier files. Does not execute task code."""

from __future__ import annotations

import bisect
import itertools
import re
from collections.abc import Iterable
from dataclasses import dataclass

from aethens.harbor.cases import (
    Case,
    Function,
    Source,
    TangledSourceError,
    assertion_helpers,
    read_source,
)
from aethens.harbor.languages import LANGUAGES, LanguageSpec, is_fixture
from aethens.harbor.loader import TEST_SH, HarborLoad
from aethens.harbor.shell import REWARD_JSON, REWARD_TXT, scan_test_sh
from aethens.harbor.shell_syntax import ShellSyntaxError

_MAX_PATH = 4096  # of a file named in a patch; no longer path can exist
_HUNK = re.compile(r"@@ -\d+(?:,(\d+))? \+\d+(?:,(\d+))? @@")
_NAMES_SHOWN = 4
_REWARD_NAME = re.compile(r"\breward\.(?:txt|json)\b")


@dataclass(frozen=True)
class StaticHit:
    kind: str
    path: str
    detail: str
    severity: str  # error | warning | info


@dataclass(frozen=True)
class HarborScan:
    hits: tuple[StaticHit, ...]
    tests: int  # tests whose bodies were read


@dataclass(frozen=True)
class _Fragment:
    """Source text to read tests from: a file, or what one patch hunk leaves behind."""

    label: str
    spec: LanguageSpec
    text: str
    whole_file: bool
    added: tuple[bool, ...] | None = None  # per line; None: every line is the verifier's own


def _spec_for_path(rel: str) -> LanguageSpec | None:
    """The language of a file that may hold tests.

    Below ``tests/`` any source file may: a runner can be pointed at ``tests/add.js``. Elsewhere
    the file name has to follow the language's test naming. Fixtures are data for other tests.
    """
    if is_fixture(rel):
        return None
    for spec in LANGUAGES:
        if spec.test_file.search(rel) or (rel.startswith("tests/") and rel.endswith(spec.suffixes)):
            return spec
    return None


def _family(spec: LanguageSpec) -> str:
    return "javascript" if spec.name == "typescript" else spec.name


def scan_harbor(loaded: HarborLoad) -> HarborScan:
    hits: list[StaticHit] = []
    unread = [f"{item.path} ({item.reason})" for item in loaded.unread_sources]
    try:
        for kind, detail in _scan_script(loaded):
            hits.append(StaticHit(kind, TEST_SH, detail, "error"))
    except ShellSyntaxError as exc:
        unread.append(f"{TEST_SH} ({exc})")

    fragments: list[_Fragment] = []
    for rel, text in loaded.sources.items():
        if rel.endswith((".patch", ".diff")):
            fragments.extend(_patch_fragments(rel, text))
        elif (spec := _spec_for_path(rel)) is not None:
            fragments.append(_Fragment(rel, spec, text, whole_file=True))

    functions: dict[str, list[Function]] = {}
    read: list[tuple[_Fragment, Source]] = []
    for fragment in fragments:
        try:
            source = read_source(fragment.text, fragment.spec.name, complete=fragment.whole_file)
        except TangledSourceError as exc:
            unread.append(f"{fragment.label} ({exc})")
            continue
        read.append((fragment, source))
        # Only the verifier's own files define helpers. Code under test that happens to raise
        # or panic does not make a test check anything.
        if fragment.label.startswith("tests/") and "/src/" not in fragment.label:
            functions.setdefault(_family(fragment.spec), []).extend(source.functions)
    helpers = {family: assertion_helpers(known) for family, known in functions.items()}

    tests = 0
    # Several hunks of one file are judged together.
    for label, group in itertools.groupby(read, key=lambda item: item[0].label):
        parts = list(group)
        spec = parts[0][0].spec
        known = helpers.get(_family(spec), frozenset())
        cases = [placed for fragment, source in parts for placed in _placed(fragment, source.cases)]
        tests += len(cases)
        whole = all(fragment.whole_file for fragment, _source in parts)
        hits.extend(_case_hits(label, spec, cases, known, whole_file=whole))
    if unread:
        more = f"; and {len(unread) - 8} more" if len(unread) > 8 else ""
        hits.append(
            StaticHit(
                "unread-verifier-file",
                "tests/",
                "these verifier files were not analysed, so nothing is known about them: "
                + "; ".join(unread[:8])
                + more,
                "info",
            )
        )
    return HarborScan(tuple(hits), tests)


def _scan_script(loaded: HarborLoad) -> list[tuple[str, str]]:
    """Whether test.sh can report a failure, following the verifier's other shell scripts."""
    helpers = {
        rel: text
        for rel, text in loaded.sources.items()
        if rel.startswith("tests/") and rel != TEST_SH
    }
    elsewhere: set[str] = set()
    for text in helpers.values():
        named = set(_REWARD_NAME.findall(text))
        if not named and "/logs/verifier" in text and "reward" in text:
            named = {REWARD_TXT, REWARD_JSON}
        elsewhere |= named
    scripts = {rel.rsplit("/", 1)[-1]: text for rel, text in helpers.items() if rel[-3:] == ".sh"}
    return scan_test_sh(loaded.test_sh, elsewhere=frozenset(elsewhere), scripts=scripts)


def _placed(fragment: _Fragment, cases: Iterable[Case]) -> list[tuple[Case, str]]:
    """Each case with a printable position. In a patch, only cases that an added line touches."""
    starts = [0, *(m.end() for m in re.finditer("\n", fragment.text))]
    touched = None
    if fragment.added is not None:
        touched = [0, *itertools.accumulate(int(flag) for flag in fragment.added)]
    out = []
    for case in cases:
        first = bisect.bisect_right(starts, case.start) - 1
        if touched is None:
            out.append((case, f"{case.name} (line {first + 1})"))
            continue
        last = bisect.bisect_right(starts, max(case.start, case.end - 1))
        if touched[min(last, len(touched) - 1)] > touched[first]:
            out.append((case, case.name))
    return out


def _case_hits(
    label: str,
    spec: LanguageSpec,
    cases: list[tuple[Case, str]],
    helpers: frozenset[str],
    *,
    whole_file: bool,
) -> list[StaticHit]:
    """At most one hit per kind for a file, naming the tests.

    A file in which no test can fail checks nothing: an error. When other tests of the file do
    check something, or when only part of the file is visible, the weak ones are a warning.
    """
    checks_something = any(case.skip is None and case.fails_with(helpers) for case, _where in cases)
    weak = "error" if whole_file and not checks_something else "warning"
    kinds = (
        ("skipped-test", "verifier disables or skips a test", "warning"),
        ("always-true", "verifier uses an always-true assertion", weak),
        ("vacuous-test", "test has no assertion", weak),
    )
    by_kind: dict[str, list[str]] = {}
    for case, where in cases:
        if case.skip is not None:
            by_kind.setdefault("skipped-test", []).append(where)
        elif not case.fails_with(helpers):
            kind = "always-true" if case.trivial else "vacuous-test"
            by_kind.setdefault(kind, []).append(where)
    hits = []
    for kind, what, severity in kinds:
        names = by_kind.get(kind)
        if names:
            shown = ", ".join(names[:_NAMES_SHOWN])
            more = f" and {len(names) - _NAMES_SHOWN} more" if len(names) > _NAMES_SHOWN else ""
            hits.append(StaticHit(kind, label, f"{spec.name} {what}: {shown}{more}", severity))
    return hits


def _patch_fragments(rel: str, text: str) -> list[_Fragment]:
    """What each hunk of a patch leaves behind: its context and added lines, in order.

    Context matters. A hunk that only changes a test's first line would otherwise look like a test
    without a body. Hunk sizes come from the ``@@`` header, so a removed line that starts with
    ``--`` is not taken for a file header.
    """
    out: list[_Fragment] = []
    path, new_file = "", False
    lines = text.split("\n")
    index = 0
    while index < len(lines):
        line = lines[index]
        index += 1
        if line.startswith("--- "):
            new_file = line[4:].strip() == "/dev/null"
            continue
        if line.startswith("+++ "):
            path = line[4 : 4 + _MAX_PATH].split("\t", 1)[0].strip().strip('"')
            path = path[2:] if path.startswith(("a/", "b/")) else path
            continue
        header = _HUNK.match(line)
        if header is None or not path:
            continue
        old, new = (int(count[:9]) if count else 1 for count in header.groups())
        kept: list[str] = []
        added: list[bool] = []
        while index < len(lines) and (old > 0 or new > 0):
            mark, body = lines[index][:1], lines[index][1:]
            if mark == "\\":
                index += 1
                continue
            if mark not in ("+", "-", " ", ""):
                break
            index += 1
            if mark != "+":
                old -= 1
            if mark != "-":
                new -= 1
                kept.append(body)
                added.append(mark == "+")
        spec = _spec_for_path(path)
        if spec is not None and any(added):
            out.append(
                _Fragment(
                    f"{rel}:{path}",
                    spec,
                    "\n".join(kept) + "\n",
                    whole_file=new_file,
                    added=(*added, False),
                )
            )
    return out
