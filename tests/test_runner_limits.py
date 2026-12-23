"""What stops a run that fills the disk, and what cleans up when Aethens itself is killed.

The docker CLI is a small script here that logs its calls. The same with a real container is in
``test_runner_hostile_docker.py``.
"""

from __future__ import annotations

import errno
import io
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable
from pathlib import Path
from types import SimpleNamespace

import pytest

from aethens.checks.base import describe
from aethens.runner import DockerRunner, Limits, RunSpec, disk
from aethens.runner.docker import LEDGER, _has_directories_of_others
from aethens.runner.reaper import main as reaper_main
from aethens.runner.workdir import remove_tree

# ``run`` stands in for the container: it writes $FAKE_MIB to /work and then sleeps.
FAKE_DOCKER = """#!/usr/bin/env python3
import json, os, sys, time
args, here = sys.argv[1:], os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "calls"), "a") as log:
    log.write(json.dumps(args) + "\\n")
if args[0] == "version":
    print("29")
elif args[0] == "run":
    with open(os.path.join(here, "pid"), "w") as fh:
        fh.write(str(os.getpid()))
    mount = args[args.index("--mount") + 1]
    work = mount.split("src=")[1].split(",dst=")[0]
    with open(os.path.join(work, "big"), "wb") as fh:
        fh.write(b"x" * int(os.environ.get("FAKE_MIB", "0")) * 2**20)
    time.sleep(float(os.environ.get("FAKE_RUN_SECONDS", "0")))
elif args[0] == "inspect":
    print('{"Status": "exited", "ExitCode": 0, "StartedAt": "2026-01-01T00:00:00Z"}'
          if os.environ.get("FAKE_RUN_SECONDS", "0") == "0" else
          '{"Status": "running", "StartedAt": "2026-01-01T00:00:00Z"}')
elif args[0] == "kill":
    with open(os.path.join(here, "pid")) as fh:
        os.kill(int(fh.read()), 9)
"""


@pytest.fixture
def docker(tmp_path: Path) -> Path:
    LEDGER.reset()
    (tmp_path / "fake").mkdir()
    path = tmp_path / "fake" / "docker"
    path.write_text(FAKE_DOCKER)
    path.chmod(0o755)
    return path


def _calls(docker: Path) -> list[list[str]]:
    log = docker.parent / "calls"
    return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []


def _spec(**changes: object) -> RunSpec:
    values = {"image": "x", "command": ("true",), "layers": (), "timeout_s": 60.0, **changes}
    return RunSpec(**values)  # type: ignore[arg-type]


def _option(argv: list[str], name: str) -> str:
    return argv[argv.index(name) + 1]


def _until(condition: Callable[[], object], seconds: float = 20.0) -> None:
    limit = time.monotonic() + seconds
    while not condition():
        assert time.monotonic() < limit, "did not happen in time"
        time.sleep(0.05)


# --- disk --------------------------------------------------------------------------------------


