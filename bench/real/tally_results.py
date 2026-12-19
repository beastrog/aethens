"""Tally a real-benchmark audit into the aggregate numbers on docs/REAL_WORLD_RESULTS.md.

Usage:
  python bench/real/tally_results.py OUT_DIR [--verdicts VERDICTS.json]

Reads OUT_DIR/run.json (from bench/real/run_real.py) and OUT_DIR/reports/*.json. Prints task
count, wall time, tool errors, per-task median and slowest times, finding counts per check,
C002 run counts, and C004 reported plus filtered survivors. When VERDICTS.json is given
(gitignored under audits/private/, see docs/DISCLOSURE.md), also prints TP / FP / uncertain
tallies. Never prints task ids or finding inputs.
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from collections import Counter
from pathlib import Path
from typing import Any


def _load_reports(out_dir: Path) -> list[dict[str, Any]]:
    reports = []
    for path in sorted((out_dir / "reports").glob("*.json")):
        reports.append(json.loads(path.read_text(encoding="utf-8")))
    return reports


def _c004_filtered(report: dict[str, Any]) -> int:
    total = 0
    for item in report.get("coverage", []):
        if item.get("check_id") != "C004":
            continue
        raw = item.get("stats", {}).get("mutants_filtered_as_equivalent", "0")
        total += int(raw)
    return total


def _c002_runs(report: dict[str, Any]) -> int | None:
    for item in report.get("coverage", []):
        if item.get("check_id") == "C002":
            raw = item.get("stats", {}).get("runs")
            return int(raw) if raw is not None else None
    return None


def tally(out_dir: Path, verdicts: dict[str, Any] | None) -> dict[str, Any]:
    run = json.loads((out_dir / "run.json").read_text(encoding="utf-8"))
    reports = _load_reports(out_dir)
    walls = [float(row["wall_s"]) for row in run["results"]]
    findings_by_check: Counter[str] = Counter()
    c004_reported = 0
    c004_filtered = 0
    c002_run_counts: Counter[int] = Counter()
    c002_missing = 0
    verdict_keys: list[tuple[str, str]] = []
    for report in reports:
        c004_filtered += _c004_filtered(report)
        runs = _c002_runs(report)
        if runs is None:
            if any(f.get("check_id") == "C002" for f in report.get("findings", [])):
                pass
            else:
                c002_missing += 1
        else:
            c002_run_counts[runs] += 1
        for finding in report.get("findings", []):
            check_id = str(finding["check_id"])
            findings_by_check[check_id] += 1
            if check_id == "C004":
                c004_reported += 1
                verdict_keys.append((str(finding["id"]), "C004"))
            elif check_id == "C001":
                verdict_keys.append((f"C001-{finding['task_id']}", "C001"))

    summary: dict[str, Any] = {
        "tasks": int(run["tasks"]),
        "wall_s_total": float(run["wall_s_total"]),
        "workers": int(run["workers"]),
        "seed": int(run["seed"]),
        "budget": str(run["budget"]),
        "tool_errors": sum(1 for row in run["results"] if int(row["exit_code"]) == 2),
        "per_task_median_s": round(statistics.median(walls), 1) if walls else 0.0,
        "per_task_slowest_s": round(max(walls), 1) if walls else 0.0,
        "reports": len(reports),
        "findings_by_check": dict(sorted(findings_by_check.items())),
        "c002_run_counts": {str(k): v for k, v in sorted(c002_run_counts.items())},
        "c002_reports_without_coverage": c002_missing,
        "c004_reported": c004_reported,
        "c004_filtered_as_equivalent": c004_filtered,
        "c004_unfiltered_survivors": c004_reported + c004_filtered,
    }
    if verdicts is not None:
        labels: Counter[str] = Counter()
        missing = 0
        for key, _kind in verdict_keys:
            entry = verdicts.get(key)
            if not isinstance(entry, dict) or "verdict" not in entry:
                missing += 1
                continue
            labels[str(entry["verdict"])] += 1
        summary["verdict_tallies"] = dict(sorted(labels.items()))
        summary["verdicts_missing"] = missing
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("out_dir")
    parser.add_argument("--verdicts", default="")
    args = parser.parse_args(argv)
    out_dir = Path(args.out_dir)
    verdicts = None
    if args.verdicts:
        verdicts = json.loads(Path(args.verdicts).read_text(encoding="utf-8"))
    summary = tally(out_dir, verdicts)
    json.dump(summary, sys.stdout, indent=2)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
