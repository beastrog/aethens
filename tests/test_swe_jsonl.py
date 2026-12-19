"""Generic SWE-style JSONL importer with a field map (T4).

Records are synthetic. Field names match the public exports listed in bench/LICENSES.md;
no dataset instance is stored here and no network is used.
"""

from __future__ import annotations

import json
import socket
import subprocess
from pathlib import Path

import pytest

from aethens.adapters import load_task
from aethens.cli.main import main
from aethens.errors import FieldMapError, ImporterError
from aethens.importers.common import EMPTY_MARKER
from aethens.importers.swe_jsonl import load_field_map, swe_jsonl_drafts
from aethens.importers.swebench import swebench_drafts

MAPS = Path(__file__).resolve().parents[1] / "bench" / "real" / "maps"

SWE_SCRIPT = """#!/bin/bash
set -uxo pipefail
cd /testbed
: '>>>>> Start Test Output'
pytest -rA tests/test_x.py
: '>>>>> End Test Output'
"""

VERIFIED_ROW = {
    "instance_id": "octo__octo-42",
    "repo": "octo/octo",
    "image": "swebench/sweb.eval.x86_64.octo_1776_octo-42:latest",
    "eval_script": SWE_SCRIPT,
    "log_parser": "parse_log_pytest",
    "eval_type": "pass_and_fail",
    "patch": "diff --git a/x.py b/x.py\n",
    "test_patch": "diff --git a/tests/test_x.py b/tests/test_x.py\n",
    "FAIL_TO_PASS": ["tests/test_x.py::test_new"],
    "PASS_TO_PASS": ["tests/test_x.py::test_old"],
    "problem_statement": "x is wrong",
}

LIVE_ROW = {
    "instance_id": "octo__octo-7",
    "repo": "octo/octo",
    "docker_image": "example/sweb.eval.x86_64.octo_1776_octo-7:latest",
    "test_cmds": ["pytest -rA tests/test_x.py"],
    "rebuild_cmds": [],
    "log_parser": "pytest",
    "patch": "diff --git a/x.py b/x.py\n",
    "test_patch": "diff --git a/tests/test_x.py b/tests/test_x.py\n",
    "FAIL_TO_PASS": ["tests/test_x.py::test_new"],
    "PASS_TO_PASS": ["tests/test_x.py::test_old"],
    "problem_statement": "x is wrong",
}

REBENCH_ROW = {
    "instance_id": "octo__octo-9",
    "repo": "octo/octo",
    "docker_image": "example/sweb.eval.x86_64.octo_1776_octo-9",
    "image_name": "example/sweb.eval.x86_64.octo_1776_octo-9",
    "install_config": {
        "install": "pip install -e .",
        "log_parser": "parse_log_pytest",
        "test_cmd": "pytest -rA tests/test_x.py",
    },
    "patch": "diff --git a/x.py b/x.py\n",
    "test_patch": "diff --git a/tests/test_x.py b/tests/test_x.py\n",
    "FAIL_TO_PASS": ["tests/test_x.py::test_new"],
    "PASS_TO_PASS": ["tests/test_x.py::test_old"],
    "problem_statement": "x is wrong",
}

LIVE_MAP = """
schema: aethens-swe-map/v1
fields:
  instance_id: instance_id
  image: docker_image
  repo: repo
  patch: patch
  test_patch: test_patch
  FAIL_TO_PASS: FAIL_TO_PASS
  PASS_TO_PASS: PASS_TO_PASS
  test_command: test_cmds
  log_parser: log_parser
  problem_statement: problem_statement
  rebuild_cmds: rebuild_cmds
log_parser_aliases:
  pytest: parse_log_pytest
"""

REBENCH_MAP = """
schema: aethens-swe-map/v1
fields:
  instance_id: instance_id
  image: docker_image
  repo: repo
  patch: patch
  test_patch: test_patch
  FAIL_TO_PASS: FAIL_TO_PASS
  PASS_TO_PASS: PASS_TO_PASS
  test_command: install_config.test_cmd
  log_parser: install_config.log_parser
  problem_statement: problem_statement
"""

