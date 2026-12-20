"""The v0.2 docs match what shipped, and launch drafts are not in this tree."""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parent.parent

_PRIVATE = ("39/40", "73%", "F01", "F10", "Folric")


def test_readme_does_not_call_the_old_run_the_current_bench() -> None:
    text = (REPO / "README.md").read_text(encoding="utf-8")
    assert "39 tasks, C007 130/130" in text
    assert "They are not the `bench-results` artifact" in text
    assert "C007 (seven families)" in text


def test_site_known_gaps_match_the_shipped_probes() -> None:
    faq = (REPO / "website" / "src" / "pages" / "docs" / "faq.astro").read_text(encoding="utf-8")
    checks = (REPO / "website" / "src" / "pages" / "docs" / "checks.astro").read_text(
        encoding="utf-8"
    )
    card = (REPO / "website" / "src" / "components" / "Checks.astro").read_text(encoding="utf-8")
    assert "does not probe pytest" not in faq
    assert "does not probe pytest" not in checks
    assert "seven" in faq and ".pth" in faq
    assert "timed-out starter is not given a score" in card


def test_launch_drafts_left_the_tree_and_public_files_stay_published() -> None:
    assert not (REPO / "business").exists()
    assert not (REPO / "docs" / "AETHENS_PLAN.md").exists()
    assert not (REPO / "docs" / "BUILD_PROMPTS.md").exists()
    assert not (REPO / "docs" / "sessions").exists()
    assert (REPO / "docs" / "PRODUCT.md").is_file()
    roots = [REPO / "README.md", REPO / "CHANGELOG.md", REPO / "docs", REPO / "website" / "src"]
    for root in roots:
        paths = [root] if root.is_file() else [p for p in root.rglob("*") if p.is_file()]
        for path in paths:
            if path.suffix.lower() not in {".md", ".astro", ".py", ".yml", ".yaml", ".json"}:
                continue
            text = path.read_text(encoding="utf-8")
            for private in _PRIVATE:
                assert private not in text, f"{private} in {path.relative_to(REPO)}"
