"""All-time traffic totals replace a day instead of adding it twice."""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path
from typing import Any, Protocol, cast

import yaml

REPO = Path(__file__).resolve().parent.parent
SCRIPT = REPO / ".github" / "scripts" / "traffic_stats.py"


class _TrafficStats(Protocol):
    def merge_payload(
        self, history: dict[str, Any] | None, payload: dict[str, Any]
    ) -> dict[str, Any]: ...

    def write_outputs(self, stats: dict[str, Any], dest: Path) -> None: ...


def _load() -> _TrafficStats:
    spec = importlib.util.spec_from_file_location("traffic_stats", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return cast(_TrafficStats, module)


def test_merge_replaces_the_same_day_and_sums_the_rest() -> None:
    stats = _load()
    first = stats.merge_payload(
        None,
        {
            "count": 10,
            "uniques": 4,
            "views": [
                {"timestamp": "2026-11-01T00:00:00Z", "count": 6, "uniques": 2},
                {"timestamp": "2026-11-02T00:00:00Z", "count": 4, "uniques": 2},
            ],
        },
    )
    assert first["all_time"] == {"count": 10, "uniques": 4}
    assert first["window_14d"] == {"count": 10, "uniques": 4}
    second = stats.merge_payload(
        first,
        {
            "count": 9,
            "uniques": 5,
            "views": [
                {"timestamp": "2026-11-02T00:00:00Z", "count": 3, "uniques": 2},
                {"timestamp": "2026-11-03T00:00:00Z", "count": 6, "uniques": 3},
            ],
        },
    )
    assert second["days"]["2026-11-02"] == {"count": 3, "uniques": 2}
    assert second["all_time"] == {"count": 15, "uniques": 7}
    assert second["window_14d"] == {"count": 9, "uniques": 5}


def test_endpoint_files_use_accumulated_and_window_uniques(tmp_path: Path) -> None:
    stats = _load()
    merged = stats.merge_payload(
        None,
        {
            "count": 199,
            "uniques": 78,
            "views": [
                {"timestamp": "2026-11-14T00:00:00Z", "count": 100, "uniques": 40},
                {"timestamp": "2026-11-15T00:00:00Z", "count": 99, "uniques": 38},
            ],
        },
    )
    stats.write_outputs(merged, tmp_path)
    unique = json.loads((tmp_path / "unique-visitors.json").read_text(encoding="utf-8"))
    window = json.loads((tmp_path / "uniques-14d.json").read_text(encoding="utf-8"))
    assert unique == {
        "schemaVersion": 1,
        "label": "unique visitors",
        "message": "78",
        "color": "555555",
    }
    assert window["label"] == "14d uniques" and window["message"] == "78"


def test_traffic_workflow_skips_without_the_secret_and_is_not_a_pull_request() -> None:
    text = (REPO / ".github" / "workflows" / "traffic.yml").read_text(encoding="utf-8")
    data = yaml.safe_load(text)
    if True in data:
        data["on"] = data.pop(True)
    assert data["name"] == "Traffic stats"
    assert set(data["on"]) == {"schedule", "workflow_dispatch"}
    assert "pull_request_target" not in text
    assert "secrets.TRAFFIC_TOKEN" in text
    assert "TRAFFIC_TOKEN is not set" in text
    assert "git push origin stats" in text
    assert "--force" not in text
