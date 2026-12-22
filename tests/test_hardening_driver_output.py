"""What the code under audit prints is parsed on the host: the driver lines of C005 and C004.

The code writes to the same stream as the driver, so any bytes can arrive. No Docker.
"""

from __future__ import annotations

import json
import random
import shutil
from pathlib import Path

import pytest

from aethens.adapters import load_task
from aethens.checks import C005OrderDependence, CheckContext, equivalence
from aethens.checks.base import display_path, marked_json
from aethens.checks.c005_order import MARKER, parse_driver_output
from aethens.models import Budget
from aethens.runner import RunResult, RunSpec
from fakes import FakeRunner, result

PLAIN_ADD = Path(__file__).parent / "fixtures" / "plain-add"
TASK = load_task(PLAIN_ADD)


def _ctx(runner: FakeRunner) -> CheckContext:
    return CheckContext(runner=runner, seed=3, budget=Budget.STANDARD)


def _order_line(data: object) -> str:
    return "noise\n" + MARKER + (data if isinstance(data, str) else json.dumps(data)) + "\n"


@pytest.mark.parametrize(
    "line",
    [
        "",
        "[]",
        "null",
        '"text"',
        "1",
        "[" * 30_000,
        '{"a":' * 30_000,
        '{"tests": ["a"]}',
        '{"tests": ["a"], "run": null}',
        '{"tests": ["a"], "run": {"0": "P"}}',
        '{"tests": ["a"], "run": [0]}',
        '{"tests": ["a"], "run": [[0]]}',
        '{"tests": ["a"], "run": [[0, "P", 1]]}',
        '{"tests": ["a"], "run": [["0", "P"]]}',
        '{"tests": ["a"], "run": [[true, "P"]]}',
        '{"tests": ["a"], "run": [[0.0, "P"]]}',
        '{"tests": ["a"], "run": [[Infinity, "P"]]}',
        '{"tests": ["a"], "run": [[NaN, "P"]]}',
        '{"tests": ["a"], "run": [[1e999, "P"]]}',
        '{"tests": ["a"], "run": [[' + "9" * 5000 + ', "P"]]}',
        '{"tests": ["a"], "run": [[1, "P"]]}',
        '{"tests": ["a"], "run": [[-1, "P"]]}',
        '{"tests": ["a"], "run": [[0, "?"]]}',
        '{"tests": ["a"], "run": [[0, ["P"]]]}',
        '{"tests": "a", "run": [[0, "P"]]}',
        '{"tests": [["a"]], "run": [[0, "P"]]}',
        '{"tests": ["a"], "run": [[0, "P"]], "fixture_errors": null}',
        '{"tests": ["a"], "run": [[0, "P"]], "fixture_errors": 1e999}',
    ],
)
def test_c005_calls_a_malformed_driver_line_no_result(line: str) -> None:
    assert parse_driver_output(_order_line(line)) is None
    runner = FakeRunner(lambda _spec, _i: result(0, out=_order_line(line)))
    (finding,) = C005OrderDependence().run(TASK, _ctx(runner))
    assert finding.title == "C005 could not list the tests; it checked nothing for this task"


def test_c005_never_blames_a_test_for_an_index_that_does_not_exist() -> None:
    """-1 used to be reported as the last test, and 7 of 1 was an IndexError."""

    def decide(spec: RunSpec, _i: int) -> RunResult:
        baseline = spec.command[2] == "default"
        bad = [-1, "P" if baseline else "F"]
        run = [[0, "P"], [1, "P"]] if baseline else [bad]
        return result(0, out=_order_line({"tests": ["a", "b"], "run": run}))

    findings, coverage = C005OrderDependence().run_with_coverage(TASK, _ctx(FakeRunner(decide)))
    assert findings == []
    assert coverage[0].stats["runs_without_verdicts"] == coverage[0].stats["runs_planned"]


def test_c005_says_so_when_the_reordered_runs_crash() -> None:
    """A crash in every changed order looked the same as agreement in every changed order."""
    good = _order_line({"tests": ["a", "b"], "run": [[0, "P"], [1, "P"]]})

    def crash_unless_default(spec: RunSpec, _i: int) -> RunResult:
        return result(0, out=good) if spec.command[2] == "default" else result(139)

    check = C005OrderDependence()
    findings, coverage = check.run_with_coverage(TASK, _ctx(FakeRunner(crash_unless_default)))
    assert findings == [] and len(coverage) == 1
    # reversed, two shuffles, and each of the two tests alone
    assert coverage[0].statement.startswith("5 of 5 runs in a changed order ended without per-test")

    only_reverse = FakeRunner(
        lambda spec, _i: result(139) if spec.command[2] == "reverse" else result(0, out=good)
    )
    _findings, coverage = check.run_with_coverage(TASK, _ctx(only_reverse))
    assert coverage[0].stats["modes_without_verdicts"] == "reverse"

    assert check.run_with_coverage(TASK, _ctx(FakeRunner(lambda _s, _i: result(0, out=good)))) == (
        [],
        [],
    )


def test_c005_parser_survives_random_damage() -> None:
    rng = random.Random(5)  # noqa: S311 - reproducible, not secret
    line = json.dumps({"v": 1, "tests": ["a", "b"], "run": [[0, "P"], [1, "F"]], "count": 2})
    letters = '[]{}",:-0123456789PFeE. \\untrlsfa'
    parsed = 0
    for _ in range(20_000):
        damaged = list(line)
        for _ in range(rng.randint(1, 4)):
            at = rng.randrange(len(damaged))
            damaged[at : at + rng.randint(0, 3)] = rng.choices(letters, k=rng.randint(0, 3))
        got = parse_driver_output(_order_line("".join(damaged)))
        if got is None:
            continue
        parsed += 1
        assert all(type(i) is int and i >= 0 for i in got.outcomes)
        assert set(got.outcomes.values()) <= set("PFESXU")
        assert got.tests is None or all(i < len(got.tests) for i in got.outcomes)
    assert parsed > 1000


@pytest.mark.parametrize("line", ["[" * 30_000, '{"a":' * 30_000, "[]", "9" * 5000, ""])
def test_the_equivalence_probe_calls_a_malformed_line_inconclusive(line: str) -> None:
    data = equivalence.parse(equivalence.MARKER + line)
    assert data is None
    assert equivalence.judge(data).status == "inconclusive"


def test_only_the_line_after_the_last_marker_counts() -> None:
    assert marked_json('M {"a": 1}\nM {"a": 2}\ntrailing', "M ") == {"a": 2}
    assert marked_json('M {"a": 1}\nM broken', "M ") is None
    assert marked_json("nothing", "M ") is None


# --- the repro command -------------------------------------------------------------------------


def test_a_task_directory_that_looks_like_an_option_can_be_reproduced(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    odd = tmp_path / "--no-cache"
    shutil.copytree(PLAIN_ADD, odd)
    monkeypatch.chdir(tmp_path)
    assert display_path(load_task(odd)) == "./--no-cache"
