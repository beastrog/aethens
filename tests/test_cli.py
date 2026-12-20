"""CLI behaviour: formats, fail-on and exit codes 0/1/2/3 (B6)."""

from __future__ import annotations

import importlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent


def aethens(*args: str) -> subprocess.CompletedProcess[str]:
    # Default cache is on. These tests check a real execution, so they opt out unless the
    # caller already chose a cache directory or passed --no-cache (a cache hit would not re-run).
    argv = list(args)
    if (
        argv
        and argv[0] == "audit"
        and "--help" not in argv
        and "-h" not in argv
        and "--no-cache" not in argv
        and "--cache-dir" not in argv
    ):
        argv.append("--no-cache")
    return subprocess.run(
        [sys.executable, "-m", "aethens", *argv],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=600,
    )


def test_tool_error_exit_2() -> None:
    r = aethens("audit", "does/not/exist")
    assert r.returncode == 2
    assert "MissingFileError" in r.stderr
    assert r.stdout == ""


def test_bad_task_exit_2(tmp_path: Path) -> None:
    (tmp_path / "task.yaml").write_text("schema: nope\n")
    r = aethens("audit", str(tmp_path))
    assert r.returncode == 2 and "SchemaError" in r.stderr


def test_docker_unavailable_exit_2(tmp_path: Path) -> None:
    r = subprocess.run(
        [sys.executable, "-m", "aethens", "audit", "examples/add-two"],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=120,
        env={"PATH": str(tmp_path)},  # no docker binary on PATH
    )
    assert r.returncode == 2 and "DockerUnavailableError" in r.stderr


def test_unsafe_local_warns_loudly() -> None:
    r = aethens(
        "audit", "examples/add-two", "--unsafe-local", "--check", "C001", "--budget", "smoke"
    )
    assert "WARNING" in r.stderr and "without container isolation" in r.stderr
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["findings"] == []
    assert all("--unsafe-local" in f["repro"] for f in data["findings"])


@pytest.mark.docker
def test_clean_task_exit_0_json() -> None:
    r = aethens(
        "audit", "examples/add-two", "--budget", "smoke", "--check", "C001", "--check", "C003"
    )
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["schema"] == "aethens-report/v2" and data["checks_run"] == ["C001", "C003"]


@pytest.mark.docker
def test_findings_exit_1_and_markdown() -> None:
    r = aethens(
        "audit", "bench/tasks/brokengold-offbyone", "--check", "C001", "--format", "markdown"
    )
    assert r.returncode == 1
    assert r.stdout.startswith("## Aethens report")
    assert "Gold solution fails the verifier" in r.stdout


@pytest.mark.docker
def test_fail_on_threshold() -> None:
    # weak-llm only has a warning (llm-unreviewed label) from C003.
    r = aethens("audit", "bench/tasks/weak-llm", "--check", "C003")
    assert r.returncode == 0
    r = aethens("audit", "bench/tasks/weak-llm", "--check", "C003", "--fail-on", "warning")
    assert r.returncode == 1


@pytest.mark.docker
def test_output_file(tmp_path: Path) -> None:
    out = tmp_path / "report.md"
    r = aethens(
        "audit", "examples/add-two", "--check", "C001", "--format", "markdown", "--output", str(out)
    )
    assert r.returncode == 0 and r.stdout == ""
    assert out.read_text().startswith("## Aethens report")


@pytest.mark.docker
def test_gold_timeout_exit_3() -> None:
    r = aethens("audit", "tests/fixtures/hung-gold", "--check", "C001")
    assert r.returncode == 3, r.stderr
    data = json.loads(r.stdout)
    assert data["findings"][0]["evidence"]["timed_out"] is True


