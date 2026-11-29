"""Partial-gold and one-mutant candidate overlays. No Docker, no network, no labels."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from aethens.probes import ProbeError, one_mutant, partial_gold, read_gold, write_probes


def test_partial_gold_blanks_only_the_last_function() -> None:
    files = {
        "a.py": b"def keep():\n    return 1\n\ndef drop():\n    return 2\n",
        "notes.txt": b"leave me\n",
    }
    probe = partial_gold(files)
    written = dict(probe.files)
    assert probe.kind == "partial-gold"
    assert probe.changed == "a.py"
    assert "drop" in probe.detail
    assert written["notes.txt"] == b"leave me\n"
    text = written["a.py"].decode()
    assert "def keep():\n    return 1\n" in text
    assert "return 2" not in text
    assert "NotImplementedError" in text
    assert "partial gold" in text


def test_partial_gold_changes_the_last_python_file() -> None:
    files = {
        "a.py": b"def a():\n    return 1\n",
        "b.py": b"def b():\n    return 2\n",
    }
    probe = partial_gold(files)
    written = dict(probe.files)
    assert probe.changed == "b.py"
    assert written["a.py"] == files["a.py"]
    assert b"return 2" not in written["b.py"]


def test_partial_gold_keeps_a_decorator_once() -> None:
    files = {"m.py": b"def keep():\n    return 1\n\n@dec\ndef drop():\n    return 2\n"}
    text = dict(partial_gold(files).files)["m.py"].decode()
    assert text.count("@dec") == 1
    assert "def keep():\n    return 1\n" in text
    assert "return 2" not in text


def test_partial_gold_rewrites_a_one_line_function() -> None:
    files = {"m.py": b"def f(): return 1\n"}
    text = dict(partial_gold(files).files)["m.py"].decode()
    assert "def f(" in text
    assert "return 1" not in text
    assert "partial gold" in text


def test_partial_gold_refuses_when_there_is_no_function() -> None:
    with pytest.raises(ProbeError, match="no module-level function"):
        partial_gold({"m.py": b"x = 'hi'\n"})


def test_mutant_changes_one_file_and_is_deterministic() -> None:
    files = {
        "add.py": b"def add(a, b):\n    return a + b\n",
        "notes.txt": b"same\n",
    }
    first = one_mutant(files, seed=0, salt="task")
    second = one_mutant(files, seed=0, salt="task")
    assert first == second
    assert first.kind == "mutant"
    assert first.changed == "add.py"
    written = dict(first.files)
    assert written["notes.txt"] == b"same\n"
    assert written["add.py"] != files["add.py"]
    assert "add.py:" in first.detail


def test_mutant_refuses_when_nothing_changes_bytecode() -> None:
    with pytest.raises(ProbeError, match="no bytecode-changing"):
        one_mutant({"m.py": b"x = 'hi'\n"}, seed=0, salt="task")


def test_read_gold_rejects_a_symlink_that_leaves_the_directory(tmp_path: Path) -> None:
    gold = tmp_path / "gold"
    gold.mkdir()
    outside = tmp_path / "secret.py"
    outside.write_text("x = 1\n", encoding="utf-8")
    (gold / "leak.py").symlink_to(outside)
    with pytest.raises(ProbeError, match="outside"):
        read_gold(gold)


def test_write_probes_refuses_to_overwrite_and_writes_no_label(tmp_path: Path) -> None:
    files = {"a.py": b"def a():\n    return 1\n"}
    probe = partial_gold(files)
    written = write_probes(tmp_path / "out", [probe])
    assert written[0].is_dir()
    assert (written[0] / "a.py").read_bytes() == dict(probe.files)["a.py"]
    meta = json.loads((tmp_path / "out" / "partial-gold.json").read_text(encoding="utf-8"))
    assert meta["label"] == "invalid"
    assert meta["label_source"] is None
    assert meta["changed"] == "a.py"
    assert list((tmp_path / "out").rglob("*.label.yaml")) == []
    with pytest.raises(ProbeError, match="already exists"):
        write_probes(tmp_path / "out", [probe])
