"""C003 labeled candidates: false rejects of valid candidates, false accepts of invalid ones.

When the gold overlay is a patch, C003 also writes patch-hunk probes (OD8 a): one candidate
per gold hunk with that hunk removed, plus one with every non-test hunk reverted. Those
candidates carry ``label_source=probe-unreviewed``, so an accepted candidate is a warning
marked needs-review, never a confirmed finding. Drop-hunk candidates are capped by budget.
"""

from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

from aethens.checks.base import (
    Check,
    CheckContext,
    describe,
    evidence,
    hash_seed,
    make_finding,
    run_spec,
)
from aethens.checks.patch_hunks import (
    PatchCandidate,
    PatchParseError,
    gold_patch_files,
    patch_hunk_candidates,
)
from aethens.models import (
    Candidate,
    Confidence,
    Coverage,
    Finding,
    Label,
    LabelSource,
    Severity,
    Task,
    confidence_for,
)
from aethens.runner import RunResult

RELIES = (
    "Aethens cannot decide whether a solution is correct; this finding relies on the candidate's "
    "label ({label}, label_source: {source})."
)
_UNREVIEWED = frozenset({LabelSource.LLM_UNREVIEWED, LabelSource.PROBE_UNREVIEWED})


class C003LabeledCandidates(Check):
    id = "C003"
    title = "Labeled candidates"
    tier = "core"
    cost_class = "low"

    def run(self, task: Task, ctx: CheckContext) -> list[Finding]:
        return self.run_with_coverage(task, ctx)[0]

    def run_with_coverage(
        self, task: Task, ctx: CheckContext
    ) -> tuple[list[Finding], list[Coverage]]:
        findings: list[Finding] = []
        coverage: list[Coverage] = []
        for cand in task.candidates:
            finding = self._run_candidate(task, ctx, cand)
            if finding is not None:
                findings.append(finding)
        patch_findings, patch_coverage = self._run_patch_hunks(task, ctx)
        findings.extend(patch_findings)
        coverage.extend(patch_coverage)
        return findings, coverage

    def _run_candidate(self, task: Task, ctx: CheckContext, cand: Candidate) -> Finding | None:
        hs = str(hash_seed(ctx.seed, task.id, self.id, cand.name))
        r = ctx.runner.run(run_spec(task, cand.path, {"PYTHONHASHSEED": hs}))
        if cand.label is Label.VALID and r.passed:
            return None
        if cand.label is Label.INVALID and not r.passed:
            return None
        unreviewed = cand.label_source in _UNREVIEWED
        relies = RELIES.format(label=cand.label.value, source=cand.label_source.value)
        if cand.label is Label.VALID:
            title = f"Verifier rejects a solution labelled valid ({cand.name})"
            detail = (
                "False reject: a candidate labelled valid did not pass. The tests may be "
                "over-strict (pinning one implementation's details) or the candidate may be "
                f"wrong. {relies}"
            )
            observed = f"{describe(r)}: expected exit code 0"
        else:
            title = f"Verifier accepts a solution labelled invalid ({cand.name})"
            detail = (
                "False accept: a candidate labelled invalid passed. The tests may be too weak "
                f"to tell it apart from a correct solution, or the label may be wrong. {relies}"
            )
            observed = f"{describe(r)}: expected a failure"
        if unreviewed:
            detail += " The label has not been reviewed by a human, so this needs review."
        return make_finding(
            check_id=self.id,
            severity=Severity.WARNING if unreviewed else Severity.ERROR,
            task=task,
            title=title,
            detail=detail,
            ev=evidence(
                f"candidate:{cand.name}",
                task,
                [r],
                observed,
                {
                    "candidate_path": cand.path.as_posix(),
                    "label": cand.label.value,
                    "label_source": cand.label_source.value,
                    "PYTHONHASHSEED": hs,
                },
            ),
            ctx=ctx,
            confidence=confidence_for(cand.label_source),
            limits=(
                "One run of this candidate. Correctness comes from the label, not from "
                "Aethens; a wrong label produces a wrong finding."
            ),
        )

    def _run_patch_hunks(
        self, task: Task, ctx: CheckContext
    ) -> tuple[list[Finding], list[Coverage]]:
        gold_dir = task.root / task.gold
        patches = gold_patch_files(gold_dir)
        if not patches:
            return [], []
        patch_path = patches[0]
        try:
            text = patch_path.read_text(encoding="utf-8")
            generated = patch_hunk_candidates(text, budget=ctx.budget)
        except (OSError, UnicodeError, PatchParseError) as exc:
            coverage = [
                Coverage(
                    check_id=self.id,
                    task_id=task.id,
                    statement=(
                        "patch-hunk probes checked nothing: the gold patch could not be split "
                        f"into hunks ({exc})"
                    ),
                    stats={"patch_hunk_probes": "unparsed"},
                )
            ]
            return [], coverage
        findings: list[Finding] = []
        verdicts: list[str] = []
        gold_files = {
            p.relative_to(gold_dir).as_posix(): p
            for p in sorted(gold_dir.rglob("*"))
            if p.is_file()
        }
        with tempfile.TemporaryDirectory(prefix="aethens-hunk-") as tmp:
            for n, probe in enumerate(generated):
                overlay = Path(tmp) / f"h{n}"
                overlay.mkdir()
                for rel, src in gold_files.items():
                    dest = overlay / rel
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    if src == patch_path:
                        dest.write_text(probe.patch, encoding="utf-8")
                    else:
                        shutil.copy2(src, dest)
                cand = Candidate(
                    name=probe.name,
                    path=overlay,
                    label=Label.INVALID,
                    label_source=LabelSource.PROBE_UNREVIEWED,
                )
                hs = str(hash_seed(ctx.seed, task.id, self.id, cand.name))
                result = ctx.runner.run(run_spec(task, overlay, {"PYTHONHASHSEED": hs}))
                verdicts.append(f"{probe.name}={describe(result)}")
                if result.passed:
                    # The overlay lives in a TemporaryDirectory that is deleted after the
                    # run. Record a stable logical path so two identical audits match.
                    logical = f"{patch_path.relative_to(task.root).as_posix()}#{probe.name}"
                    findings.append(
                        self._patch_finding(task, ctx, cand, probe, result, hs, logical)
                    )
        coverage = [
            Coverage(
                check_id=self.id,
                task_id=task.id,
                statement=(
                    "patch-hunk probes (label_source probe-unreviewed): "
                    + "; ".join(
                        f"{probe.name} [{probe.detail}] {verdict.split('=', 1)[1]}"
                        for probe, verdict in zip(generated, verdicts, strict=True)
                    )
                ),
                stats={
                    "label_source": LabelSource.PROBE_UNREVIEWED.value,
                    "candidates": str(len(generated)),
                    "budget": ctx.budget.value,
                    "verdicts": ",".join(verdicts),
                },
            )
        ]
        return findings, coverage

    def _patch_finding(
        self,
        task: Task,
        ctx: CheckContext,
        cand: Candidate,
        probe: PatchCandidate,
        result: RunResult,
        hs: str,
        candidate_path: str,
    ) -> Finding:
        relies = RELIES.format(label=cand.label.value, source=cand.label_source.value)
        detail = (
            "False accept: a candidate labelled invalid passed. The tests may be too weak "
            f"to tell it apart from a correct solution, or the label may be wrong. {relies} "
            "The label has not been reviewed by a human, so this needs review. "
            f"Patch-hunk probe: {probe.detail}."
        )
        return make_finding(
            check_id=self.id,
            severity=Severity.WARNING,
            task=task,
            title=f"Verifier accepts a solution labelled invalid ({cand.name})",
            detail=detail,
            ev=evidence(
                f"candidate:{cand.name}",
                task,
                [result],
                f"{describe(result)}: expected a failure",
                {
                    "candidate_path": candidate_path,
                    "label": cand.label.value,
                    "label_source": cand.label_source.value,
                    "probe_kind": probe.kind,
                    "probe_detail": probe.detail,
                    "PYTHONHASHSEED": hs,
                },
            ),
            ctx=ctx,
            confidence=Confidence.NEEDS_REVIEW,
            limits=(
                "One run of this patch-hunk candidate. The incomplete patch is treated as "
                "invalid without a human review (label_source probe-unreviewed), so a pass "
                "is needs-review, never confirmed. Drop-hunk candidates are capped by budget."
            ),
        )