IDENTITY_MAP = """
schema: aethens-swe-map/v1
fields:
  instance_id: instance_id
  image: image
  repo: repo
  patch: patch
  test_patch: test_patch
  FAIL_TO_PASS: FAIL_TO_PASS
  PASS_TO_PASS: PASS_TO_PASS
  test_command: eval_script
  log_parser: log_parser
  problem_statement: problem_statement
  eval_type: eval_type
"""


def _write_map(tmp_path: Path, text: str, name: str = "map.yaml") -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def test_live_and_rebench_maps_use_different_field_names(tmp_path: Path) -> None:
    live = next(swe_jsonl_drafts([LIVE_ROW], load_field_map(_write_map(tmp_path, LIVE_MAP))))
    rebench = next(
        swe_jsonl_drafts([REBENCH_ROW], load_field_map(_write_map(tmp_path, REBENCH_MAP, "r.yaml")))
    )
    assert live.image == LIVE_ROW["docker_image"]
    assert rebench.image == REBENCH_ROW["docker_image"]
    assert live.gold["solution.patch"] == LIVE_ROW["patch"]
    assert "pytest -rA tests/test_x.py" in live.tests["swe_eval.sh"]
    assert ">>>>> Start Test Output" in live.tests["swe_eval.sh"]
    spec_live = json.loads(live.tests["swe_spec.json"])
    spec_rebench = json.loads(rebench.tests["swe_spec.json"])
    assert spec_live["log_parser"] == "parse_log_pytest"
    assert spec_rebench["log_parser"] == "parse_log_pytest"
    assert spec_live["FAIL_TO_PASS"] == ["tests/test_x.py::test_new"]


def test_mapped_live_task_loads(tmp_path: Path) -> None:
    from aethens.importers import write_task

    draft = next(swe_jsonl_drafts([LIVE_ROW], load_field_map(_write_map(tmp_path, LIVE_MAP))))
    dest = write_task(draft, tmp_path / "out")
    task = load_task(dest)
    assert task.image == LIVE_ROW["docker_image"]
    assert (dest / "starter" / EMPTY_MARKER).exists()
    assert (dest / "gold" / "solution.patch").read_text() == LIVE_ROW["patch"]
    spec = json.loads((dest / "tests" / "swe_spec.json").read_text())
    assert spec["log_parser"] == "parse_log_pytest"
    prov = json.loads((dest / "PROVENANCE.json").read_text())
    assert prov["importer"] == "aethens.importers.swe_jsonl.swe_jsonl_drafts"


def test_mapped_rebench_nested_fields_load(tmp_path: Path) -> None:
    from aethens.importers import write_task

    draft = next(swe_jsonl_drafts([REBENCH_ROW], load_field_map(_write_map(tmp_path, REBENCH_MAP))))
    dest = write_task(draft, tmp_path / "out")
    task = load_task(dest)
    assert task.image == REBENCH_ROW["docker_image"]
    script = (dest / "tests" / "swe_eval.sh").read_text()
    assert "pytest -rA tests/test_x.py" in script
    assert ">>>>> End Test Output" in script


def test_verified_identity_map_keeps_eval_script(tmp_path: Path) -> None:
    mapped = next(
        swe_jsonl_drafts([VERIFIED_ROW], load_field_map(_write_map(tmp_path, IDENTITY_MAP)))
    )
    direct = next(swebench_drafts([VERIFIED_ROW]))
    assert mapped.tests["swe_eval.sh"] == direct.tests["swe_eval.sh"]
    assert mapped.image == direct.image
    assert mapped.gold == direct.gold


