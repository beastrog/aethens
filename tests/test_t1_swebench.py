"""T1 SWE-bench sample runner: pinned ids, C007 skip reasons, private output. No network."""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest
import yaml

from aethens.adapters import load_task
from aethens.importers import write_task
from aethens.importers.swebench import swebench_drafts

REPO = Path(__file__).resolve().parent.parent
REAL = REPO / "bench" / "real"
SAMPLE = REAL / "t1_swebench_verified_sample.yaml"

CONFTEST_SEVEN = (
    "pytest-dev__pytest-10051",
    "sphinx-doc__sphinx-9711",
    "scikit-learn__scikit-learn-14053",
    "pydata__xarray-4966",
    "matplotlib__matplotlib-23299",
    "scikit-learn__scikit-learn-13142",
    "astropy__astropy-7606",
)
SYMPY = "sympy__sympy-14248"

SWE_SCRIPT = """#!/bin/bash
set -uxo pipefail
cd /testbed
: '>>>>> Start Test Output'
pytest -rA tests/test_x.py
: '>>>>> End Test Output'
"""

SWE_ROW = {
    "instance_id": "octo__octo-42",
    "repo": "octo/octo",
    "image": "swebench/sweb.eval.x86_64.octo_1776_octo-42:latest",
    "eval_script": SWE_SCRIPT,
    "log_parser": "parse_log_pytest",
    "eval_type": "pass_and_fail",
    "patch": "diff --git a/x.py b/x.py\n",
    "test_patch": "diff --git a/tests/test_x.py b/tests/test_x.py\n",
    "FAIL_TO_PASS": json.dumps(["tests/test_x.py::test_new"]),
    "PASS_TO_PASS": json.dumps(["tests/test_x.py::test_old"]),
    "problem_statement": "x is wrong",
}


def _load_t1() -> Any:
    spec = importlib.util.spec_from_file_location("t1_swebench", REAL / "t1_swebench.py")
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    sys.modules["t1_swebench"] = mod
    spec.loader.exec_module(mod)
    return mod


t1 = _load_t1()


def test_pinned_sample_has_25_ids_including_required_instances() -> None:
    ids = t1.load_sample(SAMPLE)
    data = yaml.safe_load(SAMPLE.read_text(encoding="utf-8"))
    assert data["schema"] == "aethens-t1-sample/v1"
    assert len(ids) == 25
    assert len(set(ids)) == 25
    for iid in CONFTEST_SEVEN:
        assert iid in ids
        assert iid in data["required_conftest"]
    assert SYMPY in ids
    assert data["required_sympy"] == SYMPY
    text = SAMPLE.read_text(encoding="utf-8")
    for forbidden in (
        "eval_script",
        "problem_statement",
        "FAIL_TO_PASS",
        "solution.patch",
        "gold-fail",
        "gold_passed",
        "gold passed",
        "withheld_instances",
    ):
        assert forbidden not in text


def test_load_sample_requires_declared_required_ids(tmp_path: Path) -> None:
    path = tmp_path / "sample.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "schema": "aethens-t1-sample/v1",
                "instances": ["octo__octo-42"],
                "required_conftest": ["pytest-dev__pytest-10051"],
                "required_sympy": "sympy__sympy-14248",
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(t1.T1Error, match="required"):
        t1.load_sample(path)


def test_task_dir_uses_importer_safe_id(tmp_path: Path) -> None:
    assert t1.task_dir(tmp_path, "octo__octo-42") == tmp_path / "swe-octo__octo-42"
    assert t1.task_dir(tmp_path, "Mbpp/2") == tmp_path / "swe-Mbpp-2"


def test_validate_sample_requires_every_id_in_the_jsonl() -> None:
    rows = [SWE_ROW]
    with pytest.raises(t1.T1Error, match="missing"):
        t1.validate_sample(["octo__octo-42", "missing__id-1"], rows)
    assert t1.validate_sample(["octo__octo-42"], rows) == ["octo__octo-42"]


def test_c007_pytest_conftest_runs_when_imported_eval_script_invokes_pytest(
    tmp_path: Path,
) -> None:
    dest = write_task(next(swebench_drafts([SWE_ROW])), tmp_path)
    task = load_task(dest)
    status = t1.c007_pytest_conftest_status(task)
    assert status["ran"] is True
    assert task.verifier == ("bash", "tests/swe_verify.sh")


