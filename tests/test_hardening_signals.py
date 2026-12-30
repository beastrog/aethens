"""Stop signals: cleanup always finishes, a second signal does not cut it short, nothing is cached.

``docker stop`` and a cancelled CI job send SIGTERM and then SIGKILL about ten seconds later, so
an audit has to be gone by then with its containers and copies removed.
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import textwrap
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import replace
from pathlib import Path

import pytest

from aethens import _signals
from aethens._signals import hold_signals
from aethens.audit import run_audit
from aethens.checks import C001GoldSanity, C002Flakiness, CheckContext
from aethens.errors import RunCancelledError
from aethens.models import Budget, Task
from aethens.runner import DockerRunner, LocalRunner, RunResult, RunSpec
from fakes import FakeRunner, result

REPO = Path(__file__).resolve().parent.parent


class Stop(BaseException):
    pass


@pytest.fixture
def stop_on_term() -> Iterator[list[int]]:
    """SIGTERM raises ``Stop``, like the CLI's handler. Yields the signals that got through."""
    seen: list[int] = []

    def handler(signum: int, _frame: object) -> None:
        seen.append(signum)
        raise Stop

    before = signal.signal(signal.SIGTERM, handler)
    yield seen
    signal.signal(signal.SIGTERM, before)


def _term() -> None:
    os.kill(os.getpid(), signal.SIGTERM)


# --- hold_signals ------------------------------------------------------------------------------


def test_a_held_signal_is_delivered_once_after_the_block(stop_on_term: list[int]) -> None:
    steps: list[str] = []
    with pytest.raises(Stop), hold_signals():
        _term()
        _term()
        steps.append("cleanup finished")
    assert steps == ["cleanup finished"]
    assert stop_on_term == [signal.SIGTERM]


def test_a_repeated_signal_is_dropped_while_an_interrupt_unwinds(stop_on_term: list[int]) -> None:
    steps: list[str] = []
    with pytest.raises(KeyboardInterrupt):
        try:
            raise KeyboardInterrupt
        finally:
            with hold_signals():
                _term()
                steps.append("cleanup finished")
    assert steps == ["cleanup finished"]
    assert stop_on_term == []


def test_a_late_second_signal_gets_through(
    stop_on_term: list[int], monkeypatch: pytest.MonkeyPatch
) -> None:
    """Cleanup can be stuck on a Docker daemon that stopped answering; the user must get out."""
    monkeypatch.setattr(_signals, "HOLD_S", 0.05)
    with pytest.raises(Stop), hold_signals():
        _term()
        time.sleep(0.1)
        _term()
        pytest.fail("the second signal should have ended the block")
    assert stop_on_term == [signal.SIGTERM]


def test_hold_signals_restores_handlers_and_keeps_ignored_signals() -> None:
    before = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        term = signal.getsignal(signal.SIGTERM)
        with hold_signals():
            assert signal.getsignal(signal.SIGHUP) == signal.SIG_IGN  # nohup
            assert signal.getsignal(signal.SIGTERM) != term
        assert signal.getsignal(signal.SIGTERM) == term
    finally:
        signal.signal(signal.SIGHUP, before)


def test_hold_signals_does_nothing_on_another_thread() -> None:
    problems: list[BaseException] = []

    def work() -> None:
        try:
            with hold_signals():
                pass
        except BaseException as exc:
            problems.append(exc)

    thread = threading.Thread(target=work)
    thread.start()
    thread.join()
    assert problems == []


# --- cancelling a run --------------------------------------------------------------------------


def _spec(tmp_path: Path, code: str, **kw: object) -> RunSpec:
    src = tmp_path / "src"
    src.mkdir(exist_ok=True)
    (src / "v.py").write_text(code, encoding="utf-8")
    python = kw.pop("python", sys.executable)
    base = RunSpec("python:3.12-slim", (str(python), "v.py"), ((src, Path(".")),), 60.0)
    return replace(base, **kw)  # type: ignore[arg-type]