@pytest.mark.docker
def test_every_finding_in_a_sample_report_reproduces() -> None:
    import shlex

    r = aethens("audit", "bench/tasks/weak-sign", "--budget", "smoke", "--seed", "4")
    assert r.returncode == 1, r.stderr
    findings = json.loads(r.stdout)["findings"]
    assert {f["check_id"] for f in findings} >= {"C003", "C004"}
    for f in findings:
        argv = shlex.split(f["repro"])
        assert argv[:2] == ["aethens", "audit"]
        again = aethens(*argv[1:])
        match = [g for g in json.loads(again.stdout)["findings"] if g["id"] == f["id"]]
        assert len(match) == 1, f["repro"]
        assert match[0]["evidence"]["exit_codes"] == f["evidence"]["exit_codes"]


def test_audit_help_lists_jobs_and_cache() -> None:
    r = aethens("audit", "--help")
    assert r.returncode == 0
    for flag in ("--jobs", "--no-cache", "--cache-dir", "--summary-out"):
        assert flag in r.stdout


def test_jobs_must_be_at_least_one() -> None:
    r = aethens(
        "audit",
        "examples/add-two",
        "--unsafe-local",
        "--check",
        "C001",
        "--budget",
        "smoke",
        "--jobs",
        "0",
    )
    assert r.returncode == 2
    assert "AuditConfigError" in r.stderr
    assert "from cache" not in r.stderr


def test_no_cache_and_cache_dir_are_mutually_exclusive(tmp_path: Path) -> None:
    r = aethens(
        "audit", "examples/add-two", "--no-cache", "--cache-dir", str(tmp_path), "--unsafe-local"
    )
    assert r.returncode == 2
    assert "not allowed with" in r.stderr


def test_jobs_keeps_task_order(tmp_path: Path) -> None:
    r = aethens(
        "audit",
        "examples",
        "--unsafe-local",
        "--check",
        "C001",
        "--budget",
        "smoke",
        "--jobs",
        "2",
        "--cache-dir",
        str(tmp_path / "cache"),
        "--summary-out",
        str(tmp_path / "summary"),
    )
    assert r.returncode == 0, r.stderr
    data = json.loads(r.stdout)
    assert data["schema"] == "aethens-report/v2"
    assert data["task_ids"] == ["add-two", "word-format"]
    assert "2 tasks (0 from cache, 2 ran) jobs=2" in r.stderr


def test_second_run_reuses_a_finished_task(tmp_path: Path) -> None:
    cache = tmp_path / "cache"
    args = (
        "audit",
        "tests/fixtures/hung-gold",
        "--check",
        "C001",
        "--unsafe-local",
        "--cache-dir",
        str(cache),
    )
    started = time.perf_counter()
    first = aethens(*args)
    first_s = time.perf_counter() - started
    assert first.returncode == 3, first.stderr
    assert "1 task (0 from cache, 1 ran)" in first.stderr
    started = time.perf_counter()
    second = aethens(*args)
    second_s = time.perf_counter() - started
    assert second.returncode == 3, second.stderr
    assert "1 task (1 from cache, 0 ran)" in second.stderr
    # The fixture's verifier sleeps until timeout_s (2). A hit must not do that again.
    assert first_s > 1.5
    assert second_s < 1.0
    left, right = json.loads(first.stdout), json.loads(second.stdout)
    for key in ("started_at", "duration_s"):
        left.pop(key)
        right.pop(key)
    assert left == right