def test_a_run_that_writes_too_much_is_stopped_and_is_not_a_pass(
    tmp_path: Path, docker: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("FAKE_MIB", "40")
    monkeypatch.setenv("FAKE_RUN_SECONDS", "300")
    runner = DockerRunner(docker_bin=str(docker), tmp_root=tmp_path / "fake")
    started = time.monotonic()
    result = runner.run(_spec(timeout_s=200.0, limits=Limits(work_mb=4)))
    assert time.monotonic() - started < 30
    assert result.disk_exceeded and not result.passed and not result.timed_out
    assert "wrote too much" in describe(result)
    assert not list((tmp_path / "fake").glob("aethens-run-*"))


def test_usage_counts_blocks_and_entries_and_stops_early(tmp_path: Path) -> None:
    (tmp_path / "d").mkdir()
    (tmp_path / "d" / "f").write_bytes(b"x" * 100_000)
    with open(tmp_path / "sparse", "wb") as fh:
        fh.truncate(10**12)  # claims a terabyte and occupies nothing
    (tmp_path / "loop").symlink_to(".")
    size, entries = disk.usage(tmp_path, 10**9, 100)
    assert 100_000 <= size < 1_000_000
    assert entries == 4
    assert disk.usage(tmp_path, 10**9, 2)[1] == 3


@pytest.mark.parametrize(
    ("error", "counted"),
    [
        (errno.EACCES, 1001),
        (errno.ENAMETOOLONG, 1001),
        (errno.ENOENT, 0),  # removed while we look
        (errno.ENOTDIR, 0),
    ],
)
def test_a_directory_that_hides_its_files_counts_as_full(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: int, counted: int
) -> None:
    def scandir(_path: str) -> None:
        raise OSError(error, os.strerror(error))

    monkeypatch.setattr("aethens.runner.disk.os.scandir", scandir)
    assert disk.usage(tmp_path, 1000, 100) == (counted, 0)


def test_files_below_a_path_that_is_too_long_count_as_full(tmp_path: Path) -> None:
    here = os.open(tmp_path, os.O_RDONLY)
    for _ in range(2200):  # two characters each; a path has at most 4096
        os.mkdir("d", dir_fd=here)
        below = os.open("d", os.O_RDONLY, dir_fd=here)
        os.close(here)
        here = below
    os.close(here)
    try:
        assert disk.usage(tmp_path, 10**9, 10**6)[0] == 10**9 + 1
    finally:
        assert remove_tree(tmp_path / "d")


def _filesystem(free_mib: int, files: int = 10**6) -> SimpleNamespace:
    return SimpleNamespace(f_bavail=free_mib * 256, f_frsize=4096, f_favail=files)


@pytest.mark.parametrize(
    ("before", "after", "written_mib", "exceeded"),
    [
        (_filesystem(50_000), _filesystem(50_000), 0, False),
        (_filesystem(50_000), _filesystem(49_900), 5, True),  # over the limit of 4 MiB
        (_filesystem(50_000), _filesystem(49_900), 1, False),  # something else filled the disk
        (_filesystem(1500), _filesystem(900), 0, True),  # nearly full, and shrinking
        (_filesystem(900), _filesystem(900), 0, False),  # was nearly full before the run
    ],
)
def test_the_disk_guard_stops_the_run_that_fills_the_disk(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    before: SimpleNamespace,
    after: SimpleNamespace,
    written_mib: int,
    exceeded: bool,
) -> None:
    answers = iter([before, after])
    monkeypatch.setattr("aethens.runner.disk.os.statvfs", lambda _path: next(answers))
    guard = disk.DiskGuard(tmp_path, Limits(work_mb=4))
    (tmp_path / "f").write_bytes(b"x" * written_mib * 1024 * 1024)
    assert guard.exceeded() is exceeded


# --- cleaning up for a process that was killed --------------------------------------------------


def test_a_killed_process_leaves_no_container_and_no_directory(
    tmp_path: Path, docker: Path
) -> None:
    program = (
        "import sys\nfrom pathlib import Path\nfrom aethens.runner import DockerRunner, RunSpec\n"
        "DockerRunner(docker_bin=sys.argv[1], tmp_root=Path(sys.argv[2]))"
        ".run(RunSpec(image='x', command=('true',), layers=(), timeout_s=300.0))\n"
    )
    child = subprocess.Popen(
        [sys.executable, "-c", program, str(docker), str(tmp_path)],
        env={**os.environ, "FAKE_RUN_SECONDS": "300"},
    )
    container = docker.parent / "pid"
    try:
        _until(container.exists)
        name = _option(next(c for c in _calls(docker) if c[0] == "run"), "--name")
        assert list(tmp_path.glob("aethens-run-*"))
    finally:
        child.send_signal(signal.SIGKILL)  # no handler and no finally block runs
        child.wait()
    try:
        _until(lambda: ["rm", "-f", "-v", name] in _calls(docker))
        _until(lambda: not list(tmp_path.glob("aethens-run-*")))
    finally:
        os.kill(int(container.read_text()), signal.SIGKILL)


def test_the_reaper_forgets_what_was_released(
    tmp_path: Path, docker: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("a", "b"):
        (tmp_path / name).mkdir()
    lines = [["+", "one", str(tmp_path / "a")], ["+", "two", str(tmp_path / "b")], ["-", "one"]]
    text = b"".join(json.dumps(line).encode() + b"\n" for line in lines)
    monkeypatch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(text)))
    monkeypatch.setattr("aethens.runner.reaper.LATE_S", 0)
    handlers = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)}
    try:
        assert reaper_main([str(docker)]) == 0
    finally:
        for signum, handler in handlers.items():
            signal.signal(signum, handler)
    # Twice: a docker CLI that outlived Aethens may create the container a moment later.
    assert _calls(docker) == [["rm", "-f", "-v", "two"]] * 2
    assert (tmp_path / "a").exists()
    assert not (tmp_path / "b").exists()


