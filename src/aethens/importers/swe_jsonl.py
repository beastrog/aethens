"""Generic SWE-style JSONL importer driven by a YAML field map.

``aethens import swe-jsonl SOURCE.jsonl OUT --map MAP.yaml`` reads records whose field names
differ from the SWE-bench org export and writes the same aethens-task/v1 layout as
``aethens.importers.swebench``. The importer only reads files and writes files. It never runs
task or candidate code and never uses the network.

The map names, for each canonical field, the source path in the record (dotted paths walk
nested objects). Required canonical fields: instance_id, image, repo, patch, test_patch,
FAIL_TO_PASS, PASS_TO_PASS, test_command, log_parser. A missing or wrong field raises
``FieldMapError`` that names the canonical field.

``test_command`` may be a full eval script (kept verbatim) or a command / list of commands
(wrapped with the SWE-bench test-output markers so the existing harness can grade the log).
A synthesized script runs the mapped commands; it does not claim to reproduce a dataset's
full official harness. Optional map fields: problem_statement, eval_type, rebuild_cmds.
``log_parser_aliases`` rewrite parser names such as ``pytest`` to ``parse_log_pytest``.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from aethens.errors import FieldMapError
from aethens.importers.common import TaskDraft
from aethens.importers.swebench import swebench_drafts

MAP_SCHEMA = "aethens-swe-map/v1"
REQUIRED_FIELDS = (
    "instance_id",
    "image",
    "repo",
    "patch",
    "test_patch",
    "FAIL_TO_PASS",
    "PASS_TO_PASS",
    "test_command",
    "log_parser",
)
OPTIONAL_FIELDS = ("problem_statement", "eval_type", "rebuild_cmds")
START_TEST_OUTPUT = ": '>>>>> Start Test Output'"
END_TEST_OUTPUT = ": '>>>>> End Test Output'"


class _UniqueKeyLoader(yaml.SafeLoader):
    """SafeLoader that rejects duplicate mapping keys."""


def _construct_mapping(loader: _UniqueKeyLoader, node: yaml.MappingNode) -> dict[Any, Any]:
    seen: set[Any] = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node)
        if key in seen:
            raise FieldMapError(f"duplicate key {key!r} at line {key_node.start_mark.line + 1}")
        seen.add(key)
    return loader.construct_mapping(node)


_UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_mapping,
)


@dataclass(frozen=True)
class FieldMap:
    """A validated field map: canonical name -> source path, plus optional parser aliases."""

    fields: Mapping[str, str]
    log_parser_aliases: Mapping[str, str]
    source: str


def load_field_map(path: Path) -> FieldMap:
    """Read and validate a YAML field map. Raises FieldMapError naming the bad field."""
    if not path.is_file():
        raise FieldMapError(f"{path}: no such map file")
    try:
        raw = yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)  # noqa: S506
    except FieldMapError:
        raise
    except yaml.YAMLError as exc:
        raise FieldMapError(f"{path}: invalid YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise FieldMapError(f"{path}: expected a mapping at the top level")
    schema = raw.get("schema")
    if schema != MAP_SCHEMA:
        raise FieldMapError(f"{path}: schema must be {MAP_SCHEMA!r}, got {schema!r}")
    fields_raw = raw.get("fields")
    if not isinstance(fields_raw, dict):
        raise FieldMapError(f"{path}: missing field fields")
    unknown = sorted(
        str(k) for k in fields_raw if k not in REQUIRED_FIELDS and k not in OPTIONAL_FIELDS
    )
    if unknown:
        raise FieldMapError(f"{path}: unknown field {unknown[0]}")
    fields: dict[str, str] = {}
    for name in REQUIRED_FIELDS:
        if name not in fields_raw:
            raise FieldMapError(f"map missing field {name}")
        fields[name] = _source_path(fields_raw[name], name)
    for name in OPTIONAL_FIELDS:
        if name in fields_raw:
            fields[name] = _source_path(fields_raw[name], name)
    aliases_raw = raw.get("log_parser_aliases", {})
    if aliases_raw is None:
        aliases_raw = {}
    if not isinstance(aliases_raw, dict) or not all(
        isinstance(k, str) and isinstance(v, str) and k and v for k, v in aliases_raw.items()
    ):
        raise FieldMapError("map field log_parser_aliases must be a mapping of strings")
    source = raw.get("source", "")
    if source is None:
        source = ""
    if not isinstance(source, str):
        raise FieldMapError("map field source must be a string")
    return FieldMap(fields=fields, log_parser_aliases=dict(aliases_raw), source=source)


def _source_path(value: object, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise FieldMapError(f"map field {name} must be a non-empty source field path")
    parts = value.split(".")
    if any(not p for p in parts):
        raise FieldMapError(f"map field {name} has an empty path segment")
    return value


def _lookup(row: Mapping[str, Any], path: str, name: str, iid: str) -> Any:
    current: Any = row
    walked: list[str] = []
    for part in path.split("."):
        walked.append(part)
        if not isinstance(current, Mapping) or part not in current:
            where = f"{iid}: " if iid else ""
            raise FieldMapError(
                f"{where}map field {name}: record missing {'.'.join(walked)} (mapped from {path})"
            )
        current = current[part]
    if current is None:
        where = f"{iid}: " if iid else ""
        raise FieldMapError(f"{where}map field {name}: {path} is null")
    return current


def _as_script(test_command: object, rebuild: object, iid: str) -> str:
    commands: list[str]
    if isinstance(test_command, str):
        if _looks_like_script(test_command):
            return test_command if test_command.endswith("\n") else test_command + "\n"
        if not test_command.strip():
            raise FieldMapError(f"{iid}: map field test_command is empty")
        commands = [test_command]
    elif isinstance(test_command, list) and all(isinstance(v, str) for v in test_command):
        if not test_command or not all(v.strip() for v in test_command):
            raise FieldMapError(f"{iid}: map field test_command is empty")
        commands = list(test_command)
    else:
        raise FieldMapError(f"{iid}: map field test_command must be a string or a list of strings")
    rebuild_cmds = _rebuild_list(rebuild, iid)
    lines = [
        "#!/bin/bash",
        "# Generated by aethens.importers.swe_jsonl from the mapped test_command.",
        "set -uxo pipefail",
        "cd /testbed",
        *rebuild_cmds,
        START_TEST_OUTPUT,
        *commands,
        END_TEST_OUTPUT,
    ]
    return "\n".join(lines) + "\n"


def _looks_like_script(value: str) -> bool:
    stripped = value.lstrip()
    return ">>>>> Start Test Output" in value or stripped.startswith("#!")


def _rebuild_list(value: object, iid: str) -> list[str]:
    if value is None or value == "":
        return []
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return [v for v in value if v.strip()]
    raise FieldMapError(f"{iid}: map field rebuild_cmds must be a list of strings")


def remap_row(row: Mapping[str, Any], field_map: FieldMap) -> dict[str, Any]:
    """Turn one source record into the SWE-bench org export shape. Raises FieldMapError."""
    iid_raw = _lookup(row, field_map.fields["instance_id"], "instance_id", "")
    iid = str(iid_raw)
    mapped: dict[str, Any] = {"instance_id": iid}
    for name in REQUIRED_FIELDS:
        if name == "instance_id":
            continue
        mapped[name] = _lookup(row, field_map.fields[name], name, iid)
    for name in OPTIONAL_FIELDS:
        if name in field_map.fields:
            mapped[name] = _lookup(row, field_map.fields[name], name, iid)
    parser = mapped["log_parser"]
    if not isinstance(parser, str) or not parser.strip():
        raise FieldMapError(f"{iid}: map field log_parser must be a non-empty string")
    mapped["log_parser"] = field_map.log_parser_aliases.get(parser, parser)
    image = mapped["image"]
    if not isinstance(image, str) or not image.strip():
        raise FieldMapError(f"{iid}: map field image must be a non-empty string")
    repo = mapped["repo"]
    if not isinstance(repo, str):
        raise FieldMapError(f"{iid}: map field repo must be a string")
    patch = mapped["patch"]
    if not isinstance(patch, str):
        raise FieldMapError(f"{iid}: map field patch must be a string")
    test_patch = mapped["test_patch"]
    if not isinstance(test_patch, str):
        raise FieldMapError(f"{iid}: map field test_patch must be a string")
    statement = mapped.get("problem_statement", "")
    if statement is None:
        statement = ""
    if not isinstance(statement, str):
        raise FieldMapError(f"{iid}: map field problem_statement must be a string")
    eval_type = mapped.get("eval_type", "pass_and_fail")
    if not isinstance(eval_type, str):
        raise FieldMapError(f"{iid}: map field eval_type must be a string")
    return {
        "instance_id": iid,
        "repo": repo,
        "image": image,
        "eval_script": _as_script(mapped["test_command"], mapped.get("rebuild_cmds"), iid),
        "log_parser": mapped["log_parser"],
        "eval_type": eval_type,
        "patch": patch,
        "test_patch": test_patch,
        "FAIL_TO_PASS": mapped["FAIL_TO_PASS"],
        "PASS_TO_PASS": mapped["PASS_TO_PASS"],
        "problem_statement": statement,
    }


def swe_jsonl_drafts(
    rows: Iterable[Mapping[str, Any]],
    field_map: FieldMap,
    *,
    timeout_s: int = 1800,
) -> Iterator[TaskDraft]:
    """One draft per mapped SWE-style record. Raises FieldMapError or ImporterError."""
    source = field_map.source or "swe-jsonl field map"
    remapped = [remap_row(row, field_map) for row in rows]
    for draft in swebench_drafts(remapped, timeout_s=timeout_s, source=source):
        provenance = dict(draft.provenance)
        provenance["importer"] = "aethens.importers.swe_jsonl.swe_jsonl_drafts"
        provenance["benchmark"] = "SWE-style"
        provenance["licence"] = (
            "see bench/LICENSES.md for the mapped source; instance files are not redistributed"
        )
        yield TaskDraft(
            id=draft.id,
            statement=draft.statement,
            starter=draft.starter,
            gold=draft.gold,
            tests=draft.tests,
            verifier=draft.verifier,
            image=draft.image,
            timeout_s=draft.timeout_s,
            provenance=provenance,
        )


def mapped_instance_id(row: Mapping[str, Any], field_map: FieldMap) -> str:
    """The upstream id of ``row`` after applying the map. Used by ``--only``."""
    return str(_lookup(row, field_map.fields["instance_id"], "instance_id", ""))
