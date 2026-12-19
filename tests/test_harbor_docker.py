"""Harbor profile against a real daemon. Default sandbox tests stay in test_runner_docker.py."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from aethens.runner import DockerRunner, RunSpec

pytestmark = pytest.mark.docker

REPO = Path(__file__).resolve().parent.parent
FIXTURE = REPO / "tests" / "fixtures" / "issue-107-decoy"


def _spec(tmp_path: Path, code: str) -> RunSpec:
    src = tmp_path / "src"
    src.mkdir(exist_ok=True)
    (src / "probe.py").write_text(code, encoding="utf-8")
    return RunSpec(
        image="python:3.12-slim",
        command=("python", "probe.py"),
        layers=((src, Path(".")),),
        timeout_s=20.0,
    )


def test_harbor_runs_as_root_with_writable_root_and_no_network(tmp_path: Path) -> None:
    (tmp_path / "runs").mkdir()
    runner = DockerRunner(profile="harbor", tmp_root=tmp_path / "runs")
    code = (
        "import os, socket\n"
        "print('UID', os.getuid())\n"
        "open('/usr/aethens-harbor-probe', 'w').write('ok')\n"
        "print('ROOTFS WRITABLE')\n"
        "os.makedirs('/logs/verifier', exist_ok=True)\n"
        "open('/logs/verifier/reward.txt', 'w').write('1')\n"
        "print('LOGS OK')\n"
        "s = socket.socket(); s.settimeout(3)\n"
        "try:\n"
        "    s.connect(('1.1.1.1', 80)); print('CONNECTED')\n"
        "except OSError:\n"
        "    print('BLOCKED')\n"
        "print('IFACES', sorted(os.listdir('/sys/class/net')))\n"
    )
    r = runner.run(_spec(tmp_path, code))
    assert r.passed, r.stderr_tail
    assert r.mode == "docker-harbor"
    assert "UID 0" in r.stdout_tail
    assert "ROOTFS WRITABLE" in r.stdout_tail
    assert "LOGS OK" in r.stdout_tail
    assert "BLOCKED" in r.stdout_tail and "CONNECTED" not in r.stdout_tail
    assert "IFACES ['lo']" in r.stdout_tail
    assert "--network" in r.argv and "none" in r.argv
    assert "--read-only" not in r.argv


def test_default_runner_still_cannot_write_logs(tmp_path: Path) -> None:
    (tmp_path / "runs").mkdir()
    runner = DockerRunner(tmp_root=tmp_path / "runs")
    code = (
        "import os\n"
        "print('UID', os.getuid())\n"
        "try:\n"
        "    os.makedirs('/logs/verifier', exist_ok=True)\n"
        "    print('LOGS WRITABLE')\n"
        "except OSError:\n"
        "    print('LOGS BLOCKED')\n"
    )
    r = runner.run(_spec(tmp_path, code))
    assert "UID 0" not in r.stdout_tail
    assert "LOGS BLOCKED" in r.stdout_tail
    assert r.mode == "docker"


def _aethens(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "aethens", *args, "--no-cache"],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=180,
    )


def test_cli_harbor_warns_and_c003_reports_issue_107_decoy() -> None:
    r = _aethens(
        "audit",
        str(FIXTURE),
        "--profile",
        "harbor",
        "--check",
        "C001",
        "--check",
        "C003",
        "--budget",
        "smoke",
    )
    assert "disposable" in r.stderr.lower()
    assert r.returncode == 1, r.stderr + r.stdout
    data = json.loads(r.stdout)
    c003 = [f for f in data["findings"] if f["check_id"] == "C003"]
    assert c003, data["findings"]
    finding = c003[0]
    assert finding["severity"] == "error"
    assert finding["confidence"] == "confirmed"
    assert "decoy-calendar" in finding["title"]
    assert "accepts" in finding["title"].lower()
    assert finding["evidence"]["extra"]["label_source"] == "human"
    assert "--profile harbor" in finding["repro"]


def test_cli_default_profile_does_not_enable_harbor() -> None:
    r = _aethens(
        "audit",
        str(FIXTURE),
        "--check",
        "C001",
        "--budget",
        "smoke",
    )
    # The fixture verifier writes /logs as root. The default sandbox cannot do that.
    assert r.returncode in (1, 3), r.stderr + r.stdout
    data = json.loads(r.stdout)
    assert any(f["check_id"] == "C001" for f in data["findings"])