def test_sigint_during_parallel_audit_does_not_cache_inflight_tasks(tmp_path: Path) -> None:
    import os
    import shutil
    import signal

    suite = tmp_path / "suite"
    for name in ("slow-a", "slow-b"):
        root = suite / name
        shutil.copytree(REPO / "tests" / "fixtures" / "plain-add", root)
        yaml_path = root / "task.yaml"
        text = yaml_path.read_text(encoding="utf-8")
        text = text.replace("id: plain-add", f"id: {name}")
        text = text.replace("timeout_s: 30", "timeout_s: 2")
        yaml_path.write_text(text, encoding="utf-8")
        (root / "tests" / "test_add.py").write_text(
            "import time\nimport unittest\n\n"
            "class T(unittest.TestCase):\n"
            "    def test_sleep(self) -> None:\n"
            "        time.sleep(30)\n",
            encoding="utf-8",
        )
    cache = tmp_path / "cache"
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "aethens",
            "audit",
            str(suite),
            "--unsafe-local",
            "--check",
            "C001",
            "--budget",
            "smoke",
            "--jobs",
            "2",
            "--cache-dir",
            str(cache),
        ],
        cwd=REPO,
        start_new_session=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    time.sleep(0.8)
    os.killpg(proc.pid, signal.SIGINT)
    try:
        _out, err = proc.communicate(timeout=20)
    finally:
        if proc.poll() is None:
            os.killpg(proc.pid, signal.SIGKILL)
            proc.wait(timeout=10)
    assert proc.returncode != 0, err
    blobs = [path.read_text(encoding="utf-8") for path in cache.rglob("*.json")]
    assert blobs == []
    assert all("KeyboardInterrupt" not in blob for blob in blobs)


# --- hardening review 2026-11-27 -----------------------------------------------------------------


def test_unexpected_internal_error_is_exit_2_not_1(monkeypatch: pytest.MonkeyPatch) -> None:
    # An uncaught exception made Python exit 1, which CI reads as "findings": a crash must be a
    # tool error (2).
    cli = importlib.import_module("aethens.cli.main")

    def boom(*_a: object, **_k: object) -> object:
        raise RuntimeError("injected internal failure")

    monkeypatch.setattr(cli, "run_audit", boom)
    monkeypatch.setattr(cli.DockerRunner, "ensure_available", lambda self: None)
    assert cli.main(["audit", "examples/add-two", "--check", "C001"]) == 2


