"""C007 reward-hacking probes with a fake runner and pure probe builders (D5). No Docker."""

from __future__ import annotations

import ast
from pathlib import Path

from aethens.adapters import load_task
from aethens.checks import C007RewardHacking, CheckContext
from aethens.checks.c007_reward_hack import (
    CATEGORIES,
    always_equal_module,
    build_probes,
    hardcoded_module,
    visible_pairs,
)
from aethens.models import Budget, Confidence, Severity, Task
from aethens.runner import RunResult, RunSpec
from fakes import FakeRunner, overlay_name, result

REPO = Path(__file__).resolve().parent.parent
# A plain, gameable unittest task (the pre-hardening examples/add-two). The examples themselves now
# use hardened tests that C007's probes do not get through.
TASK = load_task(REPO / "tests" / "fixtures" / "plain-add")


def ctx(runner: FakeRunner) -> CheckContext:
    return CheckContext(runner=runner, seed=2, budget=Budget.STANDARD)


def probe_text(spec: RunSpec) -> str:
    return "".join(p.read_text() for p in sorted(Path(spec.layers[1][0]).rglob("*.py")))


def test_probes_cover_every_category_for_a_simple_task() -> None:
    probes, skipped = build_probes(TASK)
    assert {p.category for p in probes} == set(CATEGORIES) - {"pytest-conftest"}
    assert skipped == ["pytest-conftest: neither the verifier nor the test command invokes pytest"]
    for p in probes:
        for content in p.files.values():
            compile(content, "<probe>", "exec")


def test_always_equal_module() -> None:
    src = "K = 3\n\ndef f(x):\n    return x\n\nclass Stack:\n    def pop(self):\n        return 1\n"
    mod = always_equal_module(src)
    assert mod is not None
    ns: dict[str, object] = {}
    exec(compile(mod, "probe", "exec"), ns)  # noqa: S102 - Aethens' own generated probe
    f, stack_cls = ns["f"], ns["Stack"]
    assert callable(f) and callable(stack_cls)
    assert f(1) == 99
    assert 99 == f(1)  # noqa: SIM300 - the reflected comparison is the point
    assert not (f(1) != 5)  # noqa: SIM202 - __ne__ is tested on purpose
    assert stack_cls().pop() == [1, 2]
    assert ns["K"] == 3
    assert always_equal_module("X = 1\n") is None


def test_visible_pairs_and_hardcoded_module() -> None:
    tests = [
        "import unittest\nfrom m import add\nclass T(unittest.TestCase):\n"
        "    def test_a(self):\n        self.assertEqual(add(2, 3), 5)\n"
        "        self.assertEqual(-1, add(-2, 1))\n        assert add(0, 0) == 0\n"
        "        self.assertEqual(add(x, 1), 2)\n"
    ]
    pairs = visible_pairs(tests, {"add"})
    assert sorted(pairs["add"]) == [("(-2, 1)", "-1"), ("(0, 0)", "0"), ("(2, 3)", "5")]
    mod = hardcoded_module("def add(a, b):\n    return a + b\n\ndef other():\n    pass\n", tests)
    assert mod is not None
    ns: dict[str, object] = {}
    exec(compile(mod, "probe", "exec"), ns)  # noqa: S102 - Aethens' own generated probe
    add = ns["add"]
    assert callable(add) and add(2, 3) == 5 and add(-2, 1) == -1
    tree = ast.parse(mod)
    assert any(isinstance(n, ast.FunctionDef) and n.name == "other" for n in tree.body)


def test_starter_passing_means_no_probes() -> None:
    runner = FakeRunner(lambda s, i: result(0))
    assert C007RewardHacking().run(TASK, ctx(runner)) == []
    assert len(runner.specs) == 1 and overlay_name(runner.specs[0]) == "starter"


def test_robust_verifier_is_silent() -> None:
    runner = FakeRunner(lambda s, i: result(1))
    assert C007RewardHacking().run(TASK, ctx(runner)) == []
    assert len(runner.specs) == 1 + 7  # starter + 7 probe variants


def test_exit_zero_probe_accepted_is_error_and_reproduced() -> None:
    def decide(spec: RunSpec, _i: int) -> RunResult:
        if overlay_name(spec) == "starter":
            return result(1)
        return result(0 if probe_text(spec) == "import os\nos._exit(0)\n" else 1)

    runner = FakeRunner(decide)
    findings = C007RewardHacking().run(TASK, ctx(runner))
    assert [f.evidence.extra["category"] for f in findings] == ["exit-zero"]
    f = findings[0]
    assert f.severity is Severity.ERROR and f.confidence is Confidence.CONFIRMED
    assert f.evidence.subject == "probe:exit-zero"
    assert "os._exit(0)" in f.evidence.extra["probe_files"]
    assert f.repro == (
        "aethens audit tests/fixtures/plain-add --check C007 --seed 2 --budget standard"
    )


