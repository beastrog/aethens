"""Harbor tasks: rewards that task code prints, and which checks may run on which format."""

from __future__ import annotations

import importlib
import json
import shlex
import shutil
import time
from collections.abc import Sequence
from pathlib import Path

import pytest

from aethens.adapters import load_harbor_task, load_task, load_tasks
from aethens.audit import run_audit
from aethens.cache import cache_key
from aethens.checks import C007RewardHacking, Check, CheckContext
from aethens.cli import main
from aethens.cli.main import ALL_CHECKS
from aethens.errors import AuditConfigError, ImporterError, SchemaError
from aethens.harbor.cases import read_source
from aethens.harbor.reward import harbor_reward_from_output, read_reward_file, run_passed
from aethens.harbor.scan import scan_harbor
from aethens.importers.harbor import scan_harbor_task
from aethens.models import Budget, Finding, Task
from aethens.runner import RunResult, RunSpec
from fakes import FakeRunner, overlay_name, result
from harbor_fixtures import CLEAN_PY, REWARD_JSON_TEST_SH, write_harbor_task

PLAIN_ADD = Path(__file__).parent / "fixtures" / "plain-add"
V1_CHECKS = [check_id for check_id in ALL_CHECKS if check_id != "C008"]
MIB = 1024 * 1024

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


def _v1_with_harbor_files(root: Path) -> Path:
    """An aethens-task/v1 task that still has the Harbor files it was made from."""
    write_harbor_task(
        root, language="python", test_name="test_x.py", test_body=CLEAN_PY, test_sh=TB2_TEST_SH
    )
    return shutil.copytree(PLAIN_ADD, root, dirs_exist_ok=True)


def _never(_spec: RunSpec, _i: int) -> RunResult:
    raise AssertionError("no run may start")


@pytest.mark.parametrize("check_id", V1_CHECKS)
def test_a_check_that_runs_the_verifier_refuses_a_harbor_directory(
    tmp_path: Path, check_id: str
) -> None:
    ctx = CheckContext(FakeRunner(_never), 0, Budget.SMOKE)
    with pytest.raises(AuditConfigError, match=f"{check_id} cannot check demo: .*C008 only"):
        run_audit([load_task(PLAIN_ADD), _harbor(tmp_path)], [ALL_CHECKS[check_id]()], ctx)


def test_c008_refuses_a_task_without_harbor_files(tmp_path: Path) -> None:
    ctx = CheckContext(FakeRunner(_never), 0, Budget.SMOKE)
    with pytest.raises(AuditConfigError, match="C008 cannot check plain-add: it reads Harbor"):
        run_audit([_harbor(tmp_path), load_task(PLAIN_ADD)], [ALL_CHECKS["C008"]()], ctx)


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """The checks the CLI starts. It does not run them, and it must not need Docker before that."""
    seen: list[str] = []

    def record(_tasks: Sequence[Task], checks: Sequence[Check], *_a: object, **_k: object) -> None:
        seen.extend(check.id for check in checks)
        raise AuditConfigError("stopped by the test")

    monkeypatch.setattr(importlib.import_module("aethens.cli.main"), "run_audit", record)
    return seen


def test_cli_runs_every_check_on_a_v1_task_that_kept_its_harbor_files(
    tmp_path: Path, started: list[str]
) -> None:
    root = str(_v1_with_harbor_files(tmp_path / "both"))
    assert main(["audit", root, "--unsafe-local", "--no-cache"]) == 2
    assert started == V1_CHECKS
    started.clear()
    assert main(["audit", root, "--check", "C008", "--no-cache"]) == 2
    assert started == ["C008"]


@pytest.mark.parametrize(
    ("folders", "options", "refused"),
    [
        (("v1", "harbor"), [], "C001 cannot check demo"),
        (("v1", "harbor"), ["--check", "C008"], "C008 cannot check plain-add"),
        (("harbor",), ["--check", "C001"], "C001 cannot check demo"),
        (("v1",), ["--check", "C001", "--check", "C008"], "C008 cannot check plain-add"),
    ],
)
def test_cli_refuses_a_check_for_the_wrong_format_before_docker_is_needed(
    tmp_path: Path,
    started: list[str],
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    folders: Sequence[str],
    options: list[str],
    refused: str,
) -> None:
    monkeypatch.setenv("PATH", "")
    if "v1" in folders:
        shutil.copytree(PLAIN_ADD, tmp_path / "suite" / "v1")
    if "harbor" in folders:
        shutil.copytree(_harbor(tmp_path).root, tmp_path / "suite" / "harbor")
    assert main(["audit", str(tmp_path / "suite"), "--no-cache", *options]) == 2
    assert started == []
    error = capsys.readouterr().err
    assert refused in error and "in separate runs" in error


