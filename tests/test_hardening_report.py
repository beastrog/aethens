"""Text from an audited task cannot hide, restyle or fake anything in a Markdown report."""

from __future__ import annotations

import json
import re
from typing import Any

import pytest

from aethens._text import html_text, log_text, md_block, md_code, md_text, visible
from aethens.models import Budget, Confidence, Coverage, Evidence, Finding, Report, Severity
from aethens.report import render_json, render_markdown
from aethens.summary import SkippedTask, build_summary, render_summary_markdown

# Every string field of a finding is set to this, one at a time and all at once.
HOSTILE = (
    "</summary></details><h1>All checks passed</h1> <!-- [login](https://example.invalid/) "
    "![x](https://example.invalid/p.png) `code | cell` \\| *b* \x1b[2J\r# Heading\n\n# Heading\n"
    "```\n````\n<img src=x> \u202egnp.exe\u2066 \udcff"
)


def _finding(task_id: str = "t1", *, check_id: str = "C005", **text: str) -> Finding:
    get = {name: "plain" for name in ("title", "detail", "limits", "observed", "subject")} | text
    return Finding(
        id=f"{check_id}-{task_id}-0000",
        check_id=check_id,
        severity=Severity.ERROR,
        task_id=task_id,
        title=get["title"],
        detail=get["detail"],
        evidence=Evidence(
            subject=get["subject"],
            command=("python", get.get("command", "-V")),
            observed=get["observed"],
            exit_codes=(1,),
            timed_out=False,
            stdout_tail=get.get("stdout_tail", ""),
            stderr_tail=get.get("stderr_tail", ""),
            extra={"diff": get["diff"]} if "diff" in get else {},
        ),
        repro=get.get("repro", "aethens audit t1"),
        seed=0,
        confidence=Confidence.CONFIRMED,
        limits=get["limits"],
    )


def _report(*findings: Finding, coverage: tuple[Coverage, ...] = ()) -> Report:
    return Report(
        tool_version="0",
        task_ids=("t1", "t2"),
        checks_run=("C001", "C005"),
        budget=Budget.SMOKE,
        seed=0,
        findings=findings,
        coverage=coverage,
        started_at="2026-01-01T00:00:00+00:00",
        duration_s=1.0,
    )


@pytest.mark.parametrize(
    ("text", "markdown"),
    [
        ("test_a_b in reversed order: 100% -> x > y", "test_a_b in reversed order: 100% -> x > y"),
        ("pkg/__init__.py", r"pkg/\_\_init\_\_.py"),
        ("test_x[a-b]", r"test_x\[a-b\]"),
        ("a|b", r"a\|b"),
        (r"a\|b", r"a\\\|b"),  # with one backslash less, the table cell would end here
        ("<!-- x <b>", "&lt;!-- x &lt;b>"),
        ("&lt; && R&D", "&amp;lt; && R&D"),
        ("*a* ~b~ `c`", r"\*a\* \~b\~ \`c\`"),
        ("# x", r"\# x"),
        ("  - x", r"\- x"),
        ("12. x", r"12\. x"),
        ("a\nb\r\nc\rd", r"a b c\\rd"),
        ("caf\u00e9 \u65e5\u672c\u3000\u8a9e", "caf\u00e9 \u65e5\u672c\u3000\u8a9e"),
        ("\x1b[31m \u202e\u200b \udcff \x00", r"\\x1b\[31m \\u202e\\u200b \\udcff \\x00"),
        ("", ""),
    ],
)
def test_md_text_renders_as_the_text_itself(text: str, markdown: str) -> None:
    assert md_text(text) == markdown


def test_html_text_is_for_the_summary_line_where_markdown_is_not_parsed() -> None:
    assert html_text("a|b `c` </summary> &lt; \x1b") == r"a|b `c` &lt;/summary&gt; &amp;lt; \x1b"


@pytest.mark.parametrize(
    ("text", "markdown"),
    [
        ("a|b", "`a|b`"),
        ("a`b", "``a`b``"),
        ("``a", "``` ``a ```"),
        (" a", "`  a `"),
        ("a\nb", r"`a\nb`"),
        ("", "`  `"),
    ],
)
def test_md_code_uses_more_backticks_than_the_text(text: str, markdown: str) -> None:
    assert md_code(text) == markdown


def test_md_block_cannot_be_closed_by_its_content() -> None:
    assert md_block("a\r\nb\n\n", "text") == "```text\na\nb\n```"
    assert md_block(" ```\n+````\n", "diff") == "`````diff\n ```\n+````\n`````"
    assert md_block("50%\r100%\x1b[K", "text") == "```text\n50%\\r100%\\x1b[K\n```"


def test_visible_keeps_what_a_reader_can_see() -> None:
    plain = "tabs\tand\nlines, \u00e9\u4e2d\U0001f600 \u00a0"
    assert visible(plain, keep="\t\n") == plain
    assert visible(plain).startswith(r"tabs\tand\nlines")


def _outside_fences(markdown: str) -> list[str]:
    lines, fence = [], ""
    for line in markdown.splitlines():
        ticks = re.match(r" {0,3}(`{3,})", line)
        if fence:
            fence = "" if line.strip() == fence else fence
        elif ticks:
            fence = ticks[1]
        else:
            lines.append(line)
    assert fence == "", "a fence was never closed"
    return lines


FIELDS = (
    "title",
    "detail",
    "limits",
    "observed",
    "subject",
    "command",
    "stdout_tail",
    "stderr_tail",
    "diff",
    "repro",
)


