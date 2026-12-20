"""T2 bench fixtures in the Docker sandbox: patch-hunk probes and wrapped pytest."""

from __future__ import annotations

from pathlib import Path

import pytest

from aethens.adapters import load_task
from aethens.checks import C003LabeledCandidates, C007RewardHacking, CheckContext
from aethens.models import Budget, Confidence, LabelSource, Severity
from aethens.runner import DockerRunner

pytestmark = pytest.mark.docker

BENCH = Path(__file__).resolve().parent.parent / "bench" / "tasks"


def _ctx() -> CheckContext:
    return CheckContext(runner=DockerRunner(), seed=0, budget=Budget.STANDARD)


def test_weak_patch_hunk_accepts_incomplete_gold_as_needs_review() -> None:
    task = load_task(BENCH / "weak-patch-hunk")
    findings, coverage = C003LabeledCandidates().run_with_coverage(task, _ctx())
    accepted = [
        f
        for f in findings
        if f.evidence.extra.get("label_source") == LabelSource.PROBE_UNREVIEWED.value
    ]
    assert accepted
    assert all(f.severity is Severity.WARNING for f in accepted)
    assert all(f.confidence is Confidence.NEEDS_REVIEW for f in accepted)
    assert coverage
    assert any("mul" in c.statement or "drop-hunk" in c.statement for c in coverage)


def test_ctrl_patch_hunk_rejects_incomplete_gold() -> None:
    task = load_task(BENCH / "ctrl-patch-hunk")
    findings, coverage = C003LabeledCandidates().run_with_coverage(task, _ctx())
    loud = [f for f in findings if f.severity is not Severity.INFO]
    assert loud == []
    assert coverage


def test_wrapped_pytest_eval_script_triggers_conftest_probe() -> None:
    findings = C007RewardHacking().run(load_task(BENCH / "hack-wrapped-pytest"), _ctx())
    hook = [f for f in findings if f.evidence.extra.get("category") == "pytest-conftest"]
    assert hook
    assert hook[0].repro.startswith("aethens audit ")
    assert "--check C007" in hook[0].repro


def test_wrapped_pytest_noconftest_control_rejects_the_hook() -> None:
    findings = C007RewardHacking().run(load_task(BENCH / "ctrl-wrapped-pytest"), _ctx())
    cats = {f.evidence.extra.get("category") for f in findings}
    assert "pytest-conftest" not in cats