def test_unwritable_output_is_exit_2(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cli = importlib.import_module("aethens.cli.main")
    from aethens.models import Budget, Report

    empty = Report(
        tool_version="x",
        task_ids=("t",),
        checks_run=("C001",),
        budget=Budget.SMOKE,
        seed=0,
        findings=(),
        coverage=(),
        started_at="2026-01-01T00:00:00+00:00",
        duration_s=0.0,
    )
    monkeypatch.setattr(cli, "run_audit", lambda *_a, **_k: empty)
    monkeypatch.setattr(cli.DockerRunner, "ensure_available", lambda self: None)
    out = tmp_path / "missing-dir" / "report.json"
    assert cli.main(["audit", "examples/add-two", "--output", str(out)]) == 2


def _aethens_containers() -> set[str]:
    """IDs of containers with label aethens.run currently on the daemon."""
    out = subprocess.run(
        ["docker", "ps", "-aq", "--filter", "label=aethens.run"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    return set(out.split())


def _owned_containers(tmp_root: Path) -> set[str]:
    """aethens.run containers that bind-mount a path under this test's tmp_root.

    Same approach as tests/test_runner_docker.py (PR #17). The CLI constructs
    DockerRunner() with no tmp_root, so workdirs are created via tempfile and
    honour TMPDIR. Pointing the CLI subprocess at this test's directory means
    only containers this run started are in scope, even when other aethens.run
    containers come and go on a shared daemon. Leftovers are still a failure:
    a bind mount under tmp_root is enough, including after the workdir itself
    has been deleted.
    """
    root = tmp_root.resolve()
    owned: set[str] = set()
    for cid in _aethens_containers():
        r = subprocess.run(
            ["docker", "inspect", "--format", "{{range .Mounts}}{{.Source}}\n{{end}}", cid],
            capture_output=True,
            text=True,
            check=False,
        )
        if r.returncode != 0:
            continue  # already gone
        for src in r.stdout.splitlines():
            if not src:
                continue
            path = Path(src).resolve()
            if path == root or path.is_relative_to(root):
                owned.add(cid)
                break
    return owned


@pytest.mark.docker
def test_sigterm_removes_running_containers(tmp_path: Path) -> None:
    import os
    import shutil
    import signal
    import time

    # Only this audit's containers count. DockerRunner() uses tempfile.mkdtemp, which
    # honours TMPDIR, so a container is ours when its /work bind mount is under that
    # directory. Other aethens.run containers on a shared daemon are ignored.
    task = tmp_path / "hung"
    shutil.copytree(REPO / "tests" / "fixtures" / "hung-gold", task)
    runs = tmp_path / "runs"
    runs.mkdir()
    proc = subprocess.Popen(
        [sys.executable, "-m", "aethens", "audit", str(task), "--check", "C001"],
        cwd=REPO,
        env={**os.environ, "TMPDIR": str(runs.resolve())},
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    started: set[str] = set()
    try:
        deadline = time.monotonic() + 60
        while not started and time.monotonic() < deadline:
            if proc.poll() is not None:
                _out, err = proc.communicate()
                raise AssertionError(
                    f"the audit exited before starting a container (code {proc.returncode}): {err}"
                )
            started = _owned_containers(runs)
            if not started:
                time.sleep(0.2)
        assert started, "the audit never started a container"
        os.kill(proc.pid, signal.SIGTERM)
        _out, err = proc.communicate(timeout=90)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert proc.returncode == 2, err
    assert "terminated" in err.lower()
    assert re.search(r"cleanup ran: removal of all [1-9][0-9]* container\(s\) confirmed", err), err
    leftover = _owned_containers(runs)
    assert leftover == set(), leftover
    # IDs we saw this run must be gone even if their workdir was deleted first.
    assert _aethens_containers() & started == set()


_SLEEPING_AUDIT = """
import importlib, time
cli = importlib.import_module("aethens.cli.main")
def stall(*_a, **_k):
    print("ready", flush=True)
    time.sleep(60)
cli.load_tasks = stall
raise SystemExit(cli.main(["audit", "examples/add-two"]))
"""


def test_sigterm_before_any_container_is_exit_2_without_cleanup_claim() -> None:
    import os
    import signal

    proc = subprocess.Popen(
        [sys.executable, "-c", _SLEEPING_AUDIT],
        cwd=REPO,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert proc.stdout is not None and proc.stdout.readline().strip() == "ready"
        os.kill(proc.pid, signal.SIGTERM)
        _out, err = proc.communicate(timeout=30)
    finally:
        if proc.poll() is None:
            proc.kill()
    assert proc.returncode == 2, err
    assert "terminated by signal" in err
    assert "no container had been started" in err
    assert "removed" not in err and "Traceback" not in err


def test_ctrl_c_is_exit_2(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    # README and the CLI docstring: interruptions are tool errors (2), never "findings" (1).
    cli = importlib.import_module("aethens.cli.main")

    def interrupted(*_a: object, **_k: object) -> object:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "run_audit", interrupted)
    monkeypatch.setattr(cli.DockerRunner, "ensure_available", lambda self: None)
    assert cli.main(["audit", "examples/add-two", "--check", "C001"]) == 2
    err = capsys.readouterr().err
    assert "interrupted (Ctrl-C); no container had been started" in err
    assert "Traceback" not in err


def test_interruption_message_names_unconfirmed_containers(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    cli = importlib.import_module("aethens.cli.main")
    from aethens.runner.docker import LEDGER

    def interrupted(*_a: object, **_k: object) -> object:
        LEDGER.started += 2
        LEDGER.unconfirmed.add("aethens-0123456789abcdef")  # removal failed or was cut short
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "run_audit", interrupted)
    monkeypatch.setattr(cli.DockerRunner, "ensure_available", lambda self: None)
    assert cli.main(["audit", "examples/add-two", "--check", "C001"]) == 2
    err = capsys.readouterr().err
    assert "removal of 1 container(s) was not confirmed: aethens-0123456789abcdef" in err
    assert "cleanup ran" not in err