def test_committed_maps_load_synthetic_rows(tmp_path: Path) -> None:
    live = next(swe_jsonl_drafts([LIVE_ROW], load_field_map(MAPS / "swebench-live.yaml")))
    rebench = next(swe_jsonl_drafts([REBENCH_ROW], load_field_map(MAPS / "swe-rebench.yaml")))
    verified = next(
        swe_jsonl_drafts([VERIFIED_ROW], load_field_map(MAPS / "swebench-verified.yaml"))
    )
    assert live.image == LIVE_ROW["docker_image"]
    assert rebench.image == REBENCH_ROW["docker_image"]
    assert verified.image == VERIFIED_ROW["image"]
    from aethens.importers import write_task

    for draft in (live, rebench, verified):
        load_task(write_task(draft, tmp_path / draft.id))


def test_map_missing_required_field_names_the_field(tmp_path: Path) -> None:
    text = LIVE_MAP.replace("  image: docker_image\n", "")
    with pytest.raises(FieldMapError, match="image"):
        load_field_map(_write_map(tmp_path, text))


def test_map_wrong_source_field_names_the_field(tmp_path: Path) -> None:
    field_map = load_field_map(_write_map(tmp_path, LIVE_MAP))
    row = {k: v for k, v in LIVE_ROW.items() if k != "docker_image"}
    with pytest.raises(FieldMapError, match="image"):
        list(swe_jsonl_drafts([row], field_map))


def test_map_wrong_nested_field_names_the_field(tmp_path: Path) -> None:
    field_map = load_field_map(_write_map(tmp_path, REBENCH_MAP))
    row = dict(REBENCH_ROW, install_config={"log_parser": "parse_log_pytest"})
    with pytest.raises(FieldMapError, match="test_command"):
        list(swe_jsonl_drafts([row], field_map))


def test_map_rejects_non_string_source_path(tmp_path: Path) -> None:
    text = LIVE_MAP.replace("  image: docker_image\n", "  image: [docker_image]\n")
    with pytest.raises(FieldMapError, match="image"):
        load_field_map(_write_map(tmp_path, text))


def test_cli_swe_jsonl_requires_map(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    src = tmp_path / "rows.jsonl"
    src.write_text(json.dumps(LIVE_ROW) + "\n", encoding="utf-8")
    out = tmp_path / "out"
    assert main(["import", "swe-jsonl", str(src), str(out)]) == 2
    err = capsys.readouterr().err
    assert "FieldMapError" in err or "ImporterError" in err
    assert "--map" in err


def test_cli_swe_jsonl_imports_with_map(tmp_path: Path) -> None:
    src = tmp_path / "rows.jsonl"
    src.write_text(
        json.dumps(LIVE_ROW) + "\n" + json.dumps(dict(LIVE_ROW, instance_id="octo__octo-8")) + "\n",
        encoding="utf-8",
    )
    field_map = _write_map(tmp_path, LIVE_MAP)
    out = tmp_path / "out"
    rc = main(
        [
            "import",
            "swe-jsonl",
            str(src),
            str(out),
            "--map",
            str(field_map),
            "--only",
            "octo__octo-8",
        ]
    )
    assert rc == 0
    assert [p.name for p in out.iterdir()] == ["swe-octo__octo-8"]
    load_task(out / "swe-octo__octo-8")


def test_cli_map_rejected_for_other_formats(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    src = tmp_path / "rows.jsonl"
    src.write_text("{}\n", encoding="utf-8")
    field_map = _write_map(tmp_path, LIVE_MAP)
    rc = main(["import", "mbppplus", str(src), str(tmp_path / "out"), "--map", str(field_map)])
    assert rc == 2
    assert "--map" in capsys.readouterr().err


def test_importer_never_runs_code_or_uses_network(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*_a: object, **_k: object) -> None:
        raise AssertionError("importer must not run code or use the network")

    monkeypatch.setattr(subprocess, "Popen", boom)
    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(socket, "socket", boom)
    monkeypatch.setattr(socket, "create_connection", boom)
    draft = next(swe_jsonl_drafts([LIVE_ROW], load_field_map(_write_map(tmp_path, LIVE_MAP))))
    from aethens.importers import write_task

    load_task(write_task(draft, tmp_path / "out"))


def test_field_map_error_is_an_importer_error() -> None:
    assert issubclass(FieldMapError, ImporterError)
