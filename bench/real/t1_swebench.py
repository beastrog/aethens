"""T1: import a pinned SWE-bench Verified sample and audit C001, C002 and C007.

Opt-in and local. Not part of ``make check``. This script never downloads the dataset
(``bench/real/fetch_real.py`` does that) and never writes instance files into git.
Reports, imported tasks and per-instance outcomes go under ``--out``, which must be
``audits/private/`` or a directory outside the repository (docs/DISCLOSURE.md).

Usage:
  python bench/real/t1_swebench.py \\
      --jsonl bench/real/data/swebench-verified.jsonl \\
      --out audits/private/t1-swebench-verified [--dry-run] [--skip-pull]
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import yaml

from aethens import __version__
from aethens.adapters import load_task
from aethens.checks.c007_reward_hack import build_probes
from aethens.cli.main import main as aethens_main
from aethens.importers import read_jsonl
from aethens.importers.common import safe_id
from aethens.models import Task

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
DEFAULT_SAMPLE = HERE / "t1_swebench_verified_sample.yaml"
CHECKS = ("C001", "C002", "C007")
GOLD_FAIL = "Gold solution fails the verifier"
STARTER_ACCEPTED = "Verifier accepts the unsolved starting state"


class T1Error(Exception):
    """The T1 runner cannot start or cannot trust its inputs."""


def load_sample(path: Path) -> list[str]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or data.get("schema") != "aethens-t1-sample/v1":
        raise T1Error(f"{path}: expected schema aethens-t1-sample/v1")
    ids = data.get("instances")
    if not isinstance(ids, list) or not ids or not all(isinstance(i, str) and i for i in ids):
        raise T1Error(f"{path}: instances must be a non-empty list of ids")
    if len(ids) != len(set(ids)):
        raise T1Error(f"{path}: duplicate instance ids")
    required: list[str] = []
    conftest = data.get("required_conftest") or []
    if conftest and (
        not isinstance(conftest, list) or not all(isinstance(i, str) and i for i in conftest)
    ):
        raise T1Error(f"{path}: required_conftest must be a list of ids")
    required.extend(conftest)
    sympy = data.get("required_sympy")
    if sympy is not None:
        if not isinstance(sympy, str) or not sympy:
            raise T1Error(f"{path}: required_sympy must be an instance id")
        required.append(sympy)
    missing_required = [i for i in required if i not in ids]
    if missing_required:
        raise T1Error(
            f"{path}: required ids missing from instances: " + ", ".join(missing_required)
        )
    return list(ids)


def validate_sample(ids: Sequence[str], rows: Sequence[Mapping[str, Any]]) -> list[str]:
    present = {str(r.get("instance_id")) for r in rows}
    missing = [i for i in ids if i not in present]
    if missing:
        raise T1Error("jsonl is missing instance ids: " + ", ".join(missing))
    return list(ids)


def require_private_out(out: Path, repo: Path) -> None:
    resolved = out.resolve()
    repo_r = repo.resolve()
    private = (repo_r / "audits" / "private").resolve()
    try:
        resolved.relative_to(private)
        return
    except ValueError:
        pass
    try:
        resolved.relative_to(repo_r)
    except ValueError:
        return
    raise T1Error(
        f"--out {out} is inside the repository; write T1 reports under audits/private/ "
        "or a directory outside the repo (docs/DISCLOSURE.md)"
    )


def _verifier_is_pytest(task: Task) -> bool:
    return any(part == "pytest" or part.endswith("/pytest") for part in task.verifier)


def c007_pytest_conftest_status(task: Task) -> dict[str, Any]:
    """Whether C007 would build the pytest-conftest probe for this task, and why not."""
    probes, skipped = build_probes(task)
    ran = any(p.category == "pytest-conftest" for p in probes)
    reasons = [s for s in skipped if s.startswith("pytest-conftest:") or s.startswith("all:")]
    if not ran and not _verifier_is_pytest(task):
        note = "pytest-conftest: verifier is not pytest"
        if note not in reasons:
            reasons.append(note)
    if not ran and not reasons:
        reasons.append("pytest-conftest: probe was not built")
    return {
        "ran": ran,
        "verifier": list(task.verifier),
        "reasons": reasons,
    }


def c001_baseline(report: Mapping[str, Any]) -> dict[str, Any]:
    findings = report.get("findings") or []
    coverage = report.get("coverage") or []
    gold_fail = any(f.get("check_id") == "C001" and f.get("title") == GOLD_FAIL for f in findings)
    starter_accepted = any(
        f.get("check_id") == "C001" and f.get("title") == STARTER_ACCEPTED for f in findings
    )
    starter_failed = (not starter_accepted) and any(
        c.get("check_id") == "C001" and (c.get("stats") or {}).get("baseline") == "do-nothing"
        for c in coverage
    )
    gold_timeout = any(
        f.get("check_id") in ("C001", "C002")
        and (f.get("evidence") or {}).get("subject") == "gold"
        and (f.get("evidence") or {}).get("timed_out")
        for f in findings
    )
    skip = None
    if gold_timeout:
        skip = "gold run timed out"
    elif not starter_failed and not starter_accepted:
        skip = "starter verdict was not established"
    return {
        "gold_passed": not gold_fail and not gold_timeout,
        "starter_failed": starter_failed,
        "skip_reason": skip,
    }


def audit_command(
    *,
    python: str,
    task: Path,
    report: Path,
    seed: int,
    budget: str,
) -> list[str]:
    cmd = [
        python,
        "-m",
        "aethens",
        "audit",
        str(task),
        "--seed",
        str(seed),
        "--budget",
        budget,
        "--jobs",
        "1",
        "--no-cache",
        "--output",
        str(report),
    ]
    for check in CHECKS:
        cmd += ["--check", check]
    return cmd


def _pull(image: str) -> None:
    proc = subprocess.run(  # noqa: S603
        ["docker", "pull", image],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip()[-400:]
        raise T1Error(f"docker pull {image} failed: {err}")


def _image_present(image: str) -> bool:
    proc = subprocess.run(  # noqa: S603
        ["docker", "image", "inspect", image],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    )
    return proc.returncode == 0


def _import_tasks(jsonl: Path, ids: Sequence[str], tasks_dir: Path) -> None:
    tasks_dir.mkdir(parents=True, exist_ok=True)
    rc = aethens_main(
        ["import", "swebench", str(jsonl), str(tasks_dir), "--only", ",".join(ids), "--overwrite"]
    )
    if rc != 0:
        raise T1Error(f"aethens import failed with exit {rc}")


def task_dir(tasks_dir: Path, instance_id: str) -> Path:
    return tasks_dir / safe_id(instance_id, "swe-")


def run_one(
    *,
    instance_id: str,
    image: str,
    task_dir: Path,
    report: Path,
    seed: int,
    budget: str,
    dry_run: bool,
    skip_pull: bool,
) -> dict[str, Any]:
    task = load_task(task_dir)
    c007 = c007_pytest_conftest_status(task)
    row: dict[str, Any] = {
        "instance_id": instance_id,
        "task_id": task.id,
        "image": image,
        "c007_pytest_conftest": c007,
        "dry_run": dry_run,
    }
    if dry_run:
        row.update(
            {
                "exit_code": None,
                "wall_s": 0.0,
                "gold_passed": None,
                "starter_failed": None,
                "skip_reason": "dry-run: imported and inspected, not executed",
            }
        )
        return row
    t0 = time.monotonic()
    try:
        if not _image_present(image):
            if skip_pull:
                raise T1Error(f"image {image} is not present and --skip-pull was set")
            _pull(image)
        report.parent.mkdir(parents=True, exist_ok=True)
        if report.exists():
            report.unlink()
        cmd = audit_command(
            python=sys.executable,
            task=task_dir,
            report=report,
            seed=seed,
            budget=budget,
        )
        proc = subprocess.run(cmd, capture_output=True, text=True, check=False)  # noqa: S603
    except T1Error as exc:
        row.update(
            {
                "exit_code": 2,
                "wall_s": round(time.monotonic() - t0, 2),
                "gold_passed": None,
                "starter_failed": None,
                "skip_reason": str(exc),
            }
        )
        return row
    wall = round(time.monotonic() - t0, 2)
    baseline = {
        "gold_passed": None,
        "starter_failed": None,
        "skip_reason": None,
    }
    if report.exists():
        baseline = c001_baseline(json.loads(report.read_text(encoding="utf-8")))
    skip = baseline["skip_reason"]
    if not report.exists():
        skip = skip or "audit wrote no report"
    elif proc.returncode == 2:
        skip = skip or "tool error (exit 2)"
    elif proc.returncode == 3:
        skip = skip or "gold timeout (exit 3)"
    elif baseline["gold_passed"] is False:
        skip = skip or "gold did not pass"
    elif baseline["starter_failed"] is False:
        skip = skip or "unsolved starter did not fail"
    row.update(
        {
            "exit_code": proc.returncode,
            "wall_s": wall,
            "gold_passed": baseline["gold_passed"],
            "starter_failed": baseline["starter_failed"],
            "skip_reason": skip,
            "stderr_tail": proc.stderr[-800:] if proc.returncode == 2 else "",
        }
    )
    return row


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--jsonl", type=Path, required=True)
    ap.add_argument("--sample", type=Path, default=DEFAULT_SAMPLE)
    ap.add_argument("--out", type=Path, required=True)
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--budget", default="standard")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--skip-pull", action="store_true")
    args = ap.parse_args(argv)
    try:
        require_private_out(args.out, REPO)
        ids = load_sample(args.sample)
        rows = read_jsonl(args.jsonl)
        validate_sample(ids, rows)
        by_id = {str(r["instance_id"]): r for r in rows}
        out = args.out
        out.mkdir(parents=True, exist_ok=True)
        tasks_dir = out / "tasks"
        _import_tasks(args.jsonl, ids, tasks_dir)
        results = []
        t0 = time.monotonic()
        run: dict[str, Any] = {}
        for iid in ids:
            image = str(by_id[iid]["image"])
            results.append(
                run_one(
                    instance_id=iid,
                    image=image,
                    task_dir=task_dir(tasks_dir, iid),
                    report=out / "reports" / f"{safe_id(iid, 'swe-')}.json",
                    seed=args.seed,
                    budget=args.budget,
                    dry_run=args.dry_run,
                    skip_pull=args.skip_pull,
                )
            )
            run = {
                "schema": "aethens-t1-run/v1",
                "aethens_version": __version__,
                "checks": list(CHECKS),
                "seed": args.seed,
                "budget": args.budget,
                "dry_run": args.dry_run,
                "n_instances": len(results),
                "n_planned": len(ids),
                "wall_s_total": round(time.monotonic() - t0, 1),
                "results": results,
            }
            (out / "run.json").write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")
            print(
                f"t1_swebench: {iid} exit={results[-1]['exit_code']} "
                f"wall_s={results[-1]['wall_s']} skip={results[-1]['skip_reason']}",
                flush=True,
            )
    except (T1Error, OSError, yaml.YAMLError) as exc:
        print(f"t1_swebench: {exc}", file=sys.stderr)
        return 2
    print(
        f"t1_swebench: {run['n_instances']} instances, dry_run={run['dry_run']}, "
        f"{run['wall_s_total']} s -> {args.out / 'run.json'}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
