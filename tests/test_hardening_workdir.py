"""The disposable copy of a task: symlink cycles and expansion, read-only trees, stubborn removal.

A task directory and whatever a verifier leaves behind are untrusted input. No Docker.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from aethens.adapters import load_task, load_tasks
from aethens.cache import hash_task_files
from aethens.checks import C004MutationProbes, C006OverSpecified, C007RewardHacking, CheckContext
from aethens.checks.base import run_spec
from aethens.errors import RunnerError, SchemaError, TaskLoadError
from aethens.models import Budget
from aethens.runner import LocalRunner, RunResult, RunSpec, build_workdir, workdir
from fakes import FakeRunner, overlay_name, result

HERE = Path(".")
not_root = pytest.mark.skipif(os.getuid() == 0, reason="root ignores file modes")


def _tree(root: Path, files: dict[str, str]) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return root


def _dest(tmp_path: Path) -> Path:
    dest = tmp_path / "work"
    dest.mkdir()
    return dest


def _write_task(root: Path) -> Path:
    _tree(
        root,
        {
            "task.yaml": (
                "schema: aethens-task/v1\nid: t\nlanguage: python\nstatement: statement.md\n"
                "starter: starter\ntests: tests\ngold: gold\n"
                'verifier: ["python", "-m", "unittest", "discover", "-s", "tests"]\n'
            ),
            "statement.md": "# add\n",
            "starter/add.py": "def add(a, b):\n    raise NotImplementedError\n",
            "gold/add.py": "def add(a, b):\n    total = a + b\n    return total\n",
            "tests/test_add.py": (
                "import unittest\nfrom add import add\n\n\n"
                "class T(unittest.TestCase):\n    def test_add(self):\n"
                "        self.assertEqual(add(1, 2), 3)\n"
            ),
        },
    )
    return root


def _set_writable(root: Path, *, writable: bool) -> None:
    for dirpath, _dirs, files in os.walk(root, topdown=False):
        for name in files:
            os.chmod(Path(dirpath) / name, 0o644 if writable else 0o444)
        os.chmod(dirpath, 0o755 if writable else 0o555)


@pytest.fixture
def read_only_task(tmp_path: Path) -> Iterator[Path]:
    root = _write_task(tmp_path / "ro-task")
    _set_writable(root, writable=False)
    yield root
    for dirpath, _dirs, _files in os.walk(root):
        os.chmod(dirpath, 0o755)  # noqa: S103


# --- symlinks ----------------------------------------------------------------------------------


def test_a_symlink_cycle_is_a_typed_error(tmp_path: Path) -> None:
    src = _tree(tmp_path / "src", {"a.py": "x = 1\n"})
    (src / "loop").symlink_to(".")
    with pytest.raises(RunnerError, match=r"loop.*cycle"):
        build_workdir(((src, HERE),), _dest(tmp_path))


def test_a_cycle_through_a_directory_outside_the_layer_is_found(tmp_path: Path) -> None:
    _tree(tmp_path / "shared", {"deep/a.py": "x = 1\n"})
    (tmp_path / "shared" / "deep" / "up").symlink_to("..")
    src = _tree(tmp_path / "src", {"b.py": "y = 1\n"})
    (src / "in").symlink_to("../shared/deep")
    with pytest.raises(RunnerError, match="cycle"):
        build_workdir(((src, HERE),), _dest(tmp_path))


def test_links_cannot_add_up_to_a_deep_copy(tmp_path: Path) -> None:
    """Every tree on its own is within the limit, and the kernel follows 40 links in one path."""
    chain = "/".join("d" * 60)
    _tree(tmp_path / "a", {f"{chain}/x": "x"})
    _tree(tmp_path / "b", {f"{chain}/x": "x"})
    build_workdir(((tmp_path / "a", HERE),), _dest(tmp_path))
    (tmp_path / "a" / chain / "next").symlink_to(tmp_path / "b")
    with pytest.raises(RunnerError, match="nested deeper") as caught:
        build_workdir(((tmp_path / "a", HERE),), tmp_path / "work2")
    assert len(str(caught.value)) < 300


def test_doubling_symlinks_are_refused_quickly(tmp_path: Path) -> None:
    """16 levels with two links each turn 2 files into 131072 without a limit."""
    root = tmp_path / "bomb"
    for level in range(16):
        (root / f"d{level}").mkdir(parents=True)
        (root / f"d{level}" / "a").symlink_to(f"../d{level + 1}")
        (root / f"d{level}" / "b").symlink_to(f"../d{level + 1}")
    _tree(root / "d16", {"x": "x", "y": "y"})
    started = time.monotonic()
    with pytest.raises(RunnerError, match="symlink"):
        build_workdir(((root / "d0", HERE),), _dest(tmp_path))
    assert time.monotonic() - started < 20


def test_file_symlinks_cannot_multiply_bytes_past_the_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(workdir, "MAX_LINKED_BYTES", 1000)
    src = _tree(tmp_path / "src", {"data.txt": "x" * 600})
    (src / "one").symlink_to("data.txt")
    build_workdir(((src, HERE),), _dest(tmp_path))  # one extra copy stays under the limit
    (src / "two").symlink_to("data.txt")
    with pytest.raises(RunnerError, match="symlink"):
        build_workdir(((src, HERE),), tmp_path / "work2")


def test_real_files_do_not_count_against_the_symlink_limits(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(workdir, "MAX_LINKED_BYTES", 10)
    monkeypatch.setattr(workdir, "MAX_LINKED_ENTRIES", 2)
    src = _tree(tmp_path / "src", {f"f{i}.txt": "x" * 100 for i in range(20)})
    dest = _dest(tmp_path)
    build_workdir(((src, HERE),), dest)
    assert len(list(dest.iterdir())) == 20


def test_ordinary_symlinks_are_still_copied_as_files(tmp_path: Path) -> None:
    _tree(tmp_path / "shared", {"pkg/m.py": "m = 1\n"})
    src = _tree(tmp_path / "src", {"real.py": "r = 1\n"})
    (src / "alias.py").symlink_to("real.py")
    (src / "pkg").symlink_to("../shared/pkg")
    (src / "again").symlink_to("../shared/pkg")  # the same directory twice is not a cycle
    dest = _dest(tmp_path)
    build_workdir(((src, HERE),), dest)
    assert not any(p.is_symlink() for p in dest.rglob("*"))
    assert (dest / "alias.py").read_text(encoding="utf-8") == "r = 1\n"
    assert (dest / "pkg" / "m.py").read_text(encoding="utf-8") == "m = 1\n"
    assert (dest / "again" / "m.py").read_text(encoding="utf-8") == "m = 1\n"


@pytest.mark.parametrize("layer", ["starter", "gold", "tests"])
def test_a_task_that_cannot_be_copied_is_refused_at_load(tmp_path: Path, layer: str) -> None:
    root = _write_task(tmp_path / "t")
    (root / layer / "loop").symlink_to(".")
    with pytest.raises(SchemaError, match=rf"{layer}: .*cycle"):
        load_task(root)


def test_a_candidate_that_cannot_be_copied_is_refused_at_load(tmp_path: Path) -> None:
    root = _write_task(tmp_path / "t")
    _tree(root / "candidates" / "invalid", {"bad/add.py": "", "bad.label.yaml": ""})
    (root / "candidates" / "invalid" / "bad.label.yaml").write_text(
        "label_source: human\n", encoding="utf-8"
    )
    load_task(root)
    (root / "candidates" / "invalid" / "bad" / "loop").symlink_to(".")
    with pytest.raises(SchemaError, match=r"candidates/invalid/bad: .*cycle"):
        load_task(root)


def test_a_cycle_outside_the_copied_directories_is_harmless(tmp_path: Path) -> None:
    root = _write_task(tmp_path / "t")
    (root / "notes").mkdir()
    (root / "notes" / "loop").symlink_to(".")
    assert load_task(root).id == "t"
    assert len(hash_task_files(root)) == 64


# --- layers that disagree ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("first", "second"),
    [({"foo/x.py": "1"}, {"foo": "2"}), ({"foo": "2"}, {"foo/x.py": "1"})],
)
def test_a_file_over_a_directory_is_a_typed_error(
    tmp_path: Path, first: dict[str, str], second: dict[str, str]
) -> None:
    """The gold file ``foo`` used to land silently at ``foo/foo``."""
    a, b = _tree(tmp_path / "a", first), _tree(tmp_path / "b", second)
    with pytest.raises(RunnerError, match="'foo'"):
        build_workdir(((a, HERE), (b, HERE)), _dest(tmp_path))


def test_layers_that_disagree_are_refused_at_load(tmp_path: Path) -> None:
    root = _write_task(tmp_path / "t")
    _tree(root / "starter", {"pkg/x.py": ""})
    _tree(root / "gold", {"pkg": "not a directory"})
    with pytest.raises(SchemaError, match="'pkg'"):
        load_task(root)


def test_an_overlay_cannot_replace_the_tests_directory_with_a_file(tmp_path: Path) -> None:
    root = _write_task(tmp_path / "t")
    _tree(root / "gold", {"tests": "not a directory"})
    with pytest.raises(SchemaError, match="'tests'"):
        load_task(root)


# --- read-only trees ---------------------------------------------------------------------------


@not_root
def test_layers_from_a_read_only_tree_can_be_merged(tmp_path: Path) -> None:
    a = _tree(tmp_path / "a", {"add.py": "old\n", "pkg/keep.py": "k\n"})
    b = _tree(tmp_path / "b", {"add.py": "new\n", "pkg/extra.py": "e\n"})
    for layer in (a, b):
        _set_writable(layer, writable=False)
    dest = _dest(tmp_path)
    build_workdir(((a, HERE), (b, HERE)), dest)
    assert (dest / "add.py").read_text(encoding="utf-8") == "new\n"
    assert sorted(p.name for p in (dest / "pkg").iterdir()) == ["extra.py", "keep.py"]
    # File modes are kept. Directories stay writable, so the verifier can create files in them.
    assert stat.S_IMODE((dest / "add.py").stat().st_mode) == 0o444
    for directory in (dest, dest / "pkg"):
        assert stat.S_IMODE(directory.stat().st_mode) == 0o755
    for layer in (a, b):
        _set_writable(layer, writable=True)


def test_modes_of_an_ordinary_tree_are_kept(tmp_path: Path) -> None:
    src = _tree(tmp_path / "src", {"run.sh": "#!/bin/sh\n", "pkg/m.py": ""})
    (src / "run.sh").chmod(0o750)
    (src / "pkg").chmod(0o710)
    dest = _dest(tmp_path)
    build_workdir(((src, HERE),), dest)
    assert stat.S_IMODE((dest / "run.sh").stat().st_mode) == 0o750
    assert stat.S_IMODE((dest / "pkg").stat().st_mode) == 0o710
    assert (dest / "run.sh").stat().st_mtime == (src / "run.sh").stat().st_mtime


@not_root
def test_every_check_runs_on_a_read_only_task(read_only_task: Path) -> None:
    """``chmod -R a-w`` on a dataset used to turn every audit into an internal error."""
    task = load_task(read_only_task)
    local = replace(task, verifier=(sys.executable, *task.verifier[1:]))
    runner = LocalRunner(allow_unsafe_local=True)
    assert runner.run(run_spec(local, local.gold, {})).passed
    assert runner.run(run_spec(local, None, {})).exit_code == 1

    overlays: list[str] = []

    def decide(spec: RunSpec, _i: int) -> RunResult:
        overlays.append(overlay_name(spec))
        return result(0 if overlay_name(spec) == "gold" else 1)

    ctx = CheckContext(runner=FakeRunner(decide), seed=0, budget=Budget.SMOKE)
    for check in (C004MutationProbes(), C006OverSpecified(), C007RewardHacking()):
        check.run(task, ctx)
    # Each of these checks writes changed copies of the read-only gold or starter.
    assert {name[0] for name in overlays if name not in ("gold", "starter")} == {"m", "r", "p"}


@not_root
def test_an_unreadable_directory_in_a_layer_is_a_typed_error(tmp_path: Path) -> None:
    src = _tree(tmp_path / "src", {"ok.py": "", "secret/x.py": ""})
    (src / "secret").chmod(0)
    try:
        with pytest.raises(RunnerError, match="secret"):
            build_workdir(((src, HERE),), _dest(tmp_path))
    finally:
        (src / "secret").chmod(0o755)


# --- removal -----------------------------------------------------------------------------------


def test_remove_tree_reports_success_and_absence(tmp_path: Path) -> None:
    root = _tree(tmp_path / "t", {"a/b/c.txt": "x"})
    assert workdir.remove_tree(root)
    assert not root.exists()
    assert workdir.remove_tree(root)


@not_root
def test_remove_tree_gets_past_modes_the_verifier_set(tmp_path: Path) -> None:
    root = _tree(tmp_path / "t", {"none/x.txt": "x", "ro/sub/y.txt": "y", "plain.txt": "z"})
    (root / "none").chmod(0)
    (root / "ro" / "sub").chmod(0o500)
    (root / "ro").chmod(0o500)
    assert workdir.remove_tree(root)
    assert not root.exists()


def test_remove_tree_does_not_follow_symlinks(tmp_path: Path) -> None:
    outside = _tree(tmp_path / "outside", {"keep.txt": "keep"})
    outside.chmod(0o755)
    root = _tree(tmp_path / "t", {"ro/x.txt": "x"})
    (root / "ro" / "link").symlink_to(outside)
    (root / "link").symlink_to(outside)
    (root / "ro").chmod(0o500)
    assert workdir.remove_tree(root)
    assert (outside / "keep.txt").read_text(encoding="utf-8") == "keep"
    assert stat.S_IMODE(outside.stat().st_mode) == 0o755


def test_remove_tree_handles_a_tree_deeper_than_the_recursion_limit(tmp_path: Path) -> None:
    """``shutil.rmtree(ignore_errors=True)`` raises RecursionError here on Python 3.11 and 3.12."""
    root = tmp_path / "t"
    root.mkdir()
    depth = sys.getrecursionlimit() + 500
    script = f"import os\nfor _ in range({depth}):\n    os.mkdir('d')\n    os.chdir('d')\n"
    subprocess.run([sys.executable, "-c", script], cwd=root, check=True)
    assert workdir.remove_tree(root)
    assert not root.exists()


@not_root
def test_remove_tree_says_when_something_is_left(tmp_path: Path) -> None:
    parent = tmp_path / "parent"
    root = _tree(parent / "t", {"x.txt": "x"})
    parent.chmod(0o500)  # stands for a directory owned by somebody else
    try:
        assert not workdir.remove_tree(root)
        assert root.exists()
    finally:
        parent.chmod(0o755)


@not_root
def test_a_verifier_cannot_leave_its_copy_behind(tmp_path: Path) -> None:
    src = _tree(
        tmp_path / "src",
        {
            "v.py": (
                "import os\n"
                "os.makedirs('a/b')\nopen('a/b/f', 'w').close()\n"
                "os.chmod('a/b', 0)\nos.chmod('a', 0o500)\nos.chmod('.', 0o500)\n"
            )
        },
    )
    runs = tmp_path / "runs"
    runs.mkdir()
    runner = LocalRunner(allow_unsafe_local=True, tmp_root=runs)
    out = runner.run(RunSpec("python:3.12-slim", (sys.executable, "v.py"), ((src, HERE),), 30))
    assert out.exit_code == 0, out.stderr_tail
    assert list(runs.iterdir()) == []


def test_a_batch_names_the_task_that_cannot_be_copied(tmp_path: Path) -> None:
    _write_task(tmp_path / "suite" / "good")
    bad = _write_task(tmp_path / "suite" / "bad")
    (bad / "tests" / "loop").symlink_to(".")
    with pytest.raises(TaskLoadError, match=r"suite/bad: .*tests: .*cycle"):
        load_tasks(tmp_path / "suite")


def test_the_copy_is_independent_of_the_source(tmp_path: Path) -> None:
    src = _tree(tmp_path / "src", {"a.py": "1\n"})
    dest = _dest(tmp_path)
    build_workdir(((src, HERE),), dest)
    shutil.rmtree(src)
    assert (dest / "a.py").read_text(encoding="utf-8") == "1\n"