def _cancel_when(ready: Callable[[], bool], cancel: threading.Event) -> threading.Thread:
    def wait() -> None:
        deadline = time.monotonic() + 30
        while not ready() and time.monotonic() < deadline:
            time.sleep(0.05)
        cancel.set()

    thread = threading.Thread(target=wait)
    thread.start()
    return thread


def test_a_local_run_stops_soon_after_cancel(tmp_path: Path) -> None:
    runs, started = tmp_path / "runs", tmp_path / "started"
    runs.mkdir()
    cancel = threading.Event()
    waiter = _cancel_when(started.exists, cancel)
    code = f"import time\nopen({str(started)!r}, 'w').close()\ntime.sleep(60)\n"
    began = time.monotonic()
    with pytest.raises(RunCancelledError):
        LocalRunner(allow_unsafe_local=True, tmp_root=runs).run(
            _spec(tmp_path, code, cancel=cancel)
        )
    waiter.join()
    assert time.monotonic() - began < 20
    assert list(runs.iterdir()) == []


def test_a_cancelled_run_does_not_start(tmp_path: Path) -> None:
    cancel = threading.Event()
    cancel.set()
    spec = _spec(tmp_path, "", cancel=cancel)
    for runner in (LocalRunner(allow_unsafe_local=True), DockerRunner("/nonexistent/docker")):
        with pytest.raises(RunCancelledError):
            runner.run(spec)


# --- the audit ---------------------------------------------------------------------------------


def _tasks(tmp_path: Path, count: int) -> list[Task]:
    from aethens.adapters import load_tasks

    for n in range(count):
        root = tmp_path / "suite" / f"t{n}"
        for sub in ("starter", "gold", "tests"):
            (root / sub).mkdir(parents=True)
        (root / "statement.md").write_text("do it\n")
        (root / "task.yaml").write_text(
            f"schema: aethens-task/v1\nid: t{n}\nlanguage: python\nstatement: statement.md\n"
            "starter: starter\ntests: tests\ngold: gold\nverifier: [python, -c, '1']\n"
        )
    return list(load_tasks(tmp_path / "suite"))


@pytest.mark.parametrize("jobs", [1, 3])
def test_an_interrupt_starts_no_further_run(
    tmp_path: Path, stop_on_term: list[int], jobs: int
) -> None:
    """With ``--jobs`` the audit used to finish every check of the tasks in flight first."""
    started: list[str] = []
    main = threading.main_thread()

    def decide(spec: RunSpec, index: int) -> RunResult:
        started.append(threading.current_thread().name)
        if index == 0:
            _term()
        if threading.current_thread() is not main:
            assert spec.cancel is not None and spec.cancel.wait(10), "no cancel for this run"
            raise RunCancelledError("stopped")
        return result(0)

    with pytest.raises(Stop):
        run_audit(
            _tasks(tmp_path, 6),
            [C001GoldSanity(), C002Flakiness()],
            CheckContext(FakeRunner(decide), seed=0, budget=Budget.SMOKE),
            jobs=jobs,
        )
    assert len(started) <= jobs


def test_an_ordinary_error_lets_running_tasks_finish(tmp_path: Path) -> None:
    """Only an interrupt cancels: the tasks in flight may still be cached after an error."""
    cancelled: list[bool] = []
    both_running, failed = threading.Barrier(2, timeout=10), threading.Event()

    def decide(spec: RunSpec, _index: int) -> RunResult:
        if spec.layers[0][0].parent.name == "t0":
            both_running.wait()
            failed.set()
            raise OSError("no space left on device")
        if not cancelled:
            both_running.wait()
        failed.wait(10)
        time.sleep(0.2)
        assert spec.cancel is not None
        cancelled.append(spec.cancel.is_set())
        return result(0)

    with pytest.raises(OSError, match="no space"):
        run_audit(
            _tasks(tmp_path, 2),
            [C001GoldSanity()],
            CheckContext(FakeRunner(decide), seed=0, budget=Budget.SMOKE),
            jobs=2,
        )
    assert cancelled and not any(cancelled)


