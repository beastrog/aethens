"""Batch summary ``aethens-summary/v1``. Library code: no printing, no exit codes.

The per-task report stays ``aethens-report/v2``. This module only aggregates a finished
report: KEEP/FIX/DROP (OD7), counts, and a Clopper-Pearson interval. Wall-clock fields
are omitted so a cache resume writes the same bytes as a clean run.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass

from aethens.models import Budget, Finding, JSONDict, Report, Severity
from aethens.stats import clopper_pearson

SUMMARY_SCHEMA = "aethens-summary/v1"
LIMITS_NOTE = (
    "A clean result is not a proof that a verifier is sound. "
    "KEEP means these checks found no error or warning at this budget and seed; "
    "it does not mean the tests accept only correct solutions."
)
VERDICTS = ("KEEP", "FIX", "DROP")
_SEVERITIES = ("error", "warning", "info")


@dataclass(frozen=True)
class SkippedTask:
    """A task the audit did not run, with the reason it was left out."""

    task_id: str
    reason: str

    def to_dict(self) -> JSONDict:
        return {"task_id": self.task_id, "reason": self.reason}


@dataclass(frozen=True)
class TaskVerdict:
    task_id: str
    verdict: str
    error: int
    warning: int
    info: int

    def to_dict(self) -> JSONDict:
        return {
            "task_id": self.task_id,
            "verdict": self.verdict,
            "error": self.error,
            "warning": self.warning,
            "info": self.info,
        }


@dataclass(frozen=True)
class ErrorShare:
    count: int
    n: int
    share: float
    confidence: float
    low: float | None
    high: float | None

    def to_dict(self) -> JSONDict:
        interval: JSONDict | None
        if self.low is None or self.high is None:
            interval = None
        else:
            interval = {"low": self.low, "high": self.high, "method": "clopper-pearson"}
        return {
            "count": self.count,
            "n": self.n,
            "share": self.share,
            "confidence": self.confidence,
            "interval": interval,
        }


@dataclass(frozen=True)
class Summary:
    """One batch summary. Serialised as aethens-summary/v1."""

    tool_version: str
    task_ids: tuple[str, ...]
    checks_run: tuple[str, ...]
    budget: Budget
    seed: int
    tasks_audited: tuple[TaskVerdict, ...]
    tasks_skipped: tuple[SkippedTask, ...]
    findings_by_check: dict[str, dict[str, int]]
    findings_by_severity: dict[str, int]
    tasks_with_error: ErrorShare
    verdict_counts: dict[str, int]
    limits: str = LIMITS_NOTE
    schema: str = SUMMARY_SCHEMA

    def to_dict(self) -> JSONDict:
        return {
            "schema": self.schema,
            "tool_version": self.tool_version,
            "budget": self.budget.value,
            "seed": self.seed,
            "checks_run": list(self.checks_run),
            "limits": self.limits,
            "tasks_audited": [row.to_dict() for row in self.tasks_audited],
            "tasks_skipped": [row.to_dict() for row in self.tasks_skipped],
            "findings_by_check": {
                check_id: dict(counts) for check_id, counts in self.findings_by_check.items()
            },
            "findings_by_severity": dict(self.findings_by_severity),
            "tasks_with_error": self.tasks_with_error.to_dict(),
            "verdict_counts": dict(self.verdict_counts),
        }


def verdict_for_task(task_id: str, findings: Sequence[Finding]) -> str:
    """OD7: DROP on a C001 error; FIX on any other error or warning; KEEP otherwise.

    Info findings never change the verdict.
    """
    mine = [finding for finding in findings if finding.task_id == task_id]
    if any(finding.check_id == "C001" and finding.severity is Severity.ERROR for finding in mine):
        return "DROP"
    if any(finding.severity in (Severity.ERROR, Severity.WARNING) for finding in mine):
        return "FIX"
    return "KEEP"


def _severity_counts(findings: Sequence[Finding]) -> dict[str, int]:
    counts = {name: 0 for name in _SEVERITIES}
    for finding in findings:
        counts[finding.severity.value] += 1
    return counts


def build_summary(report: Report, skipped: Sequence[SkippedTask] = ()) -> Summary:
    """Aggregate a finished report. ``skipped`` tasks are listed and are not given a verdict."""
    audited: list[TaskVerdict] = []
    with_error = 0
    by_task: dict[str, list[Finding]] = {}
    for finding in report.findings:
        by_task.setdefault(finding.task_id, []).append(finding)
    for task_id in report.task_ids:
        mine = by_task.get(task_id, [])
        counts = _severity_counts(mine)
        if counts["error"] > 0:
            with_error += 1
        audited.append(
            TaskVerdict(
                task_id=task_id,
                verdict=verdict_for_task(task_id, mine),
                error=counts["error"],
                warning=counts["warning"],
                info=counts["info"],
            )
        )
    by_check: dict[str, dict[str, int]] = {
        check_id: {name: 0 for name in _SEVERITIES} for check_id in report.checks_run
    }
    for finding in report.findings:
        bucket = by_check.setdefault(finding.check_id, {name: 0 for name in _SEVERITIES})
        bucket[finding.severity.value] += 1
    n = len(report.task_ids)
    if n == 0:
        share = ErrorShare(count=0, n=0, share=0.0, confidence=0.95, low=None, high=None)
    else:
        low, high = clopper_pearson(with_error, n)
        share = ErrorShare(
            count=with_error,
            n=n,
            share=with_error / n,
            confidence=0.95,
            low=low,
            high=high,
        )
    verdict_counts = {name: 0 for name in VERDICTS}
    for row in audited:
        verdict_counts[row.verdict] += 1
    return Summary(
        tool_version=report.tool_version,
        task_ids=report.task_ids,
        checks_run=report.checks_run,
        budget=report.budget,
        seed=report.seed,
        tasks_audited=tuple(audited),
        tasks_skipped=tuple(skipped),
        findings_by_check=by_check,
        findings_by_severity=_severity_counts(report.findings),
        tasks_with_error=share,
        verdict_counts=verdict_counts,
    )


def render_summary_json(summary: Summary) -> str:
    return json.dumps(summary.to_dict(), indent=2, sort_keys=False)


def _esc(text: str) -> str:
    return text.replace("|", "\\|").replace("\n", " ")


def render_summary_markdown(summary: Summary) -> str:
    share = summary.tasks_with_error
    if share.low is None or share.high is None:
        interval = "no audited tasks, so no interval"
    else:
        interval = (
            f"{share.count}/{share.n} = {share.share:.4f} "
            f"(95% Clopper-Pearson interval {share.low:.4f}-{share.high:.4f})"
        )
    lines = [
        "## Aethens summary",
        "",
        f"Tool `aethens {summary.tool_version}` · Budget: `{summary.budget.value}` · "
        f"Seed: `{summary.seed}` · Checks run: {', '.join(summary.checks_run)} · "
        f"Schema: `{summary.schema}`",
        "",
        summary.limits,
        "",
        f"**Tasks audited:** {len(summary.tasks_audited)} · "
        f"**Skipped:** {len(summary.tasks_skipped)} · "
        f"**KEEP** {summary.verdict_counts['KEEP']} · "
        f"**FIX** {summary.verdict_counts['FIX']} · "
        f"**DROP** {summary.verdict_counts['DROP']}",
        "",
        f"Tasks with at least one error finding: {interval}.",
        "",
        "### Findings by check and severity",
        "",
        "| check | error | warning | info |",
        "|---|---|---|---|",
    ]
    for check_id in summary.checks_run:
        counts = summary.findings_by_check[check_id]
        lines.append(f"| {check_id} | {counts['error']} | {counts['warning']} | {counts['info']} |")
    sev = summary.findings_by_severity
    lines += [
        "",
        f"Totals: {sev['error']} error, {sev['warning']} warning, {sev['info']} info.",
        "",
        "### Tasks audited",
        "",
        "| task | verdict | error | warning | info |",
        "|---|---|---|---|---|",
    ]
    for row in summary.tasks_audited:
        lines.append(
            f"| {_esc(row.task_id)} | {row.verdict} | {row.error} | {row.warning} | {row.info} |"
        )
    lines += ["", "### Tasks skipped", ""]
    if not summary.tasks_skipped:
        lines += ["None.", ""]
    else:
        lines += ["| task | reason |", "|---|---|"]
        for skipped in summary.tasks_skipped:
            lines.append(f"| {_esc(skipped.task_id)} | {_esc(skipped.reason)} |")
        lines.append("")
    lines += [
        "KEEP / FIX / DROP follow the OD7 rule: DROP when C001 has an error "
        "(the gold fails, or the unsolved starter passes); FIX when any other finding "
        "is error or warning; KEEP otherwise. Info findings never change the verdict.",
        "",
    ]
    return "\n".join(lines)
