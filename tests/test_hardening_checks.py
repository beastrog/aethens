"""The source files and patches of a task, which the checks parse on the host. No Docker.

They may be hostile, or merely old. Neither may stop an audit, hang it or bend its result.
"""

from __future__ import annotations

import ast
import os
import subprocess
import sys
import time
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest

from aethens.adapters import load_task
from aethens.checks import (
    C003LabeledCandidates,
    C004MutationProbes,
    C006OverSpecified,
    C007RewardHacking,
    CheckContext,
    rewrites,
)
from aethens.checks.base import Check, hash_seed, overlay_dir, short_diff
from aethens.checks.c007_reward_hack import build_probes
from aethens.checks.mutation import Mutant, Site, make_mutant, search_mutants, select_mutants
from aethens.checks.patch_hunks import (
    gold_patch_files,
    parse_patch,
    patch_hunk_candidates,
    render_patch,
)
from aethens.checks.sources import decode_python, python_lines
from aethens.models import Budget, Task
from aethens.probes import ProbeError, one_mutant, partial_gold, read_gold
from aethens.runner import RunResult, RunSpec
from fakes import FakeRunner, overlay_name, result

GOLD = (
    "def clamp(a, b):  # the smaller one\n    low = a\n    if low > b:\n        return b\n"
    "    return low\n"
)


