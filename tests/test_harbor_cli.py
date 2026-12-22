"""Harbor static audit is available from the CLI and does not need Docker."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from harbor_fixtures import CLEAN_GO, CLEAN_TEST_SH, VACUOUS_GO, write_harbor_task

REPO = Path(__file__).resolve().parent.parent


def _audit(path: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "aethens", "audit", str(path), "--no-cache", "--budget", "smoke"],
        cwd=REPO,
        capture_output=True,
        text=True,
        timeout=60,
        env={"PATH": "/usr/bin:/bin"},  # no docker required for Harbor static C008
    )


def test_cli_harbor_clean_go_exits_0(tmp_path: Path) -> None:
    root = write_harbor_task(
        tmp_path / "clean-go",
        language="go",
        test_name="calc_test.go",
        test_body=CLEAN_GO,
        test_sh=CLEAN_TEST_SH,
        task_id="clean-go",
    )
    ran = _audit(root)
    assert ran.returncode == 0, ran.stderr + ran.stdout
    data = json.loads(ran.stdout)
    assert data["checks_run"] == ["C008"]
    assert data["findings"] == []


def test_cli_harbor_vacuous_go_exits_1(tmp_path: Path) -> None:
    root = write_harbor_task(
        tmp_path / "vacuous-go",
        language="go",
        test_name="calc_test.go",
        test_body=VACUOUS_GO,
        test_sh=CLEAN_TEST_SH,
        task_id="vacuous-go",
    )
    ran = _audit(root)
    assert ran.returncode == 1, ran.stderr + ran.stdout
    data = json.loads(ran.stdout)
    assert data["checks_run"] == ["C008"]
    assert any(f["check_id"] == "C008" for f in data["findings"])
