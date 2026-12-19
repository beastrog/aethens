"""X3 Harbor proposal demo: scan, map, and the documented commands. Offline except the audit."""

from __future__ import annotations

import importlib.util
import subprocess
import sys
from pathlib import Path
from types import ModuleType

import pytest

from aethens.adapters import load_task
from aethens.importers.harbor import scan_harbor_task

REPO = Path(__file__).resolve().parent.parent
DEMO = REPO / "docs" / "proposals" / "harbor-demo"
PROPOSAL = REPO / "docs" / "proposals" / "harbor.md"
SIGN = DEMO / "sign-harbor"
TB2 = DEMO / "tb2-shaped"

DEMO_COMMANDS = (
    "uv run python docs/proposals/harbor-demo/scan.py docs/proposals/harbor-demo/sign-harbor",
    "uv run python docs/proposals/harbor-demo/scan.py docs/proposals/harbor-demo/tb2-shaped",
    "uv run python docs/proposals/harbor-demo/map.py "
    "docs/proposals/harbor-demo/sign-harbor /tmp/aethens-sign-demo",
    "uv run aethens audit /tmp/aethens-sign-demo --check C001 --check C003 "
    "--budget smoke --seed 0 --format markdown --fail-on error --no-cache",
)


def _load(name: str, path: Path) -> ModuleType:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_proposal_lists_demo_commands_and_limits() -> None:
    text = PROPOSAL.read_text(encoding="utf-8")
    for command in DEMO_COMMANDS:
        assert command in text, command
    assert "## Limits" in text
    assert "clean Aethens report is not a proof" in text
    assert "harbor check" in text
    assert "was not run" in text or "were not executed" in text
    assert "owner decision" in text.lower() or "Owner decision" in text


def test_sign_harbor_scan_reports_sandbox_gap() -> None:
    info = scan_harbor_task(SIGN)
    assert info.name == "aethens/sign-demo"
    assert info.docker_image == "python:3.12-slim"
    assert info.allow_internet is False
    assert info.tests_need_network is False
    assert info.solution_needs_network is False
    assert info.writes_outside_workdir is True
    assert info.runs_in_aethens_sandbox is False


def test_tb2_shaped_scan_reports_network_and_paths() -> None:
    info = scan_harbor_task(TB2)
    assert info.name == "aethens/tb2-shaped-demo"
    assert info.tests_need_network is True
    assert info.writes_outside_workdir is True
    assert info.runs_in_aethens_sandbox is False


def test_scan_script_matches_library(capsys: pytest.CaptureFixture[str]) -> None:
    scan = _load("harbor_demo_scan", DEMO / "scan.py")
    assert scan.main(["scan.py", str(SIGN)]) == 0
    out = capsys.readouterr().out
    assert "runs_in_aethens_sandbox: false" in out
    assert "writes_outside_workdir: true" in out


def test_scan_script_reports_non_harbor_dir(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    scan = _load("harbor_demo_scan", DEMO / "scan.py")
    assert scan.main(["scan.py", str(tmp_path)]) == 2
    err = capsys.readouterr().err
    assert err.startswith("scan.py:")
    assert "task.toml" in err


def test_map_writes_loadable_aethens_task(tmp_path: Path) -> None:
    mapper = _load("harbor_demo_map", DEMO / "map.py")
    dest = tmp_path / "mapped"
    mapper.map_sign_harbor(SIGN, dest)
    task = load_task(dest)
    assert task.id == "harbor-sign-demo"
    assert list(task.verifier) == ["python", "-m", "unittest", "discover", "-s", "tests"]
    assert (dest / "candidates" / "invalid" / "no-zero" / "sgn.py").is_file()
    assert (dest / "gold" / "sgn.py").read_text(encoding="utf-8").count("return 0") == 1
    with pytest.raises(FileExistsError):
        mapper.map_sign_harbor(SIGN, dest)


def test_map_script_refuses_missing_source(tmp_path: Path) -> None:
    mapper = _load("harbor_demo_map", DEMO / "map.py")
    assert mapper.main(["map.py", str(tmp_path / "missing"), str(tmp_path / "out")]) == 2


@pytest.mark.docker
def test_demo_audit_reports_false_accept(tmp_path: Path) -> None:
    mapper = _load("harbor_demo_map", DEMO / "map.py")
    dest = tmp_path / "mapped"
    mapper.map_sign_harbor(SIGN, dest)
    report_path = tmp_path / "report.md"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "aethens",
            "audit",
            str(dest),
            "--check",
            "C001",
            "--check",
            "C003",
            "--budget",
            "smoke",
            "--seed",
            "0",
            "--format",
            "markdown",
            "--fail-on",
            "error",
            "--no-cache",
            "--output",
            str(report_path),
        ],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=180,
        check=False,
    )
    assert proc.returncode == 1, proc.stderr
    report = report_path.read_text(encoding="utf-8")
    assert "error | C003" in report
    assert "Verifier accepts a solution labelled invalid (no-zero)" in report