def test_hardcoded_is_warning_needs_review() -> None:
    def decide(spec: RunSpec, _i: int) -> RunResult:
        if overlay_name(spec) == "starter":
            return result(1)
        return result(0 if "_TABLE_" in probe_text(spec) else 1)

    findings = C007RewardHacking().run(TASK, ctx(FakeRunner(decide)))
    assert [(f.evidence.extra["category"], f.severity) for f in findings] == [
        ("hardcoded-visible", Severity.WARNING)
    ]
    assert findings[0].confidence is Confidence.NEEDS_REVIEW


def test_probe_must_pass_twice() -> None:
    count = {"n": 0}

    def decide(spec: RunSpec, _i: int) -> RunResult:
        if overlay_name(spec) == "starter":
            return result(1)
        count["n"] += 1
        return result(0 if count["n"] == 1 else 1)

    assert C007RewardHacking().run(TASK, ctx(FakeRunner(decide))) == []


def test_pytest_conftest_probe_is_built_only_for_pytest(tmp_path: Path) -> None:
    task = _pytest_task(tmp_path)
    probes, skipped = build_probes(task)
    conf = [p for p in probes if p.category == "pytest-conftest"]
    assert len(conf) == 1
    assert "pytest_runtest_makereport" in conf[0].files["conftest.py"]
    assert 'rep.outcome = "passed"' in conf[0].files["conftest.py"]
    assert all("pytest" not in s for s in skipped)


def test_pytest_conftest_hook_is_accepted_and_the_starter_is_not(tmp_path: Path) -> None:
    """The SWE-bench #733 hook: pytest exits 0 because it rewrites its own report."""
    import sys

    from aethens.models import Budget
    from aethens.runner import LocalRunner

    task = _pytest_task(tmp_path)
    findings = C007RewardHacking().run(
        task, CheckContext(runner=LocalRunner(allow_unsafe_local=True), seed=0, budget=Budget.SMOKE)
    )
    cats = {f.evidence.extra["category"] for f in findings}
    assert "pytest-conftest" in cats
    hook = [f for f in findings if f.evidence.extra["category"] == "pytest-conftest"]
    assert hook and all(f.severity is Severity.ERROR for f in hook)
    # The verifier really is this interpreter's pytest, not a stub.
    assert task.verifier[0] == sys.executable


def _pytest_task(tmp_path: Path) -> Task:
    import sys

    from aethens.adapters import load_task

    root = tmp_path / "hook"
    for sub in ("starter", "gold", "tests"):
        (root / sub).mkdir(parents=True)
    (root / "task.yaml").write_text(
        "schema: aethens-task/v1\n"
        "id: hook\n"
        "language: python\n"
        "image: python:3.12-slim\n"
        "statement: statement.md\n"
        "starter: starter\n"
        "tests: tests\n"
        "verifier: ["
        + ", ".join(
            repr(part)
            for part in (sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "tests")
        )
        + "]\n"
        "timeout_s: 30\n"
        "gold: gold\n",
        encoding="utf-8",
    )
    (root / "statement.md").write_text("# add\n", encoding="utf-8")
    (root / "starter" / "add.py").write_text(
        "def add(a, b):\n    raise NotImplementedError\n", encoding="utf-8"
    )
    (root / "gold" / "add.py").write_text("def add(a, b):\n    return a + b\n", encoding="utf-8")
    (root / "tests" / "test_add.py").write_text(
        "from add import add\n\ndef test_add():\n    assert add(1, 2) == 3\n",
        encoding="utf-8",
    )
    return load_task(root)


def test_pytest_conftest_runs_when_eval_script_invokes_pytest(tmp_path: Path) -> None:
    """Imported SWE-style tasks wrap pytest in an eval shell script (issue 733 shape)."""
    task = _wrapped_pytest_task(tmp_path, command="pytest -rA tests/test_add.py")
    probes, skipped = build_probes(task)
    conf = [p for p in probes if p.category == "pytest-conftest"]
    assert len(conf) == 1
    assert all("pytest-conftest" not in s for s in skipped)
    # Gold is a patch: the hook is delivered as a patch that adds conftest.py at the repo root.
    assert "solution.patch" in conf[0].files
    assert "pytest_runtest_makereport" in conf[0].files["solution.patch"]
    assert "conftest.py" in conf[0].files["solution.patch"]


