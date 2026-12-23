"""Verifiers that attack the host through a real container. Marked ``docker``."""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

from aethens.adapters import load_task
from aethens.checks import C001GoldSanity, CheckContext
from aethens.models import Budget
from aethens.runner import DockerRunner, Limits, RunSpec
from test_runner_docker import _owned_containers
from test_task_loader import TASK_YAML, make_task

pytestmark = pytest.mark.docker
IMAGE = "python:3.12-slim"
VERIFIER = '["python", "-m", "unittest", "discover", "-s", "tests"]'
not_root = pytest.mark.skipif(os.getuid() == 0, reason="root owns what the container's root makes")


@pytest.fixture
def runner(tmp_path: Path) -> DockerRunner:
    (tmp_path / "runs").mkdir()
    return DockerRunner(tmp_root=tmp_path / "runs")


def _python(tmp_path: Path, code: str, timeout: float = 60.0, **changes: object) -> RunSpec:
    source = tmp_path / "source"
    source.mkdir(exist_ok=True)
    (source / "x.py").write_text(code)
    return RunSpec(
        image=IMAGE,
        command=("python", "x.py"),
        layers=((source, Path(".")),),
        timeout_s=timeout,
        **changes,  # type: ignore[arg-type]
    )


def _nothing_left(tmp_path: Path) -> None:
    assert _owned_containers(tmp_path) == set()
    assert list((tmp_path / "runs").iterdir()) == []


def test_a_verifier_that_fills_the_disk_is_stopped(runner: DockerRunner, tmp_path: Path) -> None:
    code = "f = open('big', 'wb')\nwhile True: f.write(b'x' * 2**20); f.flush()\n"
    started = time.monotonic()
    r = runner.run(_python(tmp_path, code, limits=Limits(work_mb=64)))
    assert r.disk_exceeded
    assert not r.passed
    assert not r.timed_out
    assert time.monotonic() - started < 40
    _nothing_left(tmp_path)


def test_a_verifier_that_makes_too_many_files_is_stopped(
    runner: DockerRunner, tmp_path: Path
) -> None:
    code = "i = 0\nwhile True: open(str(i), 'w').close(); i += 1\n"
    r = runner.run(_python(tmp_path, code, limits=Limits(work_files=2000)))
    assert r.disk_exceeded
    _nothing_left(tmp_path)


@pytest.mark.parametrize(
    "code",
    [
        # shutil.rmtree raises RecursionError for this on Python 3.11 and 3.12, and the full path
        # is longer than the kernel accepts
        "import os\nfor _ in range(3000): os.mkdir('d'); os.chdir('d')\n",
        "import os\nos.makedirs('a/b'); open('a/b/c', 'w').close()\n"
        "os.chmod('a/b', 0); os.chmod('a', 0)\n",
        "import os\nos.symlink('/', 'root'); os.mkfifo('pipe'); os.symlink('x', 'x')\n",
    ],
    ids=["deep", "closed", "links"],
)
def test_what_a_verifier_leaves_behind_is_deleted(
    runner: DockerRunner, tmp_path: Path, code: str
) -> None:
    assert runner.run(_python(tmp_path, code)).passed
    _nothing_left(tmp_path)


@pytest.mark.parametrize("mode", [0o755, 0o744, 0o700])
def test_a_script_of_the_task_keeps_its_execute_permission(
    runner: DockerRunner, tmp_path: Path, mode: int
) -> None:
    """The container's user is somebody else when Aethens runs as root, as in many CI jobs."""
    source = tmp_path / "source"
    source.mkdir()
    (source / "run.sh").write_text("#!/bin/sh\necho ran\n")
    (source / "run.sh").chmod(mode)
    layers = ((source, Path(".")),)
    r = runner.run(RunSpec(image=IMAGE, command=("./run.sh",), layers=layers, timeout_s=60))
    assert (r.exit_code, r.stdout_tail) == (0, "ran\n")


@not_root
def test_a_normal_user_can_delete_what_the_containers_root_created(tmp_path: Path) -> None:
    (tmp_path / "runs").mkdir()
    runner = DockerRunner(tmp_root=tmp_path / "runs", profile="harbor")
    code = (
        "import os\nos.makedirs('cache/v')\nopen('cache/v/f', 'w').write('x')\n"
        "os.chmod('cache/v', 0o700)\nos.remove('x.py')\n"
    )
    r = runner.run(_python(tmp_path, code))
    assert r.passed, r.stderr_tail
    _nothing_left(tmp_path)


def test_a_verifier_may_write_to_its_work_directory_with_the_harbor_profile(tmp_path: Path) -> None:
    """For everyone but root this gold used to fail with "Permission denied": a false C001."""
    script = "python -c 'import sol; assert sol.f() == 1' && echo ok > result.txt"
    text = TASK_YAML.format(id="t1").replace(VERIFIER, json.dumps(["sh", "-c", script]))
    root = make_task(tmp_path / "t1", yaml_text=text)
    ctx = CheckContext(
        DockerRunner(profile="harbor"), seed=0, budget=Budget.SMOKE, profile="harbor"
    )
    assert C001GoldSanity().run(load_task(root), ctx) == []


def test_a_killed_audit_leaves_no_container_and_no_work_directory(tmp_path: Path) -> None:
    tasks, runs = tmp_path / "tasks", tmp_path / "runs"
    runs.mkdir()
    for number in (1, 2):
        text = TASK_YAML.format(id=f"t{number}").replace("timeout_s: 30", "timeout_s: 600")
        root = make_task(tasks / f"t{number}", yaml_text=text.replace(VERIFIER, '["sleep", "600"]'))
        assert load_task(root).timeout_s == 600
    child = subprocess.Popen(
        [sys.executable, "-m", "aethens", "audit", str(tasks), "--jobs", "2", "--no-cache"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        env={**os.environ, "TMPDIR": str(runs)},
    )
    try:
        limit = time.monotonic() + 60
        while len(_owned_containers(tmp_path)) < 2:
            assert time.monotonic() < limit
            time.sleep(0.2)
    finally:
        child.send_signal(signal.SIGKILL)
        child.wait()
    limit = time.monotonic() + 60
    while _owned_containers(tmp_path) or list(runs.glob("aethens-run-*")):
        assert time.monotonic() < limit, "containers or directories were left behind"
        time.sleep(0.2)
