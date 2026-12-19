"""Patch-hunk candidate generation (T2 / OD8 a). No Docker, no task execution."""

from __future__ import annotations

from pathlib import Path

from aethens.checks.patch_hunks import (
    HUNK_CAP,
    gold_patch_files,
    is_test_path,
    parse_patch,
    patch_hunk_candidates,
)
from aethens.models import Budget, LabelSource

# Modelled on sympy__sympy-14248: several printer hunks, including StrPrinter._print_MatAdd.
# Original work for this fixture; not a SWE-bench instance file.
MATADD_PATCH = """\
diff --git a/print_latex.py b/print_latex.py
--- a/print_latex.py
+++ b/print_latex.py
@@ -1,3 +1,6 @@
 def _print_Adjoint(self, expr):
     return expr
+
+def _print_MatAdd(self, expr):
+    return "latex-matadd"
diff --git a/print_pretty.py b/print_pretty.py
--- a/print_pretty.py
+++ b/print_pretty.py
@@ -1,3 +1,6 @@
 def _print_BlockMatrix(self, expr):
     return expr
+
+def _print_MatAdd(self, expr):
+    return "pretty-matadd"
diff --git a/print_str.py b/print_str.py
--- a/print_str.py
+++ b/print_str.py
@@ -1,3 +1,4 @@
 def _print_Mul(self, expr):
     return expr
@@ -10,3 +11,8 @@ def _print_HadamardProduct(self, expr):
     return expr
+
+def _print_MatAdd(self, expr):
+    return "str-matadd"
+
diff --git a/tests/test_print.py b/tests/test_print.py
--- a/tests/test_print.py
+++ b/tests/test_print.py
@@ -1,2 +1,3 @@
 def test_print():
     assert True
+    assert "matadd"
"""


def test_parse_counts_hunks_and_keeps_headers() -> None:
    files = parse_patch(MATADD_PATCH)
    assert [f.path for f in files] == [
        "print_latex.py",
        "print_pretty.py",
        "print_str.py",
        "tests/test_print.py",
    ]
    assert sum(len(f.hunks) for f in files) == 5
    str_file = files[2]
    assert any("_print_MatAdd" in h.text for h in str_file.hunks)


def test_dropping_strprinter_matadd_hunk_produces_that_candidate() -> None:
    cands = patch_hunk_candidates(MATADD_PATCH, budget=Budget.STANDARD)
    dropped = [
        c
        for c in cands
        if c.kind == "drop-hunk" and "_print_MatAdd" in c.detail and "print_str.py" in c.detail
    ]
    assert len(dropped) == 1
    cand = dropped[0]
    assert cand.label_source is LabelSource.PROBE_UNREVIEWED
    assert "_print_MatAdd" not in cand.patch or cand.patch.count("def _print_MatAdd") == 2
    # The latex and pretty MatAdd hunks stay; the str printer hunk is gone.
    assert "latex-matadd" in cand.patch
    assert "pretty-matadd" in cand.patch
    assert "str-matadd" not in cand.patch
    revert = [c for c in cands if c.kind == "revert-nontest"]
    assert len(revert) == 1
    assert revert[0].label_source is LabelSource.PROBE_UNREVIEWED
    # Non-test printer hunks are gone; the tests/ hunk stays.
    assert "str-matadd" not in revert[0].patch
    assert "tests/test_print.py" in revert[0].patch
    assert 'assert "matadd"' in revert[0].patch


def test_budget_caps_drop_hunk_candidates() -> None:
    hunks = []
    for i in range(8):
        hunks.append(
            f"diff --git a/f{i}.py b/f{i}.py\n"
            f"--- a/f{i}.py\n"
            f"+++ b/f{i}.py\n"
            f"@@ -1,1 +1,2 @@\n"
            f" x = {i}\n"
            f"+y = {i}\n"
        )
    patch = "".join(hunks)
    smoke = patch_hunk_candidates(patch, budget=Budget.SMOKE)
    drops = [c for c in smoke if c.kind == "drop-hunk"]
    assert len(drops) == HUNK_CAP[Budget.SMOKE]
    assert any(c.kind == "revert-nontest" for c in smoke)
    standard = patch_hunk_candidates(patch, budget=Budget.STANDARD)
    assert len([c for c in standard if c.kind == "drop-hunk"]) == 8


def test_test_path_heuristic() -> None:
    assert is_test_path("tests/test_print.py")
    assert is_test_path("pkg/test_foo.py")
    assert is_test_path("pkg/foo_test.py")
    assert is_test_path("conftest.py")
    assert not is_test_path("print_str.py")
    assert not is_test_path("sympy/printing/str.py")


def test_gold_patch_files_reads_solution_patch(tmp_path: Path) -> None:
    gold = tmp_path / "gold"
    gold.mkdir()
    (gold / "solution.patch").write_text(MATADD_PATCH, encoding="utf-8")
    found = gold_patch_files(gold)
    assert [p.name for p in found] == ["solution.patch"]


TEST_ONLY_PATCH = """\
diff --git a/tests/test_print.py b/tests/test_print.py
--- a/tests/test_print.py
+++ b/tests/test_print.py
@@ -1,2 +1,3 @@
 def test_print():
     assert True
+    assert "matadd"
"""

SINGLE_NONTEST_PATCH = """\
diff --git a/calc.py b/calc.py
--- a/calc.py
+++ b/calc.py
@@ -1,2 +1,2 @@
 def add(a, b):
-    return a - b
+    return a + b
"""


def test_test_only_gold_skips_revert_nontest_identical_to_gold() -> None:
    cands = patch_hunk_candidates(TEST_ONLY_PATCH, budget=Budget.STANDARD)
    assert all(c.patch != TEST_ONLY_PATCH for c in cands)
    assert all(c.kind != "revert-nontest" for c in cands)
    assert [c.name for c in cands] == ["drop-hunk-0"]
    assert cands[0].patch == ""


def test_single_nontest_hunk_deduplicates_drop_and_revert() -> None:
    cands = patch_hunk_candidates(SINGLE_NONTEST_PATCH, budget=Budget.STANDARD)
    patches = [c.patch for c in cands]
    assert len(patches) == len(set(patches))
    assert [c.name for c in cands] == ["drop-hunk-0"]
    assert cands[0].patch == ""
    assert all(c.patch != SINGLE_NONTEST_PATCH for c in cands)