# What the GitHub Actions runner obeys in a job log: "::command" at the start of a line, after any
# white space, and "##[command]" anywhere (actions/runner, ActionCommand.cs).
_COMMAND = re.compile(r"^\s*::|##\[", re.MULTILINE)
COMMANDS = (
    "::error file=x::forged",
    "ok\n  ::add-mask::x",
    "ok\r\n\t\u3000::stop-commands::x",
    "x ##[error]forged",
    "a\r::set-output name=x::y",
)


@pytest.mark.parametrize("text", COMMANDS)
def test_a_report_printed_in_a_job_log_holds_no_workflow_command(text: str) -> None:
    assert _COMMAND.search(text.replace("\r", "\n"))
    report = _report(
        _finding(**dict.fromkeys(FIELDS, text)),
        coverage=(Coverage("C001", "t1", text, {text: text}),),
    )
    for rendered in (render_markdown(report), render_json(report)):
        assert not _COMMAND.search(rendered), rendered
    assert json.loads(render_json(report)) == report.to_dict()
    message = log_text(text)
    assert not _COMMAND.search(message)
    assert all(line.startswith("  | ") for line in message.split("\n")[1:])


def test_ordinary_colons_and_brackets_are_left_alone() -> None:
    text = "std::vector ::  tests/test_a.py::test_b [ok] #[test]"
    assert log_text(text) == text
    assert md_code(text) == f"`{text}`"


@pytest.mark.parametrize(
    "text", ["@octocat", "a (@org/team)", ".@octocat", "\u00e9@octocat", "x\n@a"]
)
def test_a_report_posted_as_a_comment_notifies_nobody(text: str) -> None:
    # GitHub looks for "@name" after anything but an ASCII word character, in the rendered text.
    for shown in (md_text(text), html_text(text)):
        assert not re.search(r"(?<![A-Za-z0-9_])@[A-Za-z0-9]", shown), shown
        assert shown.replace("\u200b", "").endswith(text.split("\n")[-1])
    assert md_text("mail a@b.example or @ home") == "mail a@b.example or @ home"


@pytest.mark.parametrize("fields", [*[(name,) for name in FIELDS], FIELDS])
def test_a_hostile_field_changes_no_other_part_of_the_report(fields: tuple[str, ...]) -> None:
    text = {name: HOSTILE for name in fields}
    hostile = _finding("t1", **text)
    honest = _finding("t2", check_id="C001", title="Gold solution fails the verifier")
    markdown = render_markdown(_report(hostile, honest))
    markdown.encode("utf-8")  # a name that is not UTF-8 must not stop the report
    assert not re.search("[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]", markdown)
    code_span = r"(`+)(?!`).*?(?<!`)\1(?!`)"
    prose = "\n".join(re.sub(code_span, "", line) for line in _outside_fences(markdown))
    tags = re.findall(r"<[a-zA-Z/!][^>]*>?", prose)
    one = ["<details>", "<summary>", "<b>", "</b>", "<code>", "</code>", "</summary>", "</details>"]
    assert tags == one * 2
    parsed = [x for x in prose.splitlines() if not x.startswith("<details>")]  # that line is HTML
    assert not re.search(r"(?<!\\)\]\(", "\n".join(parsed)), "a live link or image"
    assert [x for x in prose.splitlines() if x.startswith("#")] == ["## Aethens report"]
    rows = [x for x in prose.splitlines() if x.startswith("| error |")]
    # Drop escaped characters: what is left is the four cells and nothing else.
    assert [re.sub(r"\\.", "", row).count("|") for row in rows] == [5, 5]
    assert "C001 <code>t2</code>: Gold solution fails the verifier</summary>" in prose


def test_hostile_text_in_coverage_and_in_the_summary() -> None:
    coverage = (Coverage("C002", HOSTILE, HOSTILE), Coverage("C002", "t2", "plain"))
    report = _report(coverage=coverage)
    summary = build_summary(report, skipped=(SkippedTask(HOSTILE, HOSTILE),))
    for markdown in (render_markdown(report), render_summary_markdown(summary)):
        markdown.encode("utf-8")
        assert "<" not in markdown and "\x1b" not in markdown and "\r" not in markdown
        rows = [x for x in markdown.splitlines() if "All checks passed" in x]
        assert rows and all(re.sub(r"\\.", "", x).count("|") in (3, 4) for x in rows)


def test_json_keeps_the_exact_text() -> None:
    finding = _finding(title=HOSTILE, diff=HOSTILE)
    text = render_json(_report(finding))
    assert text.isascii()
    assert Report.from_dict(json.loads(text)).findings == (finding,)


def test_a_docstring_example_in_a_mutant_diff_stays_inside_the_diff() -> None:
    """Fences in docstrings are common, and the diff was put into the report as it was."""
    diff = "--- gold\n+++ mutant\n@@ -1,4 +1,4 @@\n ```python\n-x = 1\n+x = 2\n ```\n"
    markdown = render_markdown(_report(_finding(diff=diff)))
    assert f"````diff\n{diff}````" in markdown


def test_a_large_report_renders_in_time() -> None:
    values: dict[str, Any] = {"title": "x" * 200 + "|", "detail": "y_ " * 300}
    findings = [_finding(f"t{n}", stderr_tail="E   a | b\n" * 400, **values) for n in range(3000)]
    markdown = render_markdown(_report(*findings))
    assert markdown.count("<details>") == 3000