def test_c008_reads_what_max_file_bytes_allows_and_says_so_in_the_repro(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    root = write_harbor_task(
        tmp_path / "big",
        language="python",
        test_name="test_big.py",
        test_body="def test_x():\n    pass\n#" + "x" * (6 * MIB),
        test_sh=REWARD_JSON_TEST_SH,
    )
    assert main(["audit", str(root), "--no-cache"]) == 0
    coverage = json.loads(capsys.readouterr().out)["coverage"]
    assert "tests/test_big.py" in coverage[0]["stats"]["skipped"]
    assert main(["audit", str(root), "--no-cache", "--max-file-bytes", str(8 * MIB)]) == 1
    (finding,) = json.loads(capsys.readouterr().out)["findings"]
    assert main([*shlex.split(finding["repro"])[1:], "--no-cache"]) == 1
    (again,) = json.loads(capsys.readouterr().out)["findings"]
    assert again == finding


def test_the_file_limit_is_part_of_the_cache_key(tmp_path: Path) -> None:
    (task,) = load_tasks(_harbor(tmp_path).root)
    runner = FakeRunner(_never)
    keys = {
        cache_key(
            task,
            [ALL_CHECKS["C008"]()],
            CheckContext(runner, 0, Budget.SMOKE, max_file_bytes=limit),
            environment="test",
        )
        for limit in (None, 6 * MIB, 8 * MIB)
    }
    assert len(keys) == 3


def test_blank_lines_do_not_make_c008_quadratic() -> None:
    r"""A leading ``\s`` in the test-declaration pattern was quadratic on blank lines."""
    text = "\n" * 80_000
    t0 = time.monotonic()
    assert read_source(text, "python").cases == ()
    assert time.monotonic() - t0 < 0.5


@pytest.mark.parametrize(
    ("source", "hit"),
    [
        ("def test_x():\n    assert True\n", True),
        ("def test_x():\n    assert 1\n", True),
        ("def test_x():\n    assert 1 == f()\n", False),
        ("def test_x():\n    assert 1 <= f()\n", False),
        ("def test_x():\n    assert True is f()\n", False),
        ('func TestX(t *testing.T) {\n\tt.Log("ok")\n}\n', False),
        # Nothing always true here: this test can only fail.
        ("func TestX(t *testing.T) {\n\tif true { t.Fatal(1) }\n}\n", False),
    ],
)
def test_always_true_needs_the_end_of_the_expression(source: str, hit: bool) -> None:
    (case,) = read_source(source, "go" if source.startswith("func") else "python").cases
    assert (case.trivial and not case.can_fail) is hit


@pytest.mark.parametrize(
    "script",
    [
        ': > "$RUN_LOG" 2>/dev/null || true\npytest tests\necho 1 > /logs/verifier/reward.txt\n',
        "mkdir -p /logs || true\npytest tests\necho 1 > /logs/verifier/reward.txt\n",
        "kill $SERVER 2>/dev/null || true\npytest tests\necho 1 > /logs/verifier/reward.txt\n",
    ],
)
def test_setup_or_true_is_not_a_swallowed_test_failure(tmp_path: Path, script: str) -> None:
    root = write_harbor_task(
        tmp_path / "ok",
        language="python",
        test_name="test_x.py",
        test_body=CLEAN_PY,
        test_sh="#!/bin/bash\nset -e\n" + script,
    )
    assert scan_harbor(load_harbor_task(root)).hits == ()
    # Without errexit nothing reads the status of pytest, and that is the same finding.
    (root / "tests" / "test.sh").write_text("#!/bin/bash\n" + script)
    (hit,) = scan_harbor(load_harbor_task(root)).hits
    assert hit.kind == "swallowed-failure"
    assert "never checked" in hit.detail


def test_test_command_or_true_is_still_a_swallowed_failure(tmp_path: Path) -> None:
    root = write_harbor_task(
        tmp_path / "bad",
        language="python",
        test_name="test_x.py",
        test_body=CLEAN_PY,
        test_sh=("#!/bin/bash\npytest tests || true\necho 1 > /logs/verifier/reward.txt\nexit 0\n"),
    )
    assert any(h.kind == "swallowed-failure" for h in scan_harbor(load_harbor_task(root)).hits)


@pytest.mark.parametrize(
    ("toml", "ok"),
    [
        ('[metadata]\nlanguage = "python"\n[verifier]\ntimeout_sec = inf\n', True),
        ('[metadata]\nlanguage = "python"\n[verifier]\ntimeout_sec = nan\n', True),
        ("x = " + "9" * 5000 + "\n", False),
        ("x = " + "[" * 3000 + "]" * 3000 + "\n", False),
    ],
)
def test_odd_task_toml_is_a_schema_error_not_a_crash(tmp_path: Path, toml: str, ok: bool) -> None:
    root = write_harbor_task(
        tmp_path / "t",
        language="python",
        test_name="test_x.py",
        test_body=CLEAN_PY,
        test_sh=REWARD_JSON_TEST_SH,
    )
    (root / "task.toml").write_text(toml, encoding="utf-8")
    if ok:
        assert load_harbor_task(root).task.timeout_s == 60
    else:
        with pytest.raises(SchemaError):
            load_harbor_task(root)


def test_importer_scan_reports_unreadable_toml(tmp_path: Path) -> None:
    root = write_harbor_task(
        tmp_path / "t",
        language="python",
        test_name="test_x.py",
        test_body=CLEAN_PY,
        test_sh=REWARD_JSON_TEST_SH,
    )
    (root / "task.toml").write_bytes(b"\xff")
    with pytest.raises(ImporterError, match=r"task\.toml"):
        scan_harbor_task(root)
