"""C008 static Harbor verifier scan: vacuous tests, skips, swallowed failures.

The check reads verifier files only. It does not run task or candidate code.
``run_audit`` refuses it for a directory without Harbor files, where it reads
nothing. A clean C008 result is not a proof that a verifier is sound.
"""

from __future__ import annotations

from aethens.checks.base import Check, CheckContext, make_finding
from aethens.harbor.loader import is_harbor_task, load_harbor_task
from aethens.harbor.scan import scan_harbor
from aethens.models import Confidence, Coverage, Evidence, Finding, Severity, Task

LIMITS = (
    "Static read of Harbor tests/test.sh, test sources and added lines in test patches. "
    "No test or candidate code is executed. Language coverage is Python, Go, TypeScript, "
    "JavaScript and Rust. A clean result is not a proof that the verifier is sound."
)


class C008HarborVerifier(Check):
    id = "C008"
    title = "Harbor static verifier scan"
    tier = "core"
    cost_class = "low"

    def unsupported(self, task: Task) -> str | None:
        if is_harbor_task(task.root):
            return None
        return "it reads Harbor directories (task.toml and tests/test.sh), and this is not one"

    def run(self, task: Task, ctx: CheckContext) -> list[Finding]:
        return self.run_with_coverage(task, ctx)[0]

    def run_with_coverage(
        self, task: Task, ctx: CheckContext
    ) -> tuple[list[Finding], list[Coverage]]:
        if not is_harbor_task(task.root):
            return [], []
        loaded = load_harbor_task(task.root, max_file_bytes=ctx.max_file_bytes)
        scan = scan_harbor(loaded)
        hits = scan.hits
        findings: list[Finding] = []
        for hit in hits:
            findings.append(
                make_finding(
                    check_id=self.id,
                    severity=Severity(hit.severity),
                    task=task,
                    title=f"Harbor verifier: {hit.kind} in {hit.path}",
                    detail=hit.detail,
                    ev=Evidence(
                        subject=f"static:{hit.kind}:{hit.path}",
                        command=task.verifier,
                        observed=hit.detail,
                        exit_codes=(),
                        timed_out=False,
                        stdout_tail="",
                        stderr_tail="",
                        extra={
                            "kind": hit.kind,
                            "path": hit.path,
                            "language": loaded.language,
                            "skipped_files": str(len(loaded.skipped_files)),
                        },
                    ),
                    ctx=ctx,
                    confidence=Confidence.NEEDS_REVIEW,
                    limits=LIMITS,
                )
            )
        coverage = [
            Coverage(
                check_id=self.id,
                task_id=task.id,
                statement=(
                    f"C008 scanned Harbor language {loaded.language}; "
                    f"{len(loaded.verifier_files)} verifier file(s) read; "
                    f"{scan.tests} test(s) read; "
                    f"{len(loaded.skipped_files)} file(s) skipped; "
                    f"{len(hits)} structural hit(s). "
                    "A clean static scan is not a proof that the verifier is sound."
                ),
                stats={
                    "language": loaded.language,
                    "verifier_files": str(len(loaded.verifier_files)),
                    "tests": str(scan.tests),
                    "skipped_files": str(len(loaded.skipped_files)),
                    "hits": str(len(hits)),
                },
            )
        ]
        if loaded.skipped_files:
            skipped = ", ".join(f"{item.path} ({item.reason})" for item in loaded.skipped_files[:8])
            coverage[0].stats["skipped"] = skipped
        return findings, coverage
