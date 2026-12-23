"""Per-language Harbor file names and test commands.

How a test of each language is recognised and judged is in ``aethens.harbor.cases``.
Adding a language means one ``LanguageSpec`` here and one reader there.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class LanguageSpec:
    name: str
    metadata_aliases: tuple[str, ...]
    manifest_names: tuple[str, ...]
    suffixes: tuple[str, ...]
    test_file: re.Pattern[str]
    test_sh: re.Pattern[str]


# Paths come from the task, and from patch headers of any length: no pattern here may rescan a
# path once per slash.
_JS_RUNNER = re.compile(
    r"\b(?:vitest|jest|mocha|(?:npm|pnpm|bun)\s+test|node\s+--test)\b", re.MULTILINE
)

LANGUAGES: tuple[LanguageSpec, ...] = (
    LanguageSpec(
        name="python",
        metadata_aliases=("python", "py"),
        manifest_names=("pyproject.toml", "pytest.ini", "setup.cfg"),
        suffixes=(".py",),
        test_file=re.compile(r"(?:^|/)(?:test_[^/]*|[^/]*_test)\.py$"),
        test_sh=re.compile(r"\b(?:pytest|python3?\s+-m\s+(?:pytest|unittest))\b"),
    ),
    LanguageSpec(
        name="go",
        metadata_aliases=("go", "golang"),
        manifest_names=("go.mod",),
        suffixes=(".go",),
        test_file=re.compile(r"_test\.go$"),
        test_sh=re.compile(r"\bgo\s+test\b"),
    ),
    LanguageSpec(
        name="typescript",
        metadata_aliases=("typescript", "ts"),
        manifest_names=("tsconfig.json",),
        suffixes=(".ts", ".tsx", ".mts", ".cts"),
        test_file=re.compile(r"\.(?:test|spec)\.(?:tsx?|mts|cts)$"),
        test_sh=_JS_RUNNER,
    ),
    LanguageSpec(
        name="javascript",
        metadata_aliases=("javascript", "js", "node"),
        manifest_names=("package.json",),
        suffixes=(".js", ".jsx", ".mjs", ".cjs"),
        test_file=re.compile(r"\.(?:test|spec)\.(?:jsx?|mjs|cjs)$"),
        test_sh=_JS_RUNNER,
    ),
    LanguageSpec(
        name="rust",
        metadata_aliases=("rust", "rs"),
        manifest_names=("Cargo.toml",),
        suffixes=(".rs",),
        test_file=re.compile(r"\.rs$"),
        test_sh=re.compile(r"\bcargo\s+(?:test|nextest)\b"),
    ),
)

# Files that can hold a test, a test patch or the verifier script.
SOURCE_SUFFIXES = (
    *(suffix for spec in LANGUAGES for suffix in spec.suffixes),
    ".sh",
    ".patch",
    ".diff",
)

LANGUAGE_BY_NAME = {spec.name: spec for spec in LANGUAGES}

# Test files that are the input of another test. The Go tool ignores testdata as well.
_FIXTURE = re.compile(r"(?:^|/)(?:testdata|fixtures|__fixtures__)/")


def is_fixture(rel: str) -> bool:
    return _FIXTURE.search(rel) is not None


def spec_for(language: str) -> LanguageSpec | None:
    return LANGUAGE_BY_NAME.get(language)