# --- the command -------------------------------------------------------------------------------

SLEEPER = """\
import os, pathlib, sys, time
# Parallel processes can read the same clock value; each process needs its own marker.
pathlib.Path(sys.argv[1], f"started-{os.getpid()}-{time.monotonic_ns()}").touch()
time.sleep(120)
"""


def _suite(tmp_path: Path, verifier: list[str], count: int) -> Path:
    for n in range(count):
        root = tmp_path / "suite" / f"t{n}"
        for sub in ("starter", "gold", "tests"):
            (root / sub).mkdir(parents=True)
        (root / "statement.md").write_text("do it\n")
        (root / "tests" / "sleeper.py").write_text(SLEEPER)
        (root / "task.yaml").write_text(
            f"schema: aethens-task/v1\nid: t{n}\nlanguage: python\nstatement: statement.md\n"
            f"starter: starter\ntests: tests\ngold: gold\nverifier: {verifier!r}\ntimeout_s: 300\n"
        )
    return tmp_path / "suite"


def _audit(suite: Path, temp: Path, *extra: str) -> subprocess.Popen[str]:
    temp.mkdir()
    return subprocess.Popen(
        [sys.executable, "-m", "aethens", "audit", str(suite), "--no-cache", *extra],
        cwd=REPO,
        env={**os.environ, "TMPDIR": str(temp)},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )


def _wait_for(count: Callable[[], int], wanted: int, proc: subprocess.Popen[str]) -> None:
    deadline = time.monotonic() + 60
    while count() < wanted:
        assert proc.poll() is None, proc.communicate()[1]
        assert time.monotonic() < deadline, f"only {count()} of {wanted} runs started"
        time.sleep(0.1)


@pytest.mark.parametrize("jobs", [1, 4])
@pytest.mark.parametrize(
    "signals",
    [
        [signal.SIGTERM],
        [signal.SIGHUP],
        [signal.SIGINT, signal.SIGTERM],
        [signal.SIGINT, signal.SIGINT, signal.SIGINT],
    ],
    ids=lambda s: "+".join(x.name for x in s),
)
def test_a_stopped_local_audit_leaves_nothing_behind(
    tmp_path: Path, jobs: int, signals: list[signal.Signals]
) -> None:
    marks = tmp_path / "marks"
    marks.mkdir()
    suite = _suite(tmp_path, [sys.executable, "tests/sleeper.py", str(marks)], jobs)
    temp = tmp_path / "temp"
    proc = _audit(suite, temp, "--unsafe-local", "--jobs", str(jobs))
    try:
        _wait_for(lambda: len(list(marks.iterdir())), jobs, proc)
        for signum in signals:
            proc.send_signal(signum)
            time.sleep(0.05)
        _out, err = proc.communicate(timeout=10)
        assert proc.returncode == 2, err
        assert "Traceback" not in err
        assert list(temp.iterdir()) == []
        assert len(list(marks.iterdir())) == jobs, "a run started after the signal"
    finally:
        # A failed assertion must not leave the audit and its sleepers running.
        if proc.poll() is None:
            proc.send_signal(signal.SIGTERM)
            try:
                proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.communicate()
        for stream in (proc.stdout, proc.stderr):
            if stream is not None:
                stream.close()


def test_an_ignored_sighup_stays_ignored() -> None:
    """``nohup aethens audit ...`` has to survive the terminal going away."""
    script = textwrap.dedent(
        """
        import importlib, os, signal
        cli = importlib.import_module("aethens.cli.main")
        signal.signal(signal.SIGHUP, signal.SIG_IGN)
        def body(_argv):
            os.kill(os.getpid(), signal.SIGHUP)
            return 0
        cli._main = body
        raise SystemExit(cli.main([]))
        """
    )
    ran = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, timeout=60)
    assert ran.returncode == 0, ran.stderr


