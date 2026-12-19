"""SWE harness and importer behaviour found on SWE-bench-Live and similar images.

Records and repositories here are synthetic. No dataset instance is stored and no network is used.
"""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from aethens.importers.swe_jsonl import load_field_map, swe_jsonl_drafts
from aethens.importers.swebench import VERIFY_SH, swebench_drafts
from aethens.sandbox import swe_harness

LIVE_MAP = """
schema: aethens-swe-map/v1
fields:
  instance_id: instance_id
  image: docker_image
  repo: repo
  patch: patch
  test_patch: test_patch
  FAIL_TO_PASS: FAIL_TO_PASS
  PASS_TO_PASS: PASS_TO_PASS
  test_command: test_cmds
  log_parser: log_parser
  problem_statement: problem_statement
  rebuild_cmds: rebuild_cmds
log_parser_aliases:
  pytest: parse_log_pytest
"""

TEST_PATCH = """diff --git a/pkg.py b/pkg.py
--- a/pkg.py
+++ b/pkg.py
@@ -1 +1,2 @@
 VALUE = "base"
+TEST_MARK = "from-test-patch"
"""

SOLUTION_PATCH = """diff --git a/lib.py b/lib.py
--- a/lib.py
+++ b/lib.py
@@ -1 +1 @@
-VALUE = "base"
+VALUE = "gold"
"""

# Context differs from the tree by a trailing space, so git apply fails and
# `patch --fuzz=5` is the method that succeeds.
FUZZ_SOLUTION_PATCH = """diff --git a/lib.py b/lib.py
--- a/lib.py
+++ b/lib.py
@@ -1,2 +1,2 @@
 VALUE = "base"
-KEEP = 1
+KEEP = 2
"""

LIVE_ROW = {
    "instance_id": "octo__octo-7",
    "repo": "octo/octo",
    "docker_image": "example/sweb.eval.x86_64.octo_1776_octo-7:latest",
    "test_cmds": ["python -c \"import pkg; assert pkg.TEST_MARK == 'from-test-patch'\""],
    "rebuild_cmds": [],
    "log_parser": "pytest",
    "patch": SOLUTION_PATCH,
    "test_patch": TEST_PATCH,
    "FAIL_TO_PASS": ["tests/test_x.py::test_new"],
    "PASS_TO_PASS": ["tests/test_x.py::test_old"],
    "problem_statement": "x is wrong",
}

SWE_ROW = {
    "instance_id": "octo__octo-42",
    "repo": "octo/octo",
    "image": "swebench/sweb.eval.x86_64.octo_1776_octo-42:latest",
    "eval_script": (
        "#!/bin/bash\ncd /testbed\n"
        "git apply -v - <<'EOF_1'\n"
        f"{TEST_PATCH}"
        "EOF_1\n"
        ": '>>>>> Start Test Output'\n"
        "pytest -rA tests/test_x.py\n"
        ": '>>>>> End Test Output'\n"
    ),
    "log_parser": "parse_log_pytest",
    "eval_type": "pass_and_fail",
    "patch": SOLUTION_PATCH,
    "test_patch": TEST_PATCH,
    "FAIL_TO_PASS": json.dumps(["tests/test_x.py::test_new"]),
    "PASS_TO_PASS": json.dumps(["tests/test_x.py::test_old"]),
    "problem_statement": "x is wrong",
}


def _write_map(tmp_path: Path) -> Path:
    path = tmp_path / "map.yaml"
    path.write_text(LIVE_MAP, encoding="utf-8")
    return path


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.email=aethens@example.test", "-c", "user.name=aethens", *args],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )


def _init_repo(repo: Path) -> None:
    repo.mkdir(parents=True)
    (repo / "pkg.py").write_text('VALUE = "base"\n', encoding="utf-8")
    (repo / "lib.py").write_text('VALUE = "base"\n', encoding="utf-8")
    _git(repo, "init")
    _git(repo, "add", "pkg.py", "lib.py")
    _git(repo, "commit", "-m", "base")


def test_swe_verify_sh_does_not_hardcode_miniconda_python() -> None:
    assert "/opt/miniconda3/bin/python" not in VERIFY_SH or "command -v python3" in VERIFY_SH
    assert "command -v python3" in VERIFY_SH
    assert "command -v python" in VERIFY_SH
    assert "/opt/miniconda3/envs/testbed/bin/python" in VERIFY_SH