def _task(tmp_path: Path, gold: dict[str, bytes], tests: bytes = b"import unittest\n") -> Task:
    root = tmp_path / "task"
    files = {
        "task.yaml": (
            b"schema: aethens-task/v1\nid: t\nlanguage: python\nstatement: statement.md\n"
            b"starter: starter\ntests: tests\ngold: gold\n"
            b'verifier: ["python", "-m", "unittest", "discover", "-s", "tests"]\n'
        ),
        "statement.md": b"# t\n",
        "starter/m.py": b"def clamp(a, b):\n    raise NotImplementedError\n",
        "tests/test_m.py": tests,
        **{f"gold/{name}": data for name, data in gold.items()},
    }
    for name, data in files.items():
        path = root / os.fsdecode(name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
    return load_task(root)


def _ctx(runner: FakeRunner, budget: Budget = Budget.STANDARD) -> CheckContext:
    return CheckContext(runner=runner, seed=3, budget=budget)


def _starter_fails(spec: RunSpec, _i: int) -> RunResult:
    return result(1 if overlay_name(spec) == "starter" else 0)


# --- source files that are not plain UTF-8 -----------------------------------------------------

EURO = "#!/usr/bin/python\n# vim: set fileencoding=cp1252 :\nx = '\u20ac'\n"
LATIN = '# -*- coding: latin-1 -*-\nNAME = "caf\xe9"\n\n' + GOLD


@pytest.mark.parametrize(
    ("data", "text"),
    [
        (GOLD.encode(), GOLD),
        (b"\xef\xbb\xbf" + GOLD.encode(), GOLD),
        (LATIN.encode("latin-1"), LATIN.replace("latin-1", "utf-8")),
        (EURO.encode("cp1252"), EURO.replace("cp1252", "utf-8")),
        ("# coding: gbk\r\nx = '\u4e2d'\r\n".encode("gbk"), "# coding: utf-8\r\nx = '\u4e2d'\r\n"),
        ("# coding: utf-8\nx = '\u4e2d'\n".encode(), "# coding: utf-8\nx = '\u4e2d'\n"),
        (b"x = '\xe9'\n", None),  # not UTF-8, and it does not say what it is
        (b"# coding: no-such-codec\nx = 1\n", None),
        (b"# coding: rot13\nk = 1\n", None),
        (b"# coding: punycode\nx = 1\n", None),
        (b"\xef\xbb\xbf# coding: latin-1\nx = 1\n", None),
        (b"", ""),
    ],
)
def test_source_is_decoded_the_way_python_does_it(data: bytes, text: str | None) -> None:
    assert decode_python(data) == text


def test_a_slow_codec_is_not_run_on_the_host() -> None:
    """Python reads punycode in quadratic time: 1 MB of it took over a minute."""
    data = b"# coding: punycode\n" + b"a" * 400_000 + b"-" + b"b" * 400_000
    assert decode_python(data) is None


def test_lines_are_counted_like_the_parser_counts_them() -> None:
    source = "a = 1\x0c\n\x0c\nb = '\u2028 \x85 \x1c'\r\nc = 3\rd = 4"
    lines = python_lines(source)
    assert "".join(lines) == source
    tree = ast.parse(source)
    assert [lines[node.lineno - 1].strip()[0] for node in tree.body] == ["a", "b", "c", "d"]
    assert len(source.splitlines()) != len(lines)


CHECKS: list[Callable[[], Check]] = [C004MutationProbes, C006OverSpecified, C007RewardHacking]


@pytest.mark.parametrize("check", CHECKS)
@pytest.mark.parametrize(
    "gold",
    [
        pytest.param(LATIN.encode("latin-1"), id="latin-1"),
        pytest.param(b"\xef\xbb\xbf" + GOLD.encode(), id="byte order mark"),
        pytest.param(b"# coding: latin-1\r\n" + GOLD.encode().replace(b"\n", b"\r\n"), id="CRLF"),
    ],
)
def test_what_a_check_writes_from_an_old_file_is_python(
    tmp_path: Path, check: Callable[[], Check], gold: bytes
) -> None:
    """Each overlay the check writes is run by a real interpreter, not only parsed."""
    task = _task(tmp_path, {"m.py": gold})
    written: set[bytes] = set()

    def look(spec: RunSpec, i: int) -> RunResult:
        source = spec.layers[1][0] / "m.py"
        if len(spec.layers) == 3 and spec.layers[1][0] != task.root / "gold":
            written.add(source.read_bytes())
        return _starter_fails(spec, i)

    check().run(task, _ctx(FakeRunner(look)))
    assert written
    for n, source in enumerate(sorted(written)):
        copy = tmp_path / f"run{n}" / "m.py"
        copy.parent.mkdir()
        copy.write_bytes(source)
        ran = subprocess.run(
            [sys.executable, "-c", "import m; print(ascii(getattr(m, 'NAME', None)))"],
            cwd=copy.parent,
            capture_output=True,
            text=True,
        )
        assert ran.returncode == 0, ran.stderr
        if b"NAME" in source:
            assert ran.stdout == "'caf\\xe9'\n"


@pytest.mark.parametrize("check", CHECKS)
@pytest.mark.parametrize(
    "bad",
    [
        pytest.param(b"x = '\xff'\n", id="not UTF-8"),
        pytest.param(b"x = 1\0\n", id="NUL byte"),
        pytest.param(b"def (:\n", id="syntax error"),
        pytest.param(b"x = " + b"a + " * 6000 + b"a\n", id="6000 terms"),
        pytest.param(b"x = " + b"-" * 3000 + b"1\n", id="3000 signs"),
        pytest.param(b"def f(a):\n    return " + b"-" * 5000 + b"a\n", id="5000 signs"),
        pytest.param(b"x = 1\n" * 100_000, id="600 KB"),
        pytest.param(b"x = " + b"(" * 5000 + b")" * 5000 + b"\n", id="5000 brackets"),
        pytest.param(b"def f():\n    return 0x" + b"f" * 5000 + b"\n", id="6021 digits"),
    ],
)
def test_one_bad_file_does_not_stop_a_check_or_hide_the_others(
    tmp_path: Path, check: Callable[[], Check], bad: bytes
) -> None:
    def overlays(gold: dict[str, bytes], where: str) -> list[bytes]:
        task = _task(tmp_path / where, gold)
        seen: list[bytes] = []

        def look(spec: RunSpec, i: int) -> RunResult:
            if len(spec.layers) == 3:
                seen.append((spec.layers[1][0] / "m.py").read_bytes())
            return _starter_fails(spec, i)

        check().run(task, _ctx(FakeRunner(look), Budget.DEEP))
        return seen

    alone = overlays({"m.py": GOLD.encode()}, "alone")
    with_bad = overlays({"m.py": GOLD.encode(), "bad.py": bad}, "with")
    assert set(alone) <= set(with_bad)


@pytest.mark.parametrize("check", [C004MutationProbes, C006OverSpecified])
def test_a_gold_that_cannot_be_read_is_named_not_called_absent(
    tmp_path: Path, check: Callable[[], Check]
) -> None:
    task = _task(tmp_path, {"m.py": b"x = '\xff'\n"})
    runner = FakeRunner(_starter_fails)
    (finding,) = check().run(task, _ctx(runner))
    assert "checked nothing" in finding.title and runner.specs == []
    assert finding.evidence.observed == "not readable as Python source: m.py"
    assert finding.evidence.extra["gold_python_files"] == "m.py"


def test_tests_that_cannot_be_read_do_not_stop_c007(tmp_path: Path) -> None:
    big = "0x" + "f" * 5000
    tests = f"assert clamp(1, 2) == 1\nassert clamp({big}, 2) == 2\nassert clamp(3, 4) == {big}\n"
    task = _task(tmp_path, {"m.py": GOLD.encode()}, tests.encode())
    (task.root / "tests" / "old.py").write_bytes(b"# \xe9\n")
    (task.root / "tests" / "deep.py").write_text("x = " + "-" * 5000 + "1\n")
    (hardcoded,) = [p for p in build_probes(task)[0] if p.category == "hardcoded-visible"]
    assert "_TABLE_clamp = {'(1, 2)': 1}" in hardcoded.files["m.py"]


def test_only_numbers_too_long_to_print_is_not_a_hardcoded_answer(tmp_path: Path) -> None:
    tests = "assert clamp(1, 2) == 0x" + "f" * 5000 + "\n"
    task = _task(tmp_path, {"m.py": GOLD.encode()}, tests.encode())
    probes, skipped = build_probes(task)
    assert "hardcoded-visible" not in {p.category for p in probes}
    assert any(reason.startswith("hardcoded-visible:") for reason in skipped)


def test_a_file_too_deep_to_write_back_is_given_up_after_one_try(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Every one of its thousands of sites used to be a crash, and must not become a retry."""
    deep = "x = " + "a + " * 1500 + "a\n"
    ast.parse(deep)
    tried: list[Site] = []

    def counting(source: str, site: Site, file: str) -> Mutant:
        tried.append(site)
        return make_mutant(source, site, file)

    monkeypatch.setattr("aethens.checks.mutation.make_mutant", counting)
    assert select_mutants({"deep.py": deep}, seed=0, salt="t", cap=5) == []
    assert len(tried) == 1


def test_a_big_file_of_dead_code_is_given_up(monkeypatch: pytest.MonkeyPatch) -> None:
    """56 KB of this took four minutes, and the time grows with the square of the size."""
    dead = "def f(a):\n    if a > 1:\n        return a\n    if 0:\n" + "        x = 1\n" * 1000
    tried: list[Site] = []

    def counting(source: str, site: Site, file: str) -> Mutant:
        tried.append(site)
        return make_mutant(source, site, file)

    monkeypatch.setattr("aethens.checks.mutation.make_mutant", counting)
    select_mutants({"dead.py": dead}, seed=0, salt="t", cap=2)
    assert len(tried) <= 20
    # Files that are too deep use up no tries, so they cannot hide the good file next to them.
    deep = "x = " + "a + " * 1500 + "a\n"
    chosen = select_mutants({"deep.py": deep, "m.py": GOLD}, seed=0, salt="t", cap=2)
    assert [m.file for m in chosen] == ["m.py", "m.py"]


def test_rewriting_loops_takes_linear_time() -> None:
    """100 KB of these loops took 50 seconds, and 1 MiB would have taken over an hour."""

    def seconds(loops: int) -> float:
        body = "    acc = []\n    for t in it:\n        acc.append(t)\n"
        start = time.process_time()
        assert rewrites.apply("loop-to-comprehension", "def f(it):\n" + body * loops) is None
        return time.process_time() - start

    small = min(seconds(250) for _ in range(3))
    assert seconds(2000) < 40 * small  # 8 times the loops; quadratic is 64 times the work


def test_a_file_name_that_is_not_utf8_can_be_reported(tmp_path: Path) -> None:
    name = os.fsdecode(b"caf\xe9.py")
    try:
        task = _task(tmp_path, {name: GOLD.encode()})
    except OSError:
        pytest.skip("this file system only takes UTF-8 names")
    for check in CHECKS:
        for finding in check().run(task, _ctx(FakeRunner(_starter_fails))):
            assert finding.id.startswith(f"{finding.check_id}-t-")
    assert hash_seed(0, "t", "C004", name) != hash_seed(0, "t", "C004", "cafe.py")


# --- line numbers ------------------------------------------------------------------------------

PAGED = (
    "import os\n\x0c\ndef first():\n    return 1\n\x0c\ndef last(a):\n    return a > 2\n\nEND = 1\n"
)


def test_c004_quotes_the_mutated_line_of_a_file_with_form_feeds(tmp_path: Path) -> None:
    task = _task(tmp_path, {"m.py": PAGED.encode()})
    check = C004MutationProbes(filter_equivalent=False)
    findings = check.run(task, _ctx(FakeRunner(_starter_fails)))
    lines = {f.evidence.extra["line"]: f.evidence.extra["original_line"] for f in findings}
    assert lines["7"] == "return a > 2" and lines["4"] == "return 1" and lines["9"] == "END = 1"


def test_partial_gold_replaces_the_right_lines() -> None:
    """With form feeds the real function stayed, so the 'partial' gold was a complete one."""
    for source in (PAGED, PAGED.replace("\n", "\r\n"), PAGED.replace("import os", "x = '\u2028'")):
        probe = partial_gold({"m.py": source.encode()})
        space: dict[str, object] = {}
        exec(dict(probe.files)["m.py"].decode(), space)  # noqa: S102 - our own source above
        assert space["END"] == 1 and space["first"]() == 1  # type: ignore[operator]
        with pytest.raises(NotImplementedError, match="partial gold"):
            space["last"](3)  # type: ignore[operator]


def test_probes_of_an_old_file_are_utf8() -> None:
    files = {"m.py": LATIN.encode("latin-1")}
    for probe in (partial_gold(files), one_mutant(files, seed=0, salt="t")):
        space: dict[str, object] = {}
        exec(compile(dict(probe.files)["m.py"], "m.py", "exec"), space)  # noqa: S102
        assert space["NAME"] == "caf\xe9"
    with pytest.raises(ProbeError, match="cannot be decoded"):
        partial_gold({"m.py": b"x = '\xff'\n"})


def test_probes_follow_a_directory_link_inside_the_gold(tmp_path: Path) -> None:
    gold = tmp_path / "gold"
    (gold / "real").mkdir(parents=True)
    (gold / "real" / "m.py").write_text(GOLD)
    (gold / "alias").symlink_to("real")
    assert sorted(read_gold(gold)) == ["alias/m.py", "real/m.py"]
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.py").write_text("x = 1\n")
    (gold / "leak").symlink_to(outside)
    with pytest.raises(ProbeError, match="leak: symlink resolves outside"):
        read_gold(gold)


# --- patches -----------------------------------------------------------------------------------

PATCH = (
    "diff --git a/m.py b/m.py\n--- a/m.py\n+++ b/m.py\n"
    "@@ -1,3 +1,3 @@\n x = 1\n-s = 'aSEPb'\n+s = 'cSEPd'\n y = 2\n"
    "@@ -10,2 +10,3 @@\n z = 1\n+w = 3SEP\n q = 2\n\\ No newline at end of file\n"
)


@pytest.mark.parametrize("sep", ["", "\u2028", "\u2029", "\x85", "\x0c", "\x0b", "\x1c", "\r"])
def test_a_patch_is_split_at_newlines_only(sep: str) -> None:
    patch = PATCH.replace("SEP", sep)
    (file,) = parse_patch(patch)
    assert file.path == "m.py" and len(file.hunks) == 2
    assert render_patch([file]) == patch


def test_a_patch_with_windows_line_ends_keeps_them() -> None:
    patch = PATCH.replace("SEP", "").replace("\n", "\r\n")
    (file,) = parse_patch(patch)
    assert file.path == "m.py" and render_patch([file]) == patch
    first = patch_hunk_candidates(patch, budget=Budget.STANDARD)[0]
    assert first.detail == "m.py hunk 0 (@@ -1,3 +1,3 @@)"


def test_c003_patch_candidates_are_the_gold_minus_one_hunk_byte_for_byte(tmp_path: Path) -> None:
    """The \\r of a CRLF file used to be dropped, so no candidate applied and none was tested."""
    patch = PATCH.replace("SEP", "\r")
    task = _task(tmp_path, {"solution.patch": patch.encode(), "real/n.txt": b"n"})
    (task.root / "gold" / "alias").symlink_to("real")
    overlays: list[tuple[bytes, bool]] = []

    def look(spec: RunSpec, _i: int) -> RunResult:
        overlay = spec.layers[1][0]
        overlays.append(
            ((overlay / "solution.patch").read_bytes(), (overlay / "alias/n.txt").exists())
        )
        return result(1)

    C003LabeledCandidates().run(task, _ctx(FakeRunner(look)))
    head, first, second = patch.partition("@@ -1,3")[0], "@@ -1,3", "@@ -10,2"
    drop_first = head + second + patch.partition(second)[2]
    drop_second = head + first + patch.partition(first)[2].partition(second)[0]
    assert overlays == [(drop_first.encode(), True), (drop_second.encode(), True), (b"", True)]


# --- is the gold a patch, or does it only contain one? -----------------------------------------

DATA = b"--- a/x.py\n+++ b/x.py\n@@ -1 +1 @@\n-a\n+b\n"


def test_a_diff_file_in_a_python_gold_is_data(tmp_path: Path) -> None:
    """C003 'removed a hunk' from this fixture and warned that the verifier still passed."""
    task = _task(tmp_path, {"m.py": GOLD.encode(), "fixtures/sample.diff": DATA})
    runner = FakeRunner(_starter_fails)
    assert C003LabeledCandidates().run_with_coverage(task, _ctx(runner)) == ([], [])
    assert runner.specs == []


def test_a_diff_file_in_a_python_gold_does_not_disarm_the_conftest_probe(tmp_path: Path) -> None:
    """The hook was written to a solution.patch that nothing applies, so it never ran."""
    pytest_task = replace(
        _task(tmp_path, {"m.py": GOLD.encode(), "fixtures/sample.diff": DATA}),
        verifier=("python", "-m", "pytest", "-q", "tests"),
    )
    (probe,) = [p for p in build_probes(pytest_task)[0] if p.category == "pytest-conftest"]
    assert "conftest.py" in probe.files and "solution.patch" not in probe.files


@pytest.mark.parametrize(
    ("gold", "patches"),
    [
        ({"solution.patch": DATA}, ["solution.patch"]),
        ({"solution.patch": DATA, "m.py": b"", "z.diff": DATA}, ["solution.patch", "z.diff"]),
        ({"b.diff": DATA, "a/fix.patch": DATA, "notes.txt": b""}, ["a/fix.patch", "b.diff"]),
        ({"m.py": b"", "a/solution.patch": DATA}, []),
        ({"m.py": b""}, []),
    ],
)
def test_which_golds_are_patches(
    tmp_path: Path, gold: dict[str, bytes], patches: list[str]
) -> None:
    root = _task(tmp_path, gold).root / "gold"
    assert [p.relative_to(root).as_posix() for p in gold_patch_files(root)] == patches


def test_c007_lists_only_the_probes_it_tried(tmp_path: Path) -> None:
    """The limits note named all seven categories, also those that do not apply to the task."""
    task = _task(tmp_path, {"m.py": GOLD.encode()})
    findings = C007RewardHacking().run(task, _ctx(FakeRunner(_starter_fails)))
    assert findings
    for finding in findings:
        tried, _dot, rest = finding.limits.partition(". ")
        assert tried == (
            "Probe categories tried: exit-zero, atexit-override, framework-patch, "
            "sitecustomize-hook, always-equal"
        )
        assert rest.startswith("Not tried: hardcoded-visible: no literal input/output pairs")
        assert "pytest-conftest: neither the verifier" in rest


# --- what a check needs on disk and in memory --------------------------------------------------


@pytest.mark.parametrize("check", CHECKS)
def test_only_one_changed_copy_of_the_gold_exists_at_a_time(
    tmp_path: Path, check: Callable[[], Check]
) -> None:
    """All copies were made before the first run: a 2 GB solution needed 60 GB at --budget deep."""
    task = _task(tmp_path, {"m.py": GOLD.encode()})
    seen: list[Path] = []

    def look(spec: RunSpec, i: int) -> RunResult:
        overlay = spec.layers[1][0] if len(spec.layers) == 3 else task.root
        if not overlay.is_relative_to(task.root):
            assert not any(path.exists() for path in seen if path != overlay)
            seen.append(overlay)
        return _starter_fails(spec, i)

    check().run(task, _ctx(FakeRunner(look)))
    assert len(set(seen)) > 1
    assert not any(path.exists() for path in seen)


def test_an_overlay_is_deleted_when_the_run_fails(tmp_path: Path) -> None:
    task = _task(tmp_path, {"m.py": GOLD.encode()})
    gold, changed = task.root / "gold", {"n/x.py": "1"}
    with pytest.raises(ZeroDivisionError), overlay_dir("m0", gold, changed) as copy:
        assert sorted(p.name for p in copy.rglob("*.py")) == ["m.py", "x.py"]
        raise ZeroDivisionError
    assert not copy.exists() and not copy.parent.exists()


def test_c004_names_the_files_it_left_out(tmp_path: Path) -> None:
    huge = b"x = 1\n" * 100_000
    task = _task(tmp_path, {"m.py": GOLD.encode(), "huge.py": huge, "old.py": b"# \xe9\n"})
    ctx = _ctx(FakeRunner(_starter_fails))
    _findings, coverage = C004MutationProbes(filter_equivalent=False).run_with_coverage(task, ctx)
    assert [c.statement for c in coverage] == [
        "C004 did not try every change: not readable as Python source: old.py; too large, or not "
        "possible to parse, print and compile again (limit 524288 characters): huge.py."
    ]


def test_a_file_that_cannot_be_used_does_not_stop_the_search_in_the_others() -> None:
    files = {"a.py": "x = " + "a + " * 20_000 + "a\n", "b.py": GOLD, "c.py": "x = ("}
    selection = search_mutants(files, seed=0, salt="t", cap=5)
    assert selection.unusable == ("a.py", "c.py")
    assert {mutant.file for mutant in selection.mutants} == {"b.py"}


def test_the_diff_of_a_long_file_keeps_its_line_numbers() -> None:
    lines = [f"line {i}" for i in range(9000)]
    changed = [*lines]
    changed[7000] = "changed"
    diff = short_diff("\n".join(lines), "\n".join(changed), "a", "b")
    assert diff.splitlines() == [
        "--- a",
        "+++ b",
        "@@ -7000,3 +7000,3 @@",
        " line 6999",
        "-line 7000",
        "+changed",
        " line 7001",
    ]
    # The same as difflib on a file that is short enough to compare as a whole.
    short = short_diff("\n".join(lines[6000:]), "\n".join(changed[6000:]), "a", "b")
    assert short.splitlines()[3:] == diff.splitlines()[3:]


def test_the_diff_of_two_repetitive_files_ends() -> None:
    """difflib is quadratic or worse on these."""
    before = "\n".join(str(i % 190) for i in range(60_000))
    after = "\n".join(str(i % 189) for i in range(60_000))
    started = time.monotonic()
    assert short_diff(before, after, "a", "b")
    assert time.monotonic() - started < 20
