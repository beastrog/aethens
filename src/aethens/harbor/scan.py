"""Static structural checks of Harbor verifier files. Does not execute task code."""

from __future__ import annotations

import re
from dataclasses import dataclass

from aethens.harbor.languages import LanguageSpec, spec_for
from aethens.harbor.loader import HarborLoad

_SWALLOW = re.compile(
    r"\|\|\s*true\b|"
    r"\|\|\s*:\s*(?:#|$)|"
    r"\bexit\s+0\b|"
    r"set\s+\+e\b"
)
_REWARD_ALWAYS = re.compile(
    r"echo\s+1\s*>\s*/logs/verifier/reward\.txt|"
    r"echo\s+1\s*>\s*reward\.txt"
)
_TEST_CMD = re.compile(
    r"\b(go\s+test|cargo\s+(?:test|nextest)|pytest|python3?\s+-m\s+(?:pytest|unittest)|"
    r"vitest|jest|mocha|npm\s+test|pnpm\s+test|bun\s+test|node\s+--test)\b"
)
_PATCH_FILE = re.compile(r"^\+\+\+\s+b/(.+)$", re.MULTILINE)


@dataclass(frozen=True)
class StaticHit:
    kind: str
    path: str
    detail: str
    severity: str  # error | warning


def scan_harbor(loaded: HarborLoad) -> tuple[StaticHit, ...]:
    hits: list[StaticHit] = []
    spec = spec_for(loaded.language)
    hits.extend(_scan_test_sh(loaded.test_sh))
    for rel, text in loaded.sources.items():
        file_spec = _spec_for_path(rel, spec)
        if rel.endswith(".patch") or rel.endswith(".diff"):
            hits.extend(_scan_patch(rel, text, spec))
            continue
        if file_spec is None:
            continue
        hits.extend(_scan_source(rel, text, file_spec))
    return tuple(hits)


def _spec_for_path(rel: str, fallback: LanguageSpec | None) -> LanguageSpec | None:
    from aethens.harbor.languages import LANGUAGES

    for spec in LANGUAGES:
        if spec.name == "rust":
            if rel.endswith(".rs"):
                return spec
            continue
        if spec.test_file.search(rel):
            return spec
    if fallback is not None and (
        fallback.test_file.search(rel) or (fallback.name == "rust" and rel.endswith(".rs"))
    ):
        return fallback
    return None


def _scan_test_sh(text: str) -> list[StaticHit]:
    hits: list[StaticHit] = []
    if not text.strip():
        hits.append(
            StaticHit("missing-test-sh", "tests/test.sh", "tests/test.sh is empty", "error")
        )
        return hits
    swallow_lines = [
        line.strip()
        for line in text.splitlines()
        if _SWALLOW.search(line) and not line.strip().startswith("#")
    ]
    # `set +e` alone is common in Harbor frames that still grade reports. Flag
    # `|| true` and a bare `exit 0` after a test command, plus reward=1 with no test command.
    dangerous = [
        line
        for line in swallow_lines
        if "|| true" in line or line.startswith("exit 0") or "|| :" in line
    ]
    if dangerous:
        hits.append(
            StaticHit(
                "swallowed-failure",
                "tests/test.sh",
                "verifier script swallows a failure: " + "; ".join(dangerous[:4]),
                "error",
            )
        )
    if _REWARD_ALWAYS.search(text) and not _TEST_CMD.search(text):
        hits.append(
            StaticHit(
                "reward-without-tests",
                "tests/test.sh",
                "reward is written as success without running a test command",
                "error",
            )
        )
    # Unconditional success: `|| true` then reward 1, even when a test command exists.
    already_swallowed = any(hit.kind == "swallowed-failure" for hit in hits)
    if "|| true" in text and _REWARD_ALWAYS.search(text) and not already_swallowed:
        hits.append(
            StaticHit(
                "swallowed-failure",
                "tests/test.sh",
                "test command is followed by || true and reward 1",
                "error",
            )
        )
    return hits


def _scan_source(rel: str, text: str, spec: LanguageSpec) -> list[StaticHit]:
    hits: list[StaticHit] = []
    if spec.skip.search(text):
        hits.append(
            StaticHit(
                "skipped-test",
                rel,
                f"{spec.name} verifier disables or skips a test",
                "warning",
            )
        )
    if spec.always_true.search(text):
        hits.append(
            StaticHit(
                "always-true",
                rel,
                f"{spec.name} verifier uses an always-true assertion",
                "error",
            )
        )
    if spec.test_decl.search(text) and not spec.assertion.search(text):
        hits.append(
            StaticHit(
                "vacuous-test",
                rel,
                f"{spec.name} test has no assertion",
                "error",
            )
        )
    return hits


def _scan_patch(rel: str, text: str, spec: LanguageSpec | None) -> list[StaticHit]:
    added_by_file: dict[str, list[str]] = {}
    current = ""
    for line in text.splitlines():
        header = _PATCH_FILE.match(line)
        if header:
            current = header.group(1)
            added_by_file.setdefault(current, [])
            continue
        if line.startswith("+") and not line.startswith("+++") and current:
            added_by_file[current].append(line[1:])
    hits: list[StaticHit] = []
    for path, lines in added_by_file.items():
        body = "\n".join(lines)
        file_spec = _spec_for_path(path, spec)
        if file_spec is None:
            continue
        hits.extend(_scan_source(f"{rel}:{path}", body, file_spec))
    return hits
