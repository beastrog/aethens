"""Detect the Harbor task language from task.toml, test.sh and verifier files."""

from __future__ import annotations

from collections.abc import Iterable, Mapping

from aethens.harbor.languages import LANGUAGES, LanguageSpec

HARBOR_LANGUAGES = tuple(spec.name for spec in LANGUAGES)


def detect_language(
    *,
    metadata_language: str,
    test_sh: str,
    relative_files: Iterable[str],
) -> str:
    """Return a supported language name, or ``unknown``."""
    alias = metadata_language.strip().lower()
    if alias:
        for spec in LANGUAGES:
            if alias == spec.name or alias in spec.metadata_aliases:
                return spec.name
    files = tuple(relative_files)
    scores: dict[str, int] = {spec.name: 0 for spec in LANGUAGES}
    for spec in LANGUAGES:
        scores[spec.name] += _score(spec, test_sh, files)
    # TypeScript and JavaScript share test.sh commands; prefer TypeScript when
    # a .ts/.tsx test file or tsconfig is present.
    if scores["typescript"] and scores["javascript"]:
        if any(name.endswith((".ts", ".tsx")) or name.endswith("tsconfig.json") for name in files):
            scores["javascript"] = 0
        else:
            scores["typescript"] = 0
    best = max(scores.values())
    if best <= 0:
        return "unknown"
    winners = [name for name, score in scores.items() if score == best]
    return winners[0]


def _score(spec: LanguageSpec, test_sh: str, files: tuple[str, ...]) -> int:
    score = 0
    if spec.test_sh.search(test_sh):
        score += 3
    for rel in files:
        base = rel.rsplit("/", 1)[-1]
        if base in spec.manifest_names:
            score += 2
        if spec.test_file.search(rel):
            score += 2
    return score


def language_from_toml(meta: Mapping[str, object]) -> str:
    metadata = meta.get("metadata")
    if isinstance(metadata, dict):
        value = metadata.get("language")
        if isinstance(value, str):
            return value
    task = meta.get("task")
    if isinstance(task, dict):
        value = task.get("language")
        if isinstance(value, str):
            return value
    return ""