# --- a normal user and the root of the container ------------------------------------------------


def test_the_containers_root_can_write_and_its_directories_can_be_deleted(
    tmp_path: Path, docker: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Root without capabilities may not write to files of another user, so with --profile harbor a
    # sound verifier failed for everyone but root. What it leaves needs a second container.
    source = tmp_path / "source"
    (source / "pkg").mkdir(parents=True)
    (source / "pkg" / "a.sh").touch()
    (source / "pkg" / "a.sh").chmod(0o744)
    modes: dict[str, int] = {}
    build_argv = DockerRunner.build_argv

    def look(self: DockerRunner, spec: RunSpec, workdir: Path, name: str) -> list[str]:
        if not modes:
            modes.update({p.name: p.stat().st_mode & 0o777 for p in workdir.rglob("*")})
            modes["parent"] = workdir.parent.stat().st_mode & 0o777
        return build_argv(self, spec, workdir, name)

    monkeypatch.setattr(DockerRunner, "build_argv", look)
    (tmp_path / "runs").mkdir()
    monkeypatch.setattr("aethens.runner.docker.os.getuid", lambda: 54321)
    monkeypatch.setattr("aethens.runner.docker.os.getgid", lambda: 54321)
    runner = DockerRunner(docker_bin=str(docker), tmp_root=tmp_path / "runs", profile="harbor")
    runner.run(_spec(layers=((source, Path(".")),), command=("bash", "test.sh")))
    assert modes == {"pkg": 0o777, "a.sh": 0o777, "parent": 0o700}
    first, second = (call for call in _calls(docker) if call[0] == "run")
    names = [_option(call, "--name") for call in (first, second)]
    assert second[-4:] == ["chmod", "-R", "a+rwX", "/work"]
    # The second container has the same image and flags, and is removed like the first.
    first[first.index("--name") + 1] = names[1]
    assert second[:-4] == first[:-2]
    removed = [call[-1] for call in _calls(docker) if call[0] == "rm"]
    assert removed == names


@pytest.mark.parametrize("error", [RecursionError(), OSError(errno.ENAMETOOLONG, "too long")])
def test_a_tree_too_deep_to_look_at_is_no_crash(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, error: Exception
) -> None:
    """``os.walk`` recurses on Python 3.11, and a verifier can nest directories without end."""

    def walk(_top: Path) -> None:
        raise error

    monkeypatch.setattr("aethens.runner.docker.os.getuid", lambda: 54321)
    assert _has_directories_of_others(tmp_path) is False
    monkeypatch.setattr("aethens.runner.docker.os.walk", walk)
    assert _has_directories_of_others(tmp_path) is True


def test_the_users_own_container_needs_no_second_one(
    tmp_path: Path, docker: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("aethens.runner.docker.os.getuid", lambda: 54321)
    monkeypatch.setattr("aethens.runner.docker.os.getgid", lambda: 54321)
    (tmp_path / "source" / "pkg").mkdir(parents=True)
    layers = ((tmp_path / "source", Path(".")),)
    DockerRunner(docker_bin=str(docker), tmp_root=tmp_path / "fake").run(_spec(layers=layers))
    assert [call[0] for call in _calls(docker)].count("run") == 1
