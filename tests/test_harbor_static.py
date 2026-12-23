"""C008 static Harbor verifier checks across Go, TypeScript, JavaScript, Rust, Python."""

from __future__ import annotations

from pathlib import Path

import pytest

from aethens.checks.c008_harbor_verifier import C008HarborVerifier
from aethens.harbor.loader import load_harbor_task
from aethens.models import Budget, Severity
from fakes import FakeRunner, result
from harbor_fixtures import (
    ALWAYS_TRUE_JS,
    CLEAN_GO,
    CLEAN_JS,
    CLEAN_PY,
    CLEAN_RS,
    CLEAN_TEST_SH,
    CLEAN_TS,
    IGNORED_RS,
    REWARD_JSON_TEST_SH,
    SKIPPED_GO,
    SKIPPED_TS,
    SWALLOW_TEST_SH,
    VACUOUS_GO,
    VACUOUS_RS,
    VACUOUS_TS,
    write_harbor_task,
)

CTX_RUNNER = FakeRunner(lambda _s, _i: result(1))


def _findings(root: Path) -> list[str]:
    from aethens.checks.base import CheckContext

    task = load_harbor_task(root).task
    ctx = CheckContext(runner=CTX_RUNNER, seed=0, budget=Budget.SMOKE)
    return [f.title for f in C008HarborVerifier().run(task, ctx)]


def _severities(root: Path) -> list[Severity]:
    from aethens.checks.base import CheckContext

    task = load_harbor_task(root).task
    ctx = CheckContext(runner=CTX_RUNNER, seed=0, budget=Budget.SMOKE)
    return [f.severity for f in C008HarborVerifier().run(task, ctx)]


CLEAN = [
    ("go", "calc_test.go", CLEAN_GO, "go test ./...", {"tests/go.mod": "module calc\n"}),
    (
        "typescript",
        "add.test.ts",
        CLEAN_TS,
        "npx vitest run",
        {"tests/package.json": '{"name":"calc"}\n'},
    ),
    (
        "javascript",
        "add.test.js",
        CLEAN_JS,
        "npm test",
        {"tests/package.json": '{"name":"calc"}\n'},
    ),
    (
        "rust",
        "src/lib.rs",
        CLEAN_RS,
        "cargo test",
        {"tests/Cargo.toml": '[package]\nname="calc"\nversion="0.1.0"\n'},
    ),
    ("python", "test_add.py", CLEAN_PY, "python -m pytest tests/test_add.py", {}),
]


@pytest.mark.parametrize(("language", "name", "body", "command", "extra"), CLEAN)
def test_clean_go_ts_js_rust_python_are_silent(
    tmp_path: Path, language: str, name: str, body: str, command: str, extra: dict[str, str]
) -> None:
    root = write_harbor_task(
        tmp_path / f"clean-{language}",
        language=language,
        test_name=name,
        test_body=body,
        test_sh=CLEAN_TEST_SH.replace("go test ./...", command),
        extra_files=extra,
        task_id=f"clean-{language}",
    )
    assert command in (root / "tests" / "test.sh").read_text()
    assert _findings(root) == []


@pytest.mark.parametrize(("language", "name", "body", "command", "extra"), CLEAN)
def test_sound_tests_do_not_help_when_the_reward_ignores_them(
    tmp_path: Path, language: str, name: str, body: str, command: str, extra: dict[str, str]
) -> None:
    # Until v0.4.0 the test above used this script for its "clean" tasks. It gives reward 1 to
    # every solution: without `set -e` the exit status of the test command is dropped.
    root = write_harbor_task(
        tmp_path / f"ignored-{language}",
        language=language,
        test_name=name,
        test_body=body,
        test_sh=f"#!/bin/bash\n{command}\necho 1 > /logs/verifier/reward.txt\n",
        extra_files=extra,
        task_id=f"ignored-{language}",
    )
    assert _findings(root) == ["Harbor verifier: swallowed-failure in tests/test.sh"]
    assert _severities(root) == [Severity.ERROR]


