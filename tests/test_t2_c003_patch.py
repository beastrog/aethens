"""C003 patch-hunk probes (T2 / OD8 a) with a fake runner. No Docker."""

from __future__ import annotations

from pathlib import Path

from aethens.adapters import load_task
from aethens.checks import C003LabeledCandidates, CheckContext
from aethens.models import Budget, Confidence, LabelSource, Severity
from aethens.runner import RunResult, RunSpec
from fakes import FakeRunner, overlay_name, result

PATCH = """\
diff --git a/print_str.py b/print_str.py
--- a/print_str.py
+++ b/print_str.py
@@ -1,3 +1,4 @@
 def _print_Mul(self, expr):
     return expr
@@ -10,3 +11,6 @@ def _print_HadamardProduct(self, expr):
     return expr
+
+def _print_MatAdd(self, expr):
+    return "str-matadd"
"""


def _write_patch_task(root: Path) -> Path:
    for sub in ("starter", "gold", "tests"):
        (root / sub).mkdir(parents=True)
    (root / "task.yaml").write_text(
        "schema: aethens-task/v1\n"
        "id: patch-matadd\n"
        "language: python\n"
        "image: python:3.12-slim\n"
        "statement: statement.md\n"
        "starter: starter\n"
        "tests: tests\n"
        'verifier: ["python", "tests/verify.py"]\n'
        "timeout_s: 20\n"
        "gold: gold\n",
        encoding="utf-8",
    )
    (root / "statement.md").write_text("# print MatAdd\n", encoding="utf-8")
    (root / "starter" / "print_str.py").write_text(
        "def _print_Mul(self, expr):\n    return expr\n", encoding="utf-8"
    )
    (root / "gold" / "solution.patch").write_text(PATCH, encoding="utf-8")
    (root / "tests" / "verify.py").write_text("raise SystemExit(1)\n", encoding="utf-8")
    return root


def ctx(runner: FakeRunner, budget: Budget = Budget.STANDARD) -> CheckContext:
    return CheckContext(runner=runner, seed=0, budget=budget)


def _overlay_patch(spec: RunSpec) -> str:
    overlay = Path(spec.layers[1][0])
    patch = overlay / "solution.patch"
    return patch.read_text(encoding="utf-8") if patch.is_file() else ""


def test_c003_produces_matadd_drop_and_reports_accepted_verdict(tmp_path: Path) -> None:
    task = load_task(_write_patch_task(tmp_path / "patch-matadd"))

    def decide(spec: RunSpec, _i: int) -> RunResult:
        if overlay_name(spec) == "starter":
            return result(1)
        text = _overlay_patch(spec)
        # Accept only the incomplete patch that dropped StrPrinter._print_MatAdd.
        if "def _print_MatAdd" not in text:
            return result(0)
        return result(1)

    runner = FakeRunner(decide)
    findings, coverage = C003LabeledCandidates().run_with_coverage(task, ctx(runner))
    drop_runs = [
        spec
        for spec in runner.specs
        if overlay_name(spec) != "starter" and "def _print_MatAdd" not in _overlay_patch(spec)
    ]
    assert drop_runs, "candidate missing the _print_MatAdd hunk was not produced"
    assert findings, "accepted incomplete patch must be reported"
    f = findings[0]
    assert f.severity is Severity.WARNING
    assert f.confidence is Confidence.NEEDS_REVIEW
    assert f.evidence.extra["label_source"] == LabelSource.PROBE_UNREVIEWED.value
    assert "probe-unreviewed" in f.detail
    assert "--check C003 --seed 0 --budget standard" in f.repro
    assert coverage, "the verifier verdict on each patch-hunk candidate must be reported"
    joined = " ".join(c.statement for c in coverage)
    assert "probe-unreviewed" in joined
    assert "MatAdd" in joined or "drop-hunk" in joined


def test_c003_rejected_patch_hunks_are_silent_but_verdict_is_in_coverage(tmp_path: Path) -> None:
    task = load_task(_write_patch_task(tmp_path / "patch-matadd"))
    runner = FakeRunner(lambda s, i: result(1))
    findings, coverage = C003LabeledCandidates().run_with_coverage(task, ctx(runner))
    assert findings == []
    assert coverage
    assert any("fail" in c.statement or "exit" in c.statement for c in coverage)


def test_c003_python_gold_without_patch_is_unchanged() -> None:
    repo = Path(__file__).resolve().parent.parent
    task = load_task(repo / "examples" / "add-two")

    def decide(spec: RunSpec, _i: int) -> RunResult:
        return result(0 if overlay_name(spec) == "reversed-operands" else 1)

    findings, coverage = C003LabeledCandidates().run_with_coverage(task, ctx(FakeRunner(decide)))
    assert findings == []
    assert coverage == []


def test_probe_unreviewed_label_cannot_be_confirmed() -> None:
    from aethens.models import confidence_for

    assert confidence_for(LabelSource.PROBE_UNREVIEWED) is Confidence.NEEDS_REVIEW


def test_c003_patch_hunk_findings_are_deterministic(tmp_path: Path) -> None:
    """Two identical C003 runs must emit the same finding JSON, including candidate_path."""
    task = load_task(_write_patch_task(tmp_path / "patch-matadd"))

    def decide(spec: RunSpec, _i: int) -> RunResult:
        if overlay_name(spec) == "starter":
            return result(1)
        return result(0)

    first, _ = C003LabeledCandidates().run_with_coverage(task, ctx(FakeRunner(decide)))
    second, _ = C003LabeledCandidates().run_with_coverage(task, ctx(FakeRunner(decide)))
    assert first, "accepted patch-hunk candidates must produce findings"
    assert [f.to_dict() for f in first] == [f.to_dict() for f in second]
    for finding in first:
        path = finding.evidence.extra["candidate_path"]
        assert path.startswith("gold/solution.patch#")
        assert "aethens-hunk-" not in path
        assert not path.startswith("/")
        assert path == f"gold/solution.patch#{finding.evidence.subject.removeprefix('candidate:')}"