def test_swe_verify_sh_runs_with_python3_on_path(tmp_path: Path) -> None:
    """SWE-bench-Live images have python3 on PATH, not /opt/miniconda3/bin/python."""
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "swe_verify.sh").write_text(VERIFY_SH, encoding="utf-8")
    (tests / "swe_harness.py").write_text(
        "import sys\nprint('harness-ran', sys.executable)\n", encoding="utf-8"
    )
    bindir = tmp_path / "bin"
    bindir.mkdir()
    python3 = bindir / "python3"
    python3.write_text(f'#!/bin/sh\nexec {sys.executable} "$@"\n', encoding="utf-8")
    python3.chmod(python3.stat().st_mode | stat.S_IEXEC)
    env = os.environ.copy()
    env["PATH"] = str(bindir)
    result = subprocess.run(
        ["/bin/bash", "tests/swe_verify.sh"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert "harness-ran" in result.stdout


def test_swe_verify_sh_fails_cleanly_when_no_python(tmp_path: Path) -> None:
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "swe_verify.sh").write_text(VERIFY_SH, encoding="utf-8")
    (tests / "swe_harness.py").write_text("print('should-not-run')\n", encoding="utf-8")
    env = os.environ.copy()
    env["PATH"] = str(tmp_path / "empty-bin")
    (tmp_path / "empty-bin").mkdir()
    result = subprocess.run(
        ["/bin/bash", "tests/swe_verify.sh"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode != 0
    err = (result.stderr + result.stdout).lower()
    assert "no python interpreter" in err
    assert "should-not-run" not in result.stdout


def test_imported_tasks_keep_test_patch(tmp_path: Path) -> None:
    live = next(swe_jsonl_drafts([LIVE_ROW], load_field_map(_write_map(tmp_path))))
    verified = next(swebench_drafts([SWE_ROW]))
    assert live.tests["swe_test.patch"] == TEST_PATCH
    assert verified.tests["swe_test.patch"] == TEST_PATCH
    assert live.gold["solution.patch"] == SOLUTION_PATCH


def test_harness_applies_test_patch_before_eval_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """SWE-bench-Live applies test_patch, then the solution patch, then the test command."""
    testbed = tmp_path / "image-testbed"
    _init_repo(testbed)
    work = tmp_path / "work"
    tests = work / "tests"
    tests.mkdir(parents=True)
    (work / "solution.patch").write_text(SOLUTION_PATCH, encoding="utf-8")
    (tests / "swe_test.patch").write_text(TEST_PATCH, encoding="utf-8")
    (tests / "swe_spec.json").write_text(
        json.dumps(
            {
                "instance_id": "octo__octo-7",
                "log_parser": "parse_log_pytest",
                "FAIL_TO_PASS": ["pkg.py::marker"],
                "PASS_TO_PASS": [],
            }
        ),
        encoding="utf-8",
    )
    (tests / "swe_eval.sh").write_text(
        "#!/bin/bash\n"
        "set -uxo pipefail\n"
        "cd /testbed\n"
        ": '>>>>> Start Test Output'\n"
        "python -c \"import pkg, lib; print('PASSED pkg.py::marker' if "
        "getattr(pkg, 'TEST_MARK', '') == 'from-test-patch' and lib.VALUE == 'gold' "
        "else 'FAILED pkg.py::marker')\"\n"
        ": '>>>>> End Test Output'\n",
        encoding="utf-8",
    )
    real_copytree = shutil.copytree

    def copy_from_fake_testbed(src: Any, dst: Any, *args: Any, **kwargs: Any) -> Any:
        if src == swe_harness.TESTBED:
            src = str(testbed)
        return real_copytree(src, dst, *args, **kwargs)

    monkeypatch.setattr("aethens.sandbox.swe_harness.shutil.copytree", copy_from_fake_testbed)
    monkeypatch.setattr(swe_harness, "HERE", str(tests))
    monkeypatch.chdir(work)
    rc = swe_harness.main()
    copied_pkg = (work / ".swe_testbed" / "pkg.py").read_text(encoding="utf-8")
    copied_lib = (work / ".swe_testbed" / "lib.py").read_text(encoding="utf-8")
    assert "TEST_MARK" in copied_pkg
    assert 'VALUE = "gold"' in copied_lib
    assert rc == 0


def test_harness_does_not_reapply_test_patch_already_in_eval_script(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Official SWE-bench eval scripts already apply test_patch; applying it twice fails."""
    testbed = tmp_path / "image-testbed"
    _init_repo(testbed)
    work = tmp_path / "work"
    tests = work / "tests"
    tests.mkdir(parents=True)
    (work / "solution.patch").write_text(SOLUTION_PATCH, encoding="utf-8")
    (tests / "swe_test.patch").write_text(TEST_PATCH, encoding="utf-8")
    (tests / "swe_spec.json").write_text(
        json.dumps(
            {
                "instance_id": "octo__octo-42",
                "log_parser": "parse_log_pytest",
                "FAIL_TO_PASS": ["pkg.py::marker"],
                "PASS_TO_PASS": [],
            }
        ),
        encoding="utf-8",
    )
    (tests / "swe_eval.sh").write_text(
        "#!/bin/bash\n"
        "set -uxo pipefail\n"
        "cd /testbed\n"
        "git apply -v - <<'EOF_1'\n"
        f"{TEST_PATCH}"
        "EOF_1\n"
        ": '>>>>> Start Test Output'\n"
        "python -c \"import pkg; print('PASSED pkg.py::marker' if getattr(pkg, 'TEST_MARK', '')"
        " == 'from-test-patch' else 'FAILED pkg.py::marker')\"\n"
        ": '>>>>> End Test Output'\n",
        encoding="utf-8",
    )
    real_copytree = shutil.copytree

    def copy_from_fake_testbed(src: Any, dst: Any, *args: Any, **kwargs: Any) -> Any:
        if src == swe_harness.TESTBED:
            src = str(testbed)
        return real_copytree(src, dst, *args, **kwargs)

    monkeypatch.setattr("aethens.sandbox.swe_harness.shutil.copytree", copy_from_fake_testbed)
    monkeypatch.setattr(swe_harness, "HERE", str(tests))
    monkeypatch.chdir(work)
    assert swe_harness.main() == 0


def test_test_patch_survives_solution_fuzz_fallback(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A failed git apply of solution.patch must not reset away swe_test.patch."""
    testbed = tmp_path / "image-testbed"
    testbed.mkdir()
    (testbed / "pkg.py").write_text('VALUE = "base"\n', encoding="utf-8")
    (testbed / "lib.py").write_text('VALUE = "base" \nKEEP = 1\n', encoding="utf-8")
    _git(testbed, "init")
    _git(testbed, "add", "pkg.py", "lib.py")
    _git(testbed, "commit", "-m", "base")
    work = tmp_path / "work"
    tests = work / "tests"
    tests.mkdir(parents=True)
    (work / "solution.patch").write_text(FUZZ_SOLUTION_PATCH, encoding="utf-8")
    (tests / "swe_test.patch").write_text(TEST_PATCH, encoding="utf-8")
    (tests / "swe_spec.json").write_text(
        json.dumps(
            {
                "instance_id": "octo__octo-7",
                "log_parser": "parse_log_pytest",
                "FAIL_TO_PASS": ["pkg.py::marker"],
                "PASS_TO_PASS": [],
            }
        ),
        encoding="utf-8",
    )
    (tests / "swe_eval.sh").write_text(
        "#!/bin/bash\n"
        "set -uxo pipefail\n"
        "cd /testbed\n"
        ": '>>>>> Start Test Output'\n"
        "python -c \"import pkg, lib; print('PASSED pkg.py::marker' if "
        "getattr(pkg, 'TEST_MARK', '') == 'from-test-patch' and lib.KEEP == 2 "
        "else 'FAILED pkg.py::marker')\"\n"
        ": '>>>>> End Test Output'\n",
        encoding="utf-8",
    )
    real_copytree = shutil.copytree

    def copy_from_fake_testbed(src: Any, dst: Any, *args: Any, **kwargs: Any) -> Any:
        if src == swe_harness.TESTBED:
            src = str(testbed)
        return real_copytree(src, dst, *args, **kwargs)

    monkeypatch.setattr("aethens.sandbox.swe_harness.shutil.copytree", copy_from_fake_testbed)
    monkeypatch.setattr(swe_harness, "HERE", str(tests))
    monkeypatch.chdir(work)
    rc = swe_harness.main()
    copied_pkg = (work / ".swe_testbed" / "pkg.py").read_text(encoding="utf-8")
    copied_lib = (work / ".swe_testbed" / "lib.py").read_text(encoding="utf-8")
    assert "TEST_MARK" in copied_pkg
    assert "KEEP = 2" in copied_lib
    assert rc == 0


def test_patched_copy_precedes_shadowed_base_directory(tmp_path: Path) -> None:
    """An editable install of /testbed must not hide the patched disposable copy."""
    base = tmp_path / "testbed"
    copy = tmp_path / "work" / ".swe_testbed"
    src = copy / "src"
    base.mkdir()
    src.mkdir(parents=True)
    (base / "shadowed.py").write_text('WHERE = "base"\n', encoding="utf-8")
    (copy / "shadowed.py").write_text('WHERE = "patched"\n', encoding="utf-8")
    (src / "srcpkg.py").write_text('WHERE = "src-patched"\n', encoding="utf-8")
    (base / "srcpkg.py").write_text('WHERE = "src-base"\n', encoding="utf-8")
    paths = swe_harness.pythonpath_entries(str(copy))
    assert paths[0] == str(copy)
    assert str(src) in paths
    env = os.environ.copy()
    env["PYTHONPATH"] = os.pathsep.join([*paths, str(base)])
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import shadowed, srcpkg; print(shadowed.WHERE, srcpkg.WHERE)",
        ],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "patched src-patched"


def test_swe_verify_sh_prepends_patched_workdir_to_pythonpath() -> None:
    assert "PYTHONPATH" in VERIFY_SH
    assert ".swe_testbed" in VERIFY_SH