def test_vacuous_go_ts_rust_are_errors(tmp_path: Path) -> None:
    cases = [
        ("go", "calc_test.go", VACUOUS_GO, CLEAN_TEST_SH),
        (
            "typescript",
            "add.test.ts",
            VACUOUS_TS,
            "#!/bin/bash\nnpx vitest run\necho 1 > /logs/verifier/reward.txt\n",
        ),
        (
            "rust",
            "src/lib.rs",
            VACUOUS_RS,
            "#!/bin/bash\ncargo test\necho 1 > /logs/verifier/reward.txt\n",
        ),
    ]
    for language, name, body, script in cases:
        root = write_harbor_task(
            tmp_path / f"vacuous-{language}",
            language=language,
            test_name=name,
            test_body=body,
            test_sh=script,
            task_id=f"vacuous-{language}",
        )
        titles = _findings(root)
        assert titles, language
        assert any("assert" in title.lower() or "vacuous" in title.lower() for title in titles)
        assert Severity.ERROR in _severities(root)


def test_skipped_and_ignored_tests_are_reported(tmp_path: Path) -> None:
    go = write_harbor_task(
        tmp_path / "skip-go",
        language="go",
        test_name="calc_test.go",
        test_body=SKIPPED_GO,
        test_sh=CLEAN_TEST_SH,
        task_id="skip-go",
    )
    ts = write_harbor_task(
        tmp_path / "skip-ts",
        language="typescript",
        test_name="add.test.ts",
        test_body=SKIPPED_TS,
        test_sh="#!/bin/bash\nnpx vitest run\necho 1 > /logs/verifier/reward.txt\n",
        task_id="skip-ts",
    )
    rs = write_harbor_task(
        tmp_path / "skip-rs",
        language="rust",
        test_name="src/lib.rs",
        test_body=IGNORED_RS,
        test_sh="#!/bin/bash\ncargo test\necho 1 > /logs/verifier/reward.txt\n",
        task_id="skip-rs",
    )
    for root in (go, ts, rs):
        titles = " ".join(_findings(root)).lower()
        assert "skip" in titles or "ignore" in titles or "disabled" in titles


def test_always_true_js_assertion_is_error(tmp_path: Path) -> None:
    root = write_harbor_task(
        tmp_path / "js-true",
        language="javascript",
        test_name="add.test.js",
        test_body=ALWAYS_TRUE_JS,
        test_sh="#!/bin/bash\nnode --test\necho 1 > /logs/verifier/reward.txt\n",
        task_id="js-true",
    )
    titles = " ".join(_findings(root)).lower()
    assert "always" in titles or "vacuous" in titles or "true" in titles


def test_swallowed_test_sh_failure_is_error(tmp_path: Path) -> None:
    root = write_harbor_task(
        tmp_path / "swallow",
        language="go",
        test_name="calc_test.go",
        test_body=CLEAN_GO,
        test_sh=SWALLOW_TEST_SH,
        task_id="swallow",
    )
    titles = " ".join(_findings(root)).lower()
    assert "swallow" in titles or "|| true" in titles or "exit 0" in titles
    assert Severity.ERROR in _severities(root)


def test_test_patch_vacuous_go_is_caught(tmp_path: Path) -> None:
    patch = (
        "diff --git a/calc_test.go b/calc_test.go\n"
        "new file mode 100644\n"
        "--- /dev/null\n"
        "+++ b/calc_test.go\n"
        "@@ -0,0 +1,6 @@\n"
        "+package calc\n"
        '+import "testing"\n'
        "+func TestAdd(t *testing.T) {\n"
        "+\t_ = Add(2, 3)\n"
        "+}\n"
    )
    root = write_harbor_task(
        tmp_path / "patch-go",
        language="go",
        test_name="test.patch",
        test_body=patch,
        test_sh=CLEAN_TEST_SH,
        task_id="patch-go",
    )
    assert _findings(root)


def test_environment_sitecustomize_is_not_a_finding(tmp_path: Path) -> None:
    root = write_harbor_task(
        tmp_path / "py-clean",
        language="python",
        test_name="test_add.py",
        test_body=CLEAN_PY,
        test_sh=REWARD_JSON_TEST_SH,
        extra_files={
            "environment/sitecustomize.py": "print('harness setup')\n",
            "tests/grader.py": "print('grade')\n",
        },
        task_id="py-clean",
    )
    assert _findings(root) == []


def test_c008_silent_on_aethens_v1_task() -> None:
    from aethens.adapters import load_task
    from aethens.checks.base import CheckContext

    repo = Path(__file__).resolve().parent.parent
    task = load_task(repo / "examples" / "add-two")
    ctx = CheckContext(runner=CTX_RUNNER, seed=0, budget=Budget.SMOKE)
    assert C008HarborVerifier().run(task, ctx) == []
