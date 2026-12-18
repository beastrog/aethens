"""The v0.2 docs match what shipped, and the launch posts stay drafts."""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
POST = REPO / "business" / "launch" / "v0.2" / "POST.md"


def test_readme_does_not_call_the_old_run_the_current_bench() -> None:
    text = (REPO / "README.md").read_text(encoding="utf-8")
    assert "35 tasks, C007 121/121" in text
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


def test_launch_posts_are_drafts_and_stay_inside_public_numbers() -> None:
    text = POST.read_text(encoding="utf-8")
    assert "Drafts only" in text
    assert "Hacker News" in text and "LinkedIn" in text and "Reddit" in text
    assert "## X" in text
    assert "do-nothing baseline" in text
    assert "121/121" in text
    for private in ("39/40", "73%", "F01", "F10", "Folric"):
        assert private not in text
