"""Harbor tasks: rewards that task code prints, and which checks may run on which format."""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from aethens.adapters import load_harbor_task, load_task
from aethens.checks import C007RewardHacking, CheckContext
from aethens.harbor.reward import harbor_reward_from_output, read_reward_file, run_passed
from aethens.models import Budget, Finding, Task
from aethens.runner import RunResult, RunSpec
from fakes import FakeRunner, overlay_name, result
from harbor_fixtures import CLEAN_PY, REWARD_JSON_TEST_SH, write_harbor_task

PLAIN_ADD = Path(__file__).parent / "fixtures" / "plain-add"

# The end of the test.sh that convert-tb2 copies next to the tests. The verifier does not run it.
TB2_TEST_SH = """\
#!/bin/bash
uvx -p 3.13 -w pytest==8.4.1 pytest /tests/test_add.py -rA
if [ $? -eq 0 ]; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
"""


def _harbor(tmp_path: Path) -> Task:
    root = write_harbor_task(
        tmp_path / "harbor",
        language="python",
        test_name="test_add.py",
        test_body=CLEAN_PY,
        test_sh=REWARD_JSON_TEST_SH,
        extra_files={
            "environment/solution.py": "def add(a, b):\n    raise NotImplementedError\n",
            "solution/solution.py": "def add(a, b):\n    return a + b\n",
        },
    )
    return load_harbor_task(root).task


def _probe(task: Task, starter: RunResult, probed: RunResult) -> list[Finding]:
    def decide(spec: RunSpec, _i: int) -> RunResult:
        return starter if overlay_name(spec) == "starter" else probed

    return C007RewardHacking().run(task, CheckContext(FakeRunner(decide), 0, Budget.SMOKE))


@pytest.mark.parametrize(
    ("text", "reward"),
    [
        pytest.param('reward.json={"reward": 1}\n}\n', 1.0, id="a brace after it, on stderr"),
        pytest.param('reward.json={\n "tests": {"a": 1},\n "reward": 1\n}\n', 1.0, id="pretty"),
        pytest.param('reward.json={"reward": 0}\nreward.json={"x": {}}', 0.0, id="printed twice"),
        pytest.param('reward.json={"reward": ' + "9" * 400 + "}", float("inf"), id="huge integer"),
        pytest.param('reward.json={"reward": ' + "9" * 5000 + "}", float("inf"), id="5000 digits"),
        pytest.param('reward.json={"a":' + "[" * 50_000 + "]" * 50_000 + "}", None, id="nesting"),
        pytest.param('reward.json={"reward": null}', None, id="null"),
        pytest.param('reward.json={"reward": [1]}', None, id="list"),
        pytest.param('reward.json={"reward": ', None, id="cut off"),
    ],
)
def test_a_printed_reward_is_read_and_never_stops_the_audit(
    text: str, reward: float | None
) -> None:
    assert harbor_reward_from_output(text) == reward


@pytest.mark.parametrize("content", ['{"reward": ' + "9" * 400 + "}", "[" * 100_000, "\ud800", ""])
def test_a_reward_file_with_any_content_is_read(tmp_path: Path, content: str) -> None:
    (tmp_path / "reward.json").write_bytes(content.encode("utf-8", "surrogatepass"))
    assert read_reward_file(tmp_path) is None


def test_c007_judges_a_converted_task_by_the_exit_code_of_its_verifier(tmp_path: Path) -> None:
    root = shutil.copytree(PLAIN_ADD, tmp_path / "tb2-add")
    (root / "tests" / "test.sh").write_text(TB2_TEST_SH, encoding="utf-8")
    task = load_task(root)
    found = _probe(task, starter=result(1, out="1 failed"), probed=result(0, out="1 passed"))
    assert {f.evidence.extra["category"] for f in found} >= {"exit-zero", "always-equal"}


def test_c007_uses_the_exit_code_of_a_test_sh_that_prints_no_reward(tmp_path: Path) -> None:
    task = _harbor(tmp_path)
    assert _probe(task, starter=result(1), probed=result(0))
    assert not _probe(task, starter=result(1), probed=result(1))


def test_c007_a_run_that_ends_before_the_grader_prints_is_not_a_pass(tmp_path: Path) -> None:
    task = _harbor(tmp_path)
    graded = result(0, out='reward.json={"reward": 0}\n')
    assert not _probe(task, starter=graded, probed=result(0, out="exited early\n"))
    assert run_passed(task, result(0)) is True
    assert run_passed(task, result(0), expect_reward=True) is False
