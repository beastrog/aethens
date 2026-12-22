"""Per-language Harbor verifier patterns.

Each language module is a small table of file names, test.sh commands, assertion
markers, skip markers and always-true assertions. Adding a language means adding
one ``LanguageSpec`` to ``LANGUAGES``.
"""

from __future__ import annotations

import re
from dataclasses import dataclass


@dataclass(frozen=True)
class LanguageSpec:
    name: str
    metadata_aliases: tuple[str, ...]
    manifest_names: tuple[str, ...]
    test_file: re.Pattern[str]
    test_sh: re.Pattern[str]
    assertion: re.Pattern[str]
    skip: re.Pattern[str]
    always_true: re.Pattern[str]
    test_decl: re.Pattern[str]


def _rx(pattern: str) -> re.Pattern[str]:
    return re.compile(pattern, re.MULTILINE)


LANGUAGES: tuple[LanguageSpec, ...] = (
    LanguageSpec(
        name="python",
        metadata_aliases=("python", "py"),
        manifest_names=("pyproject.toml", "pytest.ini", "setup.cfg"),
        test_file=_rx(r"(^|/)(test_.*|.*_test)\.py$"),
        test_sh=_rx(r"\b(pytest|python3?\s+-m\s+pytest|python3?\s+-m\s+unittest)\b"),
        assertion=_rx(r"\b(assert|self\.assert\w+|pytest\.raises|raises\()\b"),
        skip=_rx(r"@(pytest\.mark\.)?(skip|skipif)|unittest\.skip|pytest\.skip\("),
        # Require the end of the expression so `assert 1 == f()` is not an always-true hit.
        always_true=_rx(r"assert\s+(True|1)\s*(?:$|[,#;])|assertTrue\(\s*True\s*\)"),
        # Tabs/spaces only: a leading `\s` made blank lines quadratic in the Python RE engine.
        test_decl=_rx(r"^[ \t]*def\s+test_"),
    ),
    LanguageSpec(
        name="go",
        metadata_aliases=("go", "golang"),
        manifest_names=("go.mod",),
        test_file=_rx(r"(^|/).*_test\.go$"),
        test_sh=_rx(r"\bgo\s+test\b"),
        assertion=_rx(
            r"\b(t\.(Error|Errorf|Fatal|Fatalf|Fail|FailNow)|"
            r"assert\.\w+|require\.\w+|So\(|SoMsg\()"
        ),
        skip=_rx(r"\bt\.Skip(Now|f)?\("),
        always_true=_rx(r"if\s+true\s*\{"),
        test_decl=_rx(r"func\s+Test[A-Z]\w*\s*\("),
    ),
    LanguageSpec(
        name="typescript",
        metadata_aliases=("typescript", "ts"),
        manifest_names=("tsconfig.json",),
        test_file=_rx(r"(^|/).*(\.test|\.spec)\.(ts|tsx)$"),
        test_sh=_rx(r"\b(vitest|jest|mocha|npm\s+test|pnpm\s+test|bun\s+test|node\s+--test)\b"),
        assertion=_rx(r"\b(expect\(|assert(\.|Equal|Ok|Strict)?\(|should\.|chai\.)"),
        skip=_rx(r"\b((test|it|describe)\.(skip|todo)|xit\(|xtest\()"),
        always_true=_rx(
            r"expect\(\s*(true|1)\s*\)\.(toBe|toEqual|toBeTruthy)\(\s*(true|1)\s*\)"
            r"|assert\(\s*true\s*\)"
        ),
        test_decl=_rx(r"\b((test|it)\s*\(| (test|it)\.(only|skip)\s*\()"),
    ),
    LanguageSpec(
        name="javascript",
        metadata_aliases=("javascript", "js", "node"),
        manifest_names=("package.json",),
        test_file=_rx(r"(^|/).*(\.test|\.spec)\.(js|mjs|cjs|jsx)$"),
        test_sh=_rx(r"\b(vitest|jest|mocha|npm\s+test|pnpm\s+test|bun\s+test|node\s+--test)\b"),
        assertion=_rx(r"\b(expect\(|assert(\.|Equal|Ok|Strict)?\(|should\.|chai\.)"),
        skip=_rx(r"\b((test|it|describe)\.(skip|todo)|xit\(|xtest\()"),
        always_true=_rx(
            r"expect\(\s*(true|1)\s*\)\.(toBe|toEqual|toBeTruthy)\(\s*(true|1)\s*\)"
            r"|assert\(\s*true\s*\)"
        ),
        test_decl=_rx(r"\b((test|it)\s*\(| (test|it)\.(only|skip)\s*\()"),
    ),
    LanguageSpec(
        name="rust",
        metadata_aliases=("rust", "rs"),
        manifest_names=("Cargo.toml",),
        test_file=_rx(r"(^|/)(tests/.+\.rs|.+\.rs)$"),
        test_sh=_rx(r"\bcargo\s+(test|nextest)\b"),
        assertion=_rx(r"\b(assert!|assert_eq!|assert_ne!|debug_assert)"),
        skip=_rx(r"#\[\s*ignore"),
        always_true=_rx(r"assert!\(\s*true\s*\)|assert_eq!\(\s*1\s*,\s*1\s*\)"),
        test_decl=_rx(r"#\[\s*test\s*\]"),
    ),
)

LANGUAGE_BY_NAME = {spec.name: spec for spec in LANGUAGES}


def spec_for(language: str) -> LanguageSpec | None:
    return LANGUAGE_BY_NAME.get(language)