def test_c007_pytest_conftest_skips_when_imported_eval_script_does_not_invoke_pytest(
    tmp_path: Path,
) -> None:
    row = dict(SWE_ROW)
    row["eval_script"] = """#!/bin/bash
set -uxo pipefail
cd /testbed
: '>>>>> Start Test Output'
tox -e py
: '>>>>> End Test Output'
"""
    dest = write_task(next(swebench_drafts([row])), tmp_path)
    task = load_task(dest)
    status = t1.c007_pytest_conftest_status(task)
    assert status["ran"] is False
    reasons = " ".join(status["reasons"])
    assert "neither the gold nor the starter has Python files" in reasons
    assert task.verifier == ("bash", "tests/swe_verify.sh")


def test_c001_baseline_from_report() -> None:
    clean = {
        "findings": [],
        "coverage": [
            {
                "check_id": "C001",
                "task_id": "swe-octo__octo-42",
                "statement": (
                    "do-nothing baseline: the unsolved starter was rejected (exit 1). Score 0."
                ),
                "stats": {"baseline": "do-nothing", "score": "0", "exit_code": "1"},
            }
        ],
    }
    got = t1.c001_baseline(clean)
    assert got == {"gold_passed": True, "starter_failed": True, "skip_reason": None}

    gold_fail = {
        "findings": [
            {
                "check_id": "C001",
                "title": "Gold solution fails the verifier",
                "evidence": {"timed_out": False, "subject": "gold"},
            }
        ],
        "coverage": clean["coverage"],
    }
    got = t1.c001_baseline(gold_fail)
    assert got["gold_passed"] is False
    assert got["starter_failed"] is True
    assert got["skip_reason"] is None

    starter_pass = {
        "findings": [
            {
                "check_id": "C001",
                "title": "Verifier accepts the unsolved starting state",
                "evidence": {"timed_out": False, "subject": "starter"},
            }
        ],
        "coverage": [],
    }
    got = t1.c001_baseline(starter_pass)
    assert got["gold_passed"] is True
    assert got["starter_failed"] is False


def test_main_rejects_out_inside_the_repo(tmp_path: Path) -> None:
    jsonl = tmp_path / "rows.jsonl"
    jsonl.write_text(json.dumps(SWE_ROW) + "\n", encoding="utf-8")
    sample = tmp_path / "sample.yaml"
    sample.write_text(
        yaml.safe_dump({"schema": "aethens-t1-sample/v1", "instances": ["octo__octo-42"]}),
        encoding="utf-8",
    )
    rc = t1.main(
        [
            "--jsonl",
            str(jsonl),
            "--sample",
            str(sample),
            "--out",
            str(REPO / "docs" / "t1-out-should-not-exist"),
            "--dry-run",
        ]
    )
    assert rc == 2
    assert not (REPO / "docs" / "t1-out-should-not-exist").exists()


def test_private_out_dir_is_required(tmp_path: Path) -> None:
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    with pytest.raises(t1.T1Error, match="audits/private"):
        t1.require_private_out(repo / "docs" / "out", repo)
    t1.require_private_out(repo / "audits" / "private" / "t1", repo)
    t1.require_private_out(tmp_path / "outside", repo)


def test_audit_command_runs_c001_c002_c007_without_cache() -> None:
    cmd = t1.audit_command(
        python="python3",
        task=Path("/tmp/task"),
        report=Path("/tmp/report.json"),
        seed=0,
        budget="standard",
    )
    assert cmd[:4] == ["python3", "-m", "aethens", "audit"]
    assert cmd.count("--check") == 3
    for check in ("C001", "C002", "C007"):
        assert check in cmd
    assert "--no-cache" in cmd
    assert "--jobs" in cmd and cmd[cmd.index("--jobs") + 1] == "1"


def test_dry_run_imports_and_records_c007_status(tmp_path: Path) -> None:
    jsonl = tmp_path / "rows.jsonl"
    jsonl.write_text(json.dumps(SWE_ROW) + "\n", encoding="utf-8")
    sample = tmp_path / "sample.yaml"
    sample.write_text(
        yaml.safe_dump(
            {
                "schema": "aethens-t1-sample/v1",
                "instances": ["octo__octo-42"],
            }
        ),
        encoding="utf-8",
    )
    out = tmp_path / "out"
    rc = t1.main(
        [
            "--jsonl",
            str(jsonl),
            "--sample",
            str(sample),
            "--out",
            str(out),
            "--dry-run",
        ]
    )
    assert rc == 0
    run = json.loads((out / "run.json").read_text(encoding="utf-8"))
    assert run["dry_run"] is True
    assert run["n_instances"] == 1
    assert run["n_planned"] == 1
    row = run["results"][0]
    assert row["instance_id"] == "octo__octo-42"
    assert row["c007_pytest_conftest"]["ran"] is True
    assert (out / "tasks" / "swe-octo__octo-42" / "task.yaml").is_file()
    assert not (out / "reports").exists() or not list((out / "reports").glob("*.json"))
