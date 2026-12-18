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
    """v5 kept LW-01 and LW-02 in a ``launch_week:`` section marked "not implemented".

    Roadmap v6 replaced that section: its ``completed`` list says the LW-02 layouts design
    is superseded by Q4, T1, T4 and T5 and LW-01 RL adapters moved to trigger D, and its
    ``deferred_until_evidence`` list keeps the RL adapters deferred until trigger D. Check
    those equivalent statements, and that no deferred RL adapter is implemented.
    """
    text = (REPO / "ROADMAP.yaml").read_text(encoding="utf-8")
    completed = text.split("\ncompleted:\n", 1)[1].split("\ndeferred_until_evidence:\n", 1)[0]
    deferred = text.split("\ndeferred_until_evidence:\n", 1)[1].split("\nrisks:\n", 1)[0]
    assert "LW-01" in completed and "LW-02" in completed and "LW-03" in completed
    assert "docs/design-layouts-and-adapters.md" in completed
    layouts = [line for line in completed.splitlines() if "LW-02 layouts design" in line]
    assert len(layouts) == 1 and "superseded by Q4, T1, T4 and T5" in layouts[0]
    adapters = [line for line in completed.splitlines() if "LW-01 RL adapters" in line]
    assert len(adapters) == 1 and "moved to trigger D" in adapters[0]
    deferred_adapters = [line for line in deferred.splitlines() if "adapters for" in line]
    assert len(deferred_adapters) == 1
    for name in ("verifiers", "inspect_evals", "OpenEnv", "Gymnasium"):
        assert name in deferred_adapters[0]
    assert "(trigger D)" in deferred_adapters[0]
    # Deferred RL adapters stay unimplemented: AGENTS.md rule 14 keeps them out of scope.
    rules = (REPO / "AGENTS.md").read_text(encoding="utf-8")
    rule14 = [line for line in rules.splitlines() if line.startswith("14. ")]
    assert len(rule14) == 1
    assert "Out of scope until a " in rule14[0] and "trigger unlocks it" in rule14[0]
    for name in ("verifiers", "inspect_evals", "OpenEnv", "Gymnasium"):
        assert name in rule14[0]
    adapters_dir = REPO / "src" / "aethens" / "adapters"
    implemented = {path.name for path in adapters_dir.glob("*.py")}
    assert implemented <= {"__init__.py", "task_loader.py"}, implemented
    # The opt-in red-team direction stays out of the current phases.
    assert "future plan F6 and F7" in rule14[0]
    assert "OD13" in rule14[0]
    assert "uses no AI models" in rule14[0]


def test_future_plan_is_recorded_and_not_current_work() -> None:
    """Tokenless lessons that belong in this repo are future_plan milestones, not phase Q or R."""
    text = (REPO / "ROADMAP.yaml").read_text(encoding="utf-8")
    assert "current_phase: Q\n" in text
    assert "parallel_phases: [Q, R]\n" in text
    assert "\nfuture_plan:\n" in text
    future = text.split("\nfuture_plan:\n", 1)[1].split("\ngates:\n", 1)[0]
    assert "status: PLANNED" in future
    for milestone_id in ("F1", "F2", "F3", "F4", "F5", "F6", "F7"):
        assert f"\n    - id: {milestone_id}\n" in future
    assert "KEEP, FIX or DROP" in future
    assert "docs/DISCLOSURE.md" in future
    assert "2 to 4 weeks" in future
    sentence = (
        "Aethens checks the tests and graders of code tasks by running them, "
        "for people who build evals and RL environments."
    )
    assert sentence in future
    assert "agrees in writing" in future
    assert "opt-in" in future
    assert "off by default" in future
    assert "uses no AI models" in future
    assert "OD13" in future
    assert "trigger D" in future
    for name in ("verifiers", "inspect_evals", "OpenEnv", "Gymnasium"):
        assert name in future
    assert "$" not in future
    assert "Folric" not in text
    assert "Scale AI" not in text
    # The wording commit on docs/roadmap-v6 stays. This branch does not put it back.
    for phrase in (
        "the only way a user can audit real tasks",
        "ops-repo threshold A is met (tracked in the ops repo)",
        "ops-repo threshold B is met (tracked in the ops repo)",
        "ops-repo threshold E is met (tracked in the ops repo)",
    ):
        assert phrase in text
    for retired in (
        "paid pilot",
        "three paying customers",
        "repeatable sales",
        "buyer-ready",
    ):
        assert retired not in text


def test_competitive_note_names_tokenless_without_prices() -> None:
    text = (REPO / "docs" / "COMPETITIVE.md").read_text(encoding="utf-8")
    assert "https://usetokenless.com" in text
    assert "tokenless-ai/envcheck-findings" in text
    assert "Eval" in text
    assert "not been reproduced" in text
    assert "$" not in text
    assert "Folric" not in text


def test_layout_design_refuses_implementation_and_isolation_changes() -> None:
    text = (REPO / "docs" / "design-layouts-and-adapters.md").read_text(encoding="utf-8")
    assert "design only" in text
    assert "not implemented" in text.lower() or "Not built" in text
    assert "isolation is unchanged" in text
    assert "does not merge it" in text
    assert "does not waive" in text
    for private in ("39/40", "73%", "F01", "F10"):
        assert private not in text
