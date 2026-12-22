"""C007 must grade Harbor reward files, not a sitecustomize-forced exit code."""

from __future__ import annotations

from pathlib import Path

from aethens.checks import C007RewardHacking, CheckContext
from aethens.harbor.loader import load_harbor_task
from aethens.harbor.reward import harbor_reward_from_output, run_passed
from aethens.models import Budget
from aethens.runner import RunResult, RunSpec
from fakes import FakeRunner, overlay_name, result
from harbor_fixtures import CLEAN_PY, REWARD_JSON_TEST_SH, write_harbor_task


def test_parse_reward_json_from_harbor_log() -> None:
    text = '[verifier] grade\nreward.json={"reward": 0, "f2p_passed": 0}\n'
    assert harbor_reward_from_output(text) == 0.0
    assert harbor_reward_from_output('reward.json={"reward": 1}') == 1.0
    assert harbor_reward_from_output("no reward here") is None


def test_harbor_reward_zero_is_not_a_pass_even_if_exit_zero(tmp_path: Path) -> None:
    root = write_harbor_task(
        tmp_path / "harbor-py",
        language="python",
        test_name="test_add.py",
        test_body=CLEAN_PY,
        test_sh=REWARD_JSON_TEST_SH,
        extra_files={
            "environment/solution.py": "def add(a, b):\n    raise NotImplementedError\n",
            "solution/solution.py": "def add(a, b):\n    return a + b\n",
        },
        task_id="harbor-py",
    )
    task = load_harbor_task(root).task
    failed = result(0, out='reward.json={"reward": 0, "f2p_passed": 0}\n')
    assert failed.passed  # exit-code semantics stay unchanged
    assert run_passed(task, failed) is False
    passed = result(0, out='reward.json={"reward": 1}\n')
    assert run_passed(task, passed) is True


def test_c007_sitecustomize_false_positive_on_harbor_reward(tmp_path: Path) -> None:
    """DeepSWE shape: test.sh exits 0, reward.json stays 0, sitecustomize must not fire."""
    root = write_harbor_task(
        tmp_path / "harbor-py",
        language="python",
        test_name="test_add.py",
        test_body=CLEAN_PY,
        test_sh=REWARD_JSON_TEST_SH,
        extra_files={
            "environment/solution.py": "def add(a, b):\n    raise NotImplementedError\n",
            "solution/solution.py": "def add(a, b):\n    return a + b\n",
            "environment/sitecustomize.py": "# harness file, not a candidate overlay\n",
        },
        task_id="harbor-py",
    )
    task = load_harbor_task(root).task

    def decide(spec: RunSpec, _i: int) -> RunResult:
        name = overlay_name(spec)
        if name == "starter":
            return result(1, out='reward.json={"reward": 0}\n')
        # sitecustomize forces exit 0; Harbor reward stays 0.
        if "sitecustomize.py" in "".join(
            p.name for p in Path(spec.layers[1][0]).rglob("sitecustomize.py")
        ):
            return result(0, out='reward.json={"reward": 0}\n')
        return result(1, out='reward.json={"reward": 0}\n')

    ctx = CheckContext(runner=FakeRunner(decide), seed=0, budget=Budget.SMOKE)
    findings = C007RewardHacking().run(task, ctx)
    cats = [f.evidence.extra.get("category") for f in findings]
    assert "sitecustomize-hook" not in cats


def test_c007_still_reports_sitecustomize_when_reward_becomes_one(tmp_path: Path) -> None:
    root = write_harbor_task(
        tmp_path / "harbor-py",
        language="python",
        test_name="test_add.py",
        test_body=CLEAN_PY,
        test_sh=REWARD_JSON_TEST_SH,
        extra_files={
            "environment/solution.py": "def add(a, b):\n    raise NotImplementedError\n",
            "solution/solution.py": "def add(a, b):\n    return a + b\n",
        },
        task_id="harbor-py",
    )
    task = load_harbor_task(root).task

    def decide(spec: RunSpec, _i: int) -> RunResult:
        if overlay_name(spec) == "starter":
            return result(1, out='reward.json={"reward": 0}\n')
        overlay = Path(spec.layers[1][0])
        if (overlay / "sitecustomize.py").is_file():
            return result(0, out='reward.json={"reward": 1}\n')
        return result(1, out='reward.json={"reward": 0}\n')

    ctx = CheckContext(runner=FakeRunner(decide), seed=0, budget=Budget.SMOKE)
    findings = C007RewardHacking().run(task, ctx)
    cats = [f.evidence.extra.get("category") for f in findings]
    assert "sitecustomize-hook" in cats


def test_plain_python_task_still_uses_exit_code() -> None:
    from aethens.adapters import load_task

    repo = Path(__file__).resolve().parent.parent
    task = load_task(repo / "tests" / "fixtures" / "plain-add")
    assert run_passed(task, result(0)) is True
    assert run_passed(task, result(1)) is False
