"""Batch summary aethens-summary/v1 (T3): KEEP/FIX/DROP, schema, limits, determinism."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path

import jsonschema
import pytest

from aethens import __version__
from aethens.adapters import load_tasks
from aethens.audit import run_audit
from aethens.checks import C001GoldSanity, C004MutationProbes, CheckContext
from aethens.models import Budget, Confidence, Evidence, Finding, Report, Severity
from aethens.runner import RunResult, RunSpec
from aethens.stats import clopper_pearson
from aethens.summary import (
    LIMITS_NOTE,
    SUMMARY_SCHEMA,
    SkippedTask,
    build_summary,
    render_summary_json,
    render_summary_markdown,
    verdict_for_task,
)
from fakes import FakeRunner, result

REPO = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((REPO / "docs" / "summary-schema.json").read_text(encoding="utf-8"))
REPORT_SCHEMA = json.loads((REPO / "docs" / "report-schema.json").read_text(encoding="utf-8"))
GOLDEN = REPO / "bench" / "summary-golden.json"


def _evidence() -> Evidence:
    return Evidence(
        subject="gold",
        command=("python", "-m", "unittest"),
        observed="exit 1",
        exit_codes=(1,),
        timed_out=False,
        stdout_tail="",
        stderr_tail="",
    )


def _finding(
    *,
    task_id: str,
    check_id: str,
    severity: Severity,
    title: str = "finding",
) -> Finding:
    return Finding(
        id=f"{check_id}-{task_id}-abcd1234",
        check_id=check_id,
        severity=severity,
        task_id=task_id,
        title=title,
        detail="detail",
        evidence=_evidence(),
        repro=f"aethens audit {task_id} --check {check_id} --seed 0 --budget smoke",
        seed=0,
        confidence=Confidence.CONFIRMED,
        limits="limits",
    )


def _report(
    task_ids: tuple[str, ...],
    findings: tuple[Finding, ...],
    *,
    checks: tuple[str, ...] = ("C001", "C002", "C003", "C004", "C005", "C006", "C007"),
    seed: int = 0,
    budget: Budget = Budget.SMOKE,
) -> Report:
    return Report(
        tool_version=__version__,
        task_ids=task_ids,
        checks_run=checks,
        budget=budget,
        seed=seed,
        findings=findings,
        coverage=(),
        started_at="2026-12-19T00:00:00+00:00",
        duration_s=1.5,
    )


def test_report_schema_stays_v2() -> None:
    assert REPORT_SCHEMA["properties"]["schema"]["const"] == "aethens-report/v2"


def test_summary_schema_is_valid_json_schema() -> None:
    jsonschema.Draft202012Validator.check_schema(SCHEMA)
    assert SCHEMA["properties"]["schema"]["const"] == "aethens-summary/v1"


def test_drop_when_c001_has_an_error() -> None:
    findings = (
        _finding(task_id="t", check_id="C001", severity=Severity.ERROR),
        _finding(task_id="t", check_id="C007", severity=Severity.ERROR),
    )
    assert verdict_for_task("t", findings) == "DROP"


def test_fix_when_any_other_finding_is_error_or_warning() -> None:
    warning = (_finding(task_id="t", check_id="C003", severity=Severity.WARNING),)
    error = (_finding(task_id="t", check_id="C007", severity=Severity.ERROR),)
    assert verdict_for_task("t", warning) == "FIX"
    assert verdict_for_task("t", error) == "FIX"


def test_keep_when_only_info_or_nothing() -> None:
    info = (_finding(task_id="t", check_id="C004", severity=Severity.INFO),)
    assert verdict_for_task("t", info) == "KEEP"
    assert verdict_for_task("t", ()) == "KEEP"


def test_info_never_changes_a_fix_or_drop() -> None:
    drop = (
        _finding(task_id="t", check_id="C001", severity=Severity.ERROR),
        _finding(task_id="t", check_id="C004", severity=Severity.INFO),
    )
    fix = (
        _finding(task_id="t", check_id="C006", severity=Severity.WARNING),
        _finding(task_id="t", check_id="C004", severity=Severity.INFO),
    )
    assert verdict_for_task("t", drop) == "DROP"
    assert verdict_for_task("t", fix) == "FIX"


def test_summary_counts_interval_and_skipped() -> None:
    findings = (
        _finding(task_id="keep", check_id="C004", severity=Severity.INFO),
        _finding(task_id="fix", check_id="C003", severity=Severity.WARNING),
        _finding(task_id="drop", check_id="C001", severity=Severity.ERROR),
        _finding(task_id="err", check_id="C007", severity=Severity.ERROR),
    )
    report = _report(("keep", "fix", "drop", "err"), findings)
    skipped = (SkippedTask(task_id="missing", reason="task.yaml could not be loaded"),)
    summary = build_summary(report, skipped=skipped)
    data = json.loads(render_summary_json(summary))
    jsonschema.validate(data, SCHEMA)
    assert data["schema"] == SUMMARY_SCHEMA
    assert data["tool_version"] == __version__
    assert data["seed"] == 0
    assert data["budget"] == "smoke"
    assert data["limits"] == LIMITS_NOTE
    assert "not a proof that a verifier is sound" in data["limits"]
    assert [row["task_id"] for row in data["tasks_audited"]] == ["keep", "fix", "drop", "err"]
    assert [row["verdict"] for row in data["tasks_audited"]] == ["KEEP", "FIX", "DROP", "FIX"]
    assert data["tasks_skipped"] == [
        {"task_id": "missing", "reason": "task.yaml could not be loaded"}
    ]
    assert data["findings_by_severity"] == {"error": 2, "warning": 1, "info": 1}
    assert data["findings_by_check"]["C001"] == {"error": 1, "warning": 0, "info": 0}
    assert data["findings_by_check"]["C004"] == {"error": 0, "warning": 0, "info": 1}
    # Two of four audited tasks have at least one error (drop, err). Warning-only is not counted.
    share = data["tasks_with_error"]
    assert share["count"] == 2
    assert share["n"] == 4
    assert share["share"] == 0.5
    lo, hi = clopper_pearson(2, 4)
    assert share["interval"]["low"] == lo
    assert share["interval"]["high"] == hi
    assert share["interval"]["method"] == "clopper-pearson"
    assert share["confidence"] == 0.95
    assert "started_at" not in data and "duration_s" not in data


def test_summary_of_a_large_batch() -> None:
    """2,000 tasks, 20,000 findings: --summary-out ended with an OverflowError after the audit."""
    ids = tuple(f"task-{n}" for n in range(2000))
    findings = tuple(
        _finding(
            task_id=task_id,
            check_id="C004" if k else "C007",
            severity=Severity.ERROR if k == 0 and n % 2 else Severity.INFO,
        )
        for n, task_id in enumerate(ids)
        for k in range(10)
    )
    start = time.process_time()
    data = build_summary(_report(ids, findings)).to_dict()
    assert time.process_time() - start < 10
    jsonschema.validate(data, SCHEMA)
    assert data["verdict_counts"] == {"KEEP": 1000, "FIX": 1000, "DROP": 0}
    share = data["tasks_with_error"]
    assert share["count"] == 1000 and share["interval"]["low"] < 0.5 < share["interval"]["high"]


def test_markdown_repeats_the_soundness_limit() -> None:
    report = _report(("keep",), ())
    md = render_summary_markdown(build_summary(report))
    assert md.startswith("## Aethens summary")
    assert "KEEP" in md
    assert "not a proof that a verifier is sound" in md
    lowered = md.lower()
    for phrase in ("cannot be exploited", "is correct", "guaranteed", "secure"):
        assert phrase not in lowered


def test_schema_rejects_unknown_verdict() -> None:
    data = json.loads(render_summary_json(build_summary(_report(("keep",), ()))))
    data["tasks_audited"][0]["verdict"] = "MAYBE"
    try:
        jsonschema.validate(data, SCHEMA)
    except jsonschema.ValidationError:
        return
    raise AssertionError("schema accepted an unknown verdict")


def _aethens(*args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    argv = list(args)
    if argv and argv[0] == "audit" and "--no-cache" not in argv and "--cache-dir" not in argv:
        argv.append("--no-cache")
    return subprocess.run(
        [sys.executable, "-m", "aethens", *argv],
        cwd=cwd or REPO,
        capture_output=True,
        text=True,
        timeout=600,
    )


def test_audit_help_lists_summary_out() -> None:
    r = _aethens("audit", "--help")
    assert r.returncode == 0
    assert "--summary-out" in r.stdout


def test_summary_is_not_written_unless_summary_out_is_set(tmp_path: Path) -> None:
    r = _aethens(
        "audit",
        str(REPO / "examples" / "add-two"),
        "--unsafe-local",
        "--check",
        "C001",
        "--budget",
        "smoke",
        cwd=tmp_path,
    )
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["schema"] == "aethens-report/v2"
    assert not (tmp_path / "summary.json").exists()
    assert not (tmp_path / "summary.md").exists()
    assert not (REPO / "summary.json").exists()


def test_summary_out_writes_json_and_markdown(tmp_path: Path) -> None:
    out = tmp_path / "batch"
    r = _aethens(
        "audit",
        str(REPO / "examples" / "add-two"),
        "--unsafe-local",
        "--check",
        "C001",
        "--budget",
        "smoke",
        "--summary-out",
        str(out),
        cwd=tmp_path,
    )
    assert r.returncode == 0, r.stderr
    data = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    jsonschema.validate(data, SCHEMA)
    md = (out / "summary.md").read_text(encoding="utf-8")
    assert "not a proof that a verifier is sound" in md
    assert data["tasks_audited"][0]["task_id"] == "add-two"
    assert data["tasks_audited"][0]["verdict"] == "KEEP"


def test_multiple_tasks_do_not_write_summary_into_cwd(tmp_path: Path) -> None:
    r = _aethens(
        "audit",
        str(REPO / "examples"),
        "--unsafe-local",
        "--check",
        "C001",
        "--budget",
        "smoke",
        cwd=tmp_path,
    )
    assert r.returncode == 0, r.stderr
    assert not (tmp_path / "summary.json").exists()
    assert not (tmp_path / "summary.md").exists()
    report = json.loads(r.stdout)
    assert report["schema"] == "aethens-report/v2"
    assert report["task_ids"] == ["add-two", "word-format"]


def test_multiple_tasks_write_summary_when_summary_out_is_set(tmp_path: Path) -> None:
    out = tmp_path / "batch"
    r = _aethens(
        "audit",
        str(REPO / "examples"),
        "--unsafe-local",
        "--check",
        "C001",
        "--budget",
        "smoke",
        "--summary-out",
        str(out),
        cwd=tmp_path,
    )
    assert r.returncode == 0, r.stderr
    data = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    jsonschema.validate(data, SCHEMA)
    assert [row["task_id"] for row in data["tasks_audited"]] == ["add-two", "word-format"]
    assert (out / "summary.md").is_file()
    assert not (tmp_path / "summary.json").exists()
    report = json.loads(r.stdout)
    assert report["schema"] == "aethens-report/v2"


def test_readonly_cwd_without_summary_out_is_not_a_tool_error(tmp_path: Path) -> None:
    cwd = tmp_path / "ro"
    cwd.mkdir()
    cwd.chmod(0o555)
    try:
        r = _aethens(
            "audit",
            str(REPO / "examples"),
            "--unsafe-local",
            "--check",
            "C001",
            "--budget",
            "smoke",
            cwd=cwd,
        )
    finally:
        cwd.chmod(0o755)
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["schema"] == "aethens-report/v2"
    assert not (cwd / "summary.json").exists()


def test_summary_is_deterministic_under_seed_and_jobs(tmp_path: Path) -> None:
    args = (
        "audit",
        str(REPO / "examples"),
        "--unsafe-local",
        "--check",
        "C001",
        "--budget",
        "smoke",
        "--seed",
        "7",
    )
    first = tmp_path / "j1"
    second = tmp_path / "j1b"
    parallel = tmp_path / "j4"
    r1 = _aethens(*args, "--jobs", "1", "--summary-out", str(first), cwd=tmp_path)
    r1b = _aethens(*args, "--jobs", "1", "--summary-out", str(second), cwd=tmp_path)
    r4 = _aethens(*args, "--jobs", "4", "--summary-out", str(parallel), cwd=tmp_path)
    assert r1.returncode == r1b.returncode == r4.returncode == 0, r1.stderr + r4.stderr
    a = (first / "summary.json").read_text(encoding="utf-8")
    b = (second / "summary.json").read_text(encoding="utf-8")
    c = (parallel / "summary.json").read_text(encoding="utf-8")
    assert a == b == c
    assert (first / "summary.md").read_text(encoding="utf-8") == (
        parallel / "summary.md"
    ).read_text(encoding="utf-8")


def test_cache_resume_matches_clean_summary(tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    clean_dir = tmp_path / "clean"
    resume_dir = tmp_path / "resume"
    common = (
        "audit",
        str(REPO / "examples"),
        "--unsafe-local",
        "--check",
        "C001",
        "--budget",
        "smoke",
        "--jobs",
        "2",
    )
    clean = _aethens(*common, "--no-cache", "--summary-out", str(clean_dir), cwd=tmp_path)
    first = _aethens(
        *common, "--cache-dir", str(cache), "--summary-out", str(tmp_path / "warm"), cwd=tmp_path
    )
    resumed = _aethens(
        *common, "--cache-dir", str(cache), "--summary-out", str(resume_dir), cwd=tmp_path
    )
    assert clean.returncode == first.returncode == resumed.returncode == 0, resumed.stderr
    assert "2 tasks (2 from cache, 0 ran)" in resumed.stderr
    assert (clean_dir / "summary.json").read_text(encoding="utf-8") == (
        resume_dir / "summary.json"
    ).read_text(encoding="utf-8")
    assert (clean_dir / "summary.md").read_text(encoding="utf-8") == (
        resume_dir / "summary.md"
    ).read_text(encoding="utf-8")


def test_fake_runner_summary_validates() -> None:
    def decide(spec: RunSpec, i: int) -> RunResult:
        del spec
        return result(0 if i % 2 == 0 else 1)

    runner = FakeRunner(decide)
    tasks = load_tasks(REPO / "examples")
    report = run_audit(
        tasks,
        [C001GoldSanity(), C004MutationProbes()],
        CheckContext(runner=runner, seed=0, budget=Budget.SMOKE),
    )
    data = json.loads(render_summary_json(build_summary(report)))
    jsonschema.validate(data, SCHEMA)
    assert report.schema == "aethens-report/v2"


@pytest.mark.docker
def test_golden_summary_on_the_bench(tmp_path: Path) -> None:
    out = tmp_path / "bench-summary"
    r = _aethens(
        "audit",
        "bench/tasks",
        "--budget",
        "smoke",
        "--seed",
        "0",
        "--jobs",
        "4",
        "--summary-out",
        str(out),
        cwd=REPO,
    )
    assert r.returncode in (0, 1, 3), r.stderr
    got = json.loads((out / "summary.json").read_text(encoding="utf-8"))
    jsonschema.validate(got, SCHEMA)
    expected = json.loads(GOLDEN.read_text(encoding="utf-8"))
    assert got == expected
    md = (out / "summary.md").read_text(encoding="utf-8")
    assert "not a proof that a verifier is sound" in md
