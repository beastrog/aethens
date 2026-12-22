"""CLI for findings probes and the Terminal-Bench 2 converter. No Docker, no network."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aethens.cli import main
from aethens.scaffold import write_example


def _flat(text: str) -> str:
    return " ".join(text.split())


def test_probes_help_states_the_limits(capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["probes", "--help"])
    assert exc.value.code == 0
    out = _flat(capsys.readouterr().out)
    assert "does not run the verifier" in out
    assert "does not write a C003 label" in out
    assert "partial-gold" in out
    assert "mutant" in out


def test_probes_writes_both_overlays(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    task = tmp_path / "demo"
    write_example(task)
    out = tmp_path / "probes"
    assert main(["probes", str(task), "--out", str(out), "--seed", "0"]) == 0
    text = capsys.readouterr().out
    assert "partial-gold" in text
    assert "mutant" in text
    gold = (task / "gold" / "add.py").read_bytes()
    partial = (out / "partial-gold" / "add.py").read_text(encoding="utf-8")
    mutant = (out / "mutant" / "add.py").read_bytes()
    assert "partial gold" in partial
    assert "return a + b" not in partial
    assert mutant != gold
    meta = json.loads((out / "partial-gold.json").read_text(encoding="utf-8"))
    assert meta["label_source"] is None
    assert list(out.rglob("*.label.yaml")) == []


def test_probes_refuses_a_gold_with_no_function(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    task = tmp_path / "demo"
    write_example(task)
    (task / "gold" / "add.py").write_text("x = 'hi'\n", encoding="utf-8")
    assert main(["probes", str(task), "--out", str(tmp_path / "out")]) == 2
    err = capsys.readouterr().err
    assert "ProbeError" in err
    assert not (tmp_path / "out").exists()


def test_convert_tb2_help_keeps_audit_isolation_out(
    capsys: pytest.CaptureFixture[str],
) -> None:
    with pytest.raises(SystemExit) as exc:
        main(["convert-tb2", "--help"])
    assert exc.value.code == 0
    out = _flat(capsys.readouterr().out)
    assert "does not change aethens audit isolation" in out
    assert "not part of make check" in out
    assert "local Terminal-Bench 2 checkout" in out


def test_convert_tb2_skips_a_non_template_without_docker(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def boom(*_args: object, **_kwargs: object) -> None:
        raise AssertionError("docker was called")

    monkeypatch.setattr("aethens.tb2convert.Docker.run", boom)
    task = tmp_path / "tb2" / "demo"
    (task / "tests").mkdir(parents=True)
    (task / "task.toml").write_text(
        '[environment]\ndocker_image = "example.invalid/none:1"\n',
        encoding="utf-8",
    )
    (task / "tests" / "test.sh").write_text("#!/bin/bash\necho nope\n", encoding="utf-8")
    out = tmp_path / "out"
    assert (
        main(
            [
                "convert-tb2",
                "--tb2",
                str(tmp_path / "tb2"),
                "--out",
                str(out),
                "--only",
                "demo",
            ]
        )
        == 0
    )
    log = json.loads((out / "conversion.json").read_text(encoding="utf-8"))
    assert log["demo"]["status"] == "skipped"
    assert "non-template" in log["demo"]["reason"]
    assert "demo skipped" in _flat(capsys.readouterr().out)


def test_convert_tb2_missing_checkout_is_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert (
        main(
            [
                "convert-tb2",
                "--tb2",
                str(tmp_path / "missing"),
                "--out",
                str(tmp_path / "out"),
            ]
        )
        == 2
    )
    assert "aethens: error:" in capsys.readouterr().err


def test_convert_tb2_errors_are_exit_2(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def boom(task_dir: Path, out: Path, docker: object) -> dict[str, object]:
        raise RuntimeError("simulated convert failure")

    monkeypatch.setattr("aethens.tb2convert.convert", boom)
    task = tmp_path / "tb2" / "demo"
    (task / "tests").mkdir(parents=True)
    (task / "task.toml").write_text(
        '[environment]\ndocker_image = "python:3.12-slim"\n',
        encoding="utf-8",
    )
    (task / "tests" / "test.sh").write_text("#!/bin/bash\necho nope\n", encoding="utf-8")
    out = tmp_path / "out"
    assert (
        main(
            [
                "convert-tb2",
                "--tb2",
                str(tmp_path / "tb2"),
                "--out",
                str(out),
                "--only",
                "demo",
            ]
        )
        == 2
    )
    log = json.loads((out / "conversion.json").read_text(encoding="utf-8"))
    assert log["demo"]["status"] == "error"


def test_convert_tb2_corrupt_conversion_json_is_exit_2(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out"
    out.mkdir()
    (out / "conversion.json").write_text("{not-json", encoding="utf-8")
    (tmp_path / "tb2").mkdir()
    assert (
        main(
            [
                "convert-tb2",
                "--tb2",
                str(tmp_path / "tb2"),
                "--out",
                str(out),
            ]
        )
        == 2
    )
    assert "aethens: error:" in capsys.readouterr().err
