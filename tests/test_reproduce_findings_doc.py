"""The public reproduction page stays inside the two filed issues."""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PAGE = REPO / "docs" / "reproduce-findings.md"


def test_page_names_the_harness_and_the_limit() -> None:
    text = PAGE.read_text(encoding="utf-8")
    assert "https://github.com/harbor-framework/terminal-bench-2/issues/107" in text
    assert "https://github.com/SWE-bench/SWE-bench/issues/733" in text
    assert "tests/test.sh" in text
    assert "reward.txt" in text
    assert "swebench.harness.run_evaluation" in text
    assert "not part of `make check`" in text
    assert "0.1.0 did not contain these commands" in text
    assert "aethens probes" in text
    assert "aethens convert-tb2" in text
    assert "do not grade Terminal-Bench 2 or SWE-bench" in text
    assert "https://beastrog.github.io/aethens/findings/" in text
    assert "README.md#findings" in text
    assert "bench/tbench/" in text
    assert "LW-01" in text and "LW-02" in text
    # The private audit tallies are not part of either public issue.
    for private in ("39/40", "73%", "F01", "F10"):
        assert private not in text


def test_readme_and_docs_index_link_the_page() -> None:
    readme = (REPO / "README.md").read_text(encoding="utf-8")
    index = (REPO / "docs" / "README.md").read_text(encoding="utf-8")
    disclosure = (REPO / "docs" / "DISCLOSURE.md").read_text(encoding="utf-8")
    assert "docs/reproduce-findings.md" in readme
    assert "reproduce-findings.md" in index
    assert "reproduce-findings.md" in disclosure


def test_roadmap_keeps_layouts_and_adapters_unimplemented() -> None:
    text = (REPO / "ROADMAP.yaml").read_text(encoding="utf-8")
    section = text.split("launch_week:", 1)[1]
    assert "LW-01" in section and "LW-02" in section and "LW-03" in section
    assert "docs/design-layouts-and-adapters.md" in section
    assert section.count("not implemented") >= 2


def test_layout_design_refuses_implementation_and_isolation_changes() -> None:
    text = (REPO / "docs" / "design-layouts-and-adapters.md").read_text(encoding="utf-8")
    assert "design only" in text
    assert "not implemented" in text.lower() or "Not built" in text
    assert "isolation is unchanged" in text
    assert "does not merge it" in text
    assert "does not waive" in text
    for private in ("39/40", "73%", "F01", "F10"):
        assert private not in text