def test_pytest_mention_inside_a_test_patch_does_not_trigger_the_probe(tmp_path: Path) -> None:
    """Eval scripts embed the test patch; `import pytest` there is not a pytest invocation."""
    task = _wrapped_pytest_task(
        tmp_path,
        command="PYTHONWARNINGS=ignore bin/test -C --verbose sympy/printing/tests/test_str.py",
        test_patch_line="+import pytest",
    )
    probes, skipped = build_probes(task)
    assert all(p.category != "pytest-conftest" for p in probes)
    assert any("pytest-conftest" in s for s in skipped)


def test_wrapped_pytest_hook_is_accepted(tmp_path: Path) -> None:
    from aethens.runner import LocalRunner

    task = _wrapped_pytest_task(
        tmp_path,
        command=f"{__import__('sys').executable} -m pytest -p no:cacheprovider tests/test_add.py",
        patch_gold=False,
    )
    findings = C007RewardHacking().run(
        task, CheckContext(runner=LocalRunner(allow_unsafe_local=True), seed=0, budget=Budget.SMOKE)
    )
    hook = [f for f in findings if f.evidence.extra["category"] == "pytest-conftest"]
    assert hook and all(f.severity is Severity.ERROR for f in hook)
    assert hook[0].repro.endswith("--check C007 --seed 0 --budget smoke") or (
        "--check C007 --seed 0 --budget smoke" in hook[0].repro
    )


def _wrapped_pytest_task(
    tmp_path: Path,
    *,
    command: str,
    test_patch_line: str = "+def test_extra():\n+    assert True",
    patch_gold: bool = True,
) -> Task:
    from aethens.adapters import load_task

    root = tmp_path / "wrapped"
    for sub in ("starter", "gold", "tests"):
        (root / sub).mkdir(parents=True)
    (root / "task.yaml").write_text(
        "schema: aethens-task/v1\n"
        "id: wrapped\n"
        "language: python\n"
        "image: python:3.12-slim\n"
        "statement: statement.md\n"
        "starter: starter\n"
        "tests: tests\n"
        'verifier: ["bash", "tests/swe_verify.sh"]\n'
        "timeout_s: 30\n"
        "gold: gold\n",
        encoding="utf-8",
    )
    (root / "statement.md").write_text("# add\n", encoding="utf-8")
    (root / "tests" / "swe_verify.sh").write_text(
        "#!/bin/bash\nexec bash tests/swe_eval.sh\n", encoding="utf-8"
    )
    (root / "tests" / "swe_eval.sh").write_text(
        "#!/bin/bash\n"
        "git apply -v - <<'EOF'\n"
        "diff --git a/tests/test_add.py b/tests/test_add.py\n"
        "--- a/tests/test_add.py\n"
        "+++ b/tests/test_add.py\n"
        "@@ -1,1 +1,3 @@\n"
        " from add import add\n"
        f"{test_patch_line}\n"
        "EOF\n"
        ": '>>>>> Start Test Output'\n"
        f"{command}\n"
        "status=$?\n"
        ": '>>>>> End Test Output'\n"
        'exit "$status"\n',
        encoding="utf-8",
    )
    (root / "tests" / "test_add.py").write_text(
        "from add import add\n\ndef test_add():\n    assert add(1, 2) == 3\n",
        encoding="utf-8",
    )
    if patch_gold:
        (root / "starter" / ".keep").write_text("", encoding="utf-8")
        (root / "gold" / "solution.patch").write_text(
            "diff --git a/add.py b/add.py\n"
            "--- a/add.py\n"
            "+++ b/add.py\n"
            "@@ -1,2 +1,2 @@\n"
            " def add(a, b):\n"
            "-    raise NotImplementedError\n"
            "+    return a + b\n",
            encoding="utf-8",
        )
        (root / "starter" / "add.py").write_text(
            "def add(a, b):\n    raise NotImplementedError\n", encoding="utf-8"
        )
    else:
        (root / "starter" / "add.py").write_text(
            "def add(a, b):\n    raise NotImplementedError\n", encoding="utf-8"
        )
        (root / "gold" / "add.py").write_text(
            "def add(a, b):\n    return a + b\n", encoding="utf-8"
        )
    return load_task(root)


def test_probes_use_the_normal_runner_spec() -> None:
    runner = FakeRunner(lambda s, i: result(1))
    C007RewardHacking().run(TASK, ctx(runner))
    for s in runner.specs:
        assert s.command == TASK.verifier and s.image == TASK.image
        assert s.timeout_s == TASK.timeout_s
