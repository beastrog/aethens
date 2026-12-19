"""Harbor coverage classification is static and never invents live Docker numbers."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

_SPEC = importlib.util.spec_from_file_location(
    "harbor_coverage",
    Path(__file__).resolve().parent.parent / "bench" / "tbench" / "harbor_coverage.py",
)
assert _SPEC is not None and _SPEC.loader is not None
_MOD = importlib.util.module_from_spec(_SPEC)
_SPEC.loader.exec_module(_MOD)
classify_task = _MOD.classify_task
render_markdown = _MOD.render_markdown
scan_tree = _MOD.scan_tree

REPO = Path(__file__).resolve().parent.parent


def _write_task(
    root: Path, name: str, test_sh: str, *, gpus: int = 0, extra: Path | None = None
) -> None:
    task = root / name
    (task / "tests").mkdir(parents=True)
    (task / "solution").mkdir()
    (task / "task.toml").write_text(
        f'[task]\nname = "terminal-bench/{name}"\n'
        f'[environment]\ndocker_image = "img:{name}"\ngpus = {gpus}\n'
        "cpus = 1\nmemory_mb = 2048\n"
        "[verifier]\ntimeout_sec = 900\n",
        encoding="utf-8",
    )
    (task / "tests" / "test.sh").write_text(test_sh, encoding="utf-8")
    (task / "solution" / "solve.sh").write_text("echo hi > /app/out\n", encoding="utf-8")
    if extra is not None:
        extra.parent.mkdir(parents=True, exist_ok=True)
        extra.write_bytes(b"x" * (5 * 1024 * 1024 + 1))


def test_classify_bakeable_network_install(tmp_path: Path) -> None:
    _write_task(
        tmp_path,
        "ok-task",
        "apt-get install -y curl\nuvx -p 3.13 -w pytest==8.4.1 pytest /tests/test_outputs.py\n"
        "echo 1 > /logs/verifier/reward.txt\n",
    )
    row = classify_task(tmp_path / "ok-task")
    assert row["run_under_harbor_after_bake"] is True
    assert row["reasons"] == []


def test_classify_live_download_cannot_run(tmp_path: Path) -> None:
    _write_task(
        tmp_path,
        "needs-download",
        "curl -L -o mobile_sam.pt https://example.invalid/mobile_sam.pt\n"
        "uvx -p 3.13 -w pytest==8.4.1 pytest /tests/test_outputs.py\n",
    )
    row = classify_task(tmp_path / "needs-download")
    assert row["run_under_harbor_after_bake"] is False
    assert any("network" in reason for reason in row["reasons"])


def test_scan_tree_counts_and_markdown_labels_static(tmp_path: Path) -> None:
    _write_task(
        tmp_path,
        "ok-task",
        "pip install pytest==8.4.1\npytest /tests/test_outputs.py\n",
    )
    _write_task(tmp_path, "gpu-task", "pytest /tests/x.py\n", gpus=1)
    report = scan_tree(tmp_path, live=False)
    assert report["kind"] == "static-dry-run"
    assert report["task_count"] == 2
    assert report["run_under_harbor_after_bake"] == 1
    assert report["live_docker_runs"] is None
    text = render_markdown(report)
    assert "static/dry-run" in text.lower() or "static dry-run" in text.lower()
    assert "Live Docker" in text
    assert (
        "never" in text.lower() or "not fabricated" in text.lower() or "not claimed" in text.lower()
    )


def test_committed_coverage_doc_matches_generated_shape() -> None:
    doc = (REPO / "docs" / "tb2-harbor-coverage.md").read_text(encoding="utf-8")
    data = json.loads(
        (REPO / "bench" / "tbench" / "harbor-coverage.json").read_text(encoding="utf-8")
    )
    assert data["task_count"] == 89
    assert data["kind"] in ("static-dry-run", "live-docker")
    assert str(data["run_under_harbor_after_bake"]) in doc
    if data["kind"] == "static-dry-run":
        assert data["live_docker_runs"] is None
        assert "static" in doc.lower()