# A daemon that takes a second to create the container, whatever happens to its client.
SLOW_DOCKER = """\
#!/bin/bash
container="$(dirname "$0")/container"
case $1 in
  version) echo 29; exit ;;
  run) (sleep 1; touch "$container") >/dev/null 2>&1 & kill -TERM $PPID; exec sleep 60 ;;
  inspect) [ -e "$container" ] && echo '{"Status": "running"}' && exit ;;
  rm) rm "$container" 2>/dev/null && exit ;;
esac
echo "No such container" >&2
exit 1
"""


def test_a_container_that_is_still_being_created_is_removed(
    tmp_path: Path, stop_on_term: list[int]
) -> None:
    """The signal was raised where nothing ended the docker CLI, and there was no container yet."""
    docker = tmp_path / "docker"
    docker.write_text(SLOW_DOCKER)
    docker.chmod(0o755)
    runs = tmp_path / "runs"
    runs.mkdir()
    with pytest.raises(Stop):
        DockerRunner(str(docker), tmp_root=runs).run(_spec(tmp_path, ""))
    time.sleep(1.5)
    assert not (tmp_path / "container").exists()
    assert list(runs.iterdir()) == []


# --- with Docker -------------------------------------------------------------------------------


def _containers(suite_env: Path) -> set[str]:
    """Ids of the containers whose copy lives below ``suite_env`` (other tests may run too)."""
    ids = subprocess.run(
        ["docker", "ps", "-aq", "--filter", "label=aethens.run=1"], capture_output=True, text=True
    ).stdout.split()
    if not ids:
        return set()
    listing = subprocess.run(
        ["docker", "inspect", "--format", "{{.Id}} {{json .Mounts}} {{.State.Status}}", *ids],
        capture_output=True,
        text=True,
    ).stdout
    return {line.split()[0] for line in listing.splitlines() if str(suite_env) in line}


@pytest.mark.docker
@pytest.mark.parametrize("jobs", [1, 4])
@pytest.mark.parametrize(
    "signals",
    [[signal.SIGTERM], [signal.SIGHUP], [signal.SIGINT, signal.SIGINT, signal.SIGTERM]],
    ids=lambda s: "+".join(x.name for x in s),
)
def test_a_stopped_docker_audit_leaves_nothing_behind(
    tmp_path: Path, jobs: int, signals: list[signal.Signals]
) -> None:
    """Four tasks took 97 s to stop. A SIGKILL after ten left 4 containers and 4 copies."""
    suite = _suite(tmp_path, ["python", "-c", "import time; time.sleep(120)"], jobs)
    temp = tmp_path / "temp"
    proc = _audit(suite, temp, "--jobs", str(jobs))
    _wait_for(lambda: len(_containers(temp)), jobs, proc)
    for signum in signals:
        proc.send_signal(signum)
        time.sleep(0.05)
    try:
        _out, err = proc.communicate(timeout=30)
    finally:
        proc.kill()
    assert proc.returncode == 2, err
    assert _containers(temp) == set()
    assert list(temp.iterdir()) == []
    assert "removal of all" in err


@pytest.mark.docker
def test_a_signal_while_the_docker_cli_starts_does_not_lose_the_container(
    tmp_path: Path, stop_on_term: list[int]
) -> None:
    """Raised between fork and assignment, it left a docker CLI that nobody waited for."""
    docker = tmp_path / "docker"
    docker.write_text(
        '#!/bin/bash\nif [ "$1" = run ]; then kill -TERM $PPID; fi\nexec docker "$@"\n'
    )
    docker.chmod(0o755)
    runs = tmp_path / "runs"
    runs.mkdir()
    runner = DockerRunner(str(docker), tmp_root=runs)
    with pytest.raises(Stop):
        runner.run(_spec(tmp_path, "import time\ntime.sleep(60)\n", python="python"))
    time.sleep(3)  # long enough for a stray docker CLI to create its container
    assert _containers(runs) == set()
    assert list(runs.iterdir()) == []
