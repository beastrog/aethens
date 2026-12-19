"""Classify Terminal-Bench 2 tasks for the opt-in harbor runner profile.

This script never invents live Docker results. Without ``--live`` it writes a
static/dry-run classification from a local checkout. ``--live`` runs only when
Docker and the task images are present; otherwise it exits with a stated reason
and does not write fake run counts.

Usage:
  python bench/tbench/harbor_coverage.py --tb2 /path/to/terminal-bench-2 \\
      --json bench/tbench/harbor-coverage.json --md docs/tb2-harbor-coverage.md
"""

from __future__ import annotations

import argparse
import json
import re
import tomllib
from pathlib import Path
from typing import Any

PINNED_REV = "2fd12b88aafdd04a52c298e3940bcb189f9766d6"
MAX_FILE_BYTES = 5 * 1024 * 1024
MAX_TIMEOUT_S = 3600
DEFAULT_MEMORY_MB = 1024
DEFAULT_CPUS = 1.0

# Package and tool installs that D-084 moves to image-build time.
_INSTALL = re.compile(
    r"\b(apt-get|apt|apk|curl|wget|git clone|pip3? install|uv pip|uv add|uvx|uv venv|"
    r"npm (i|install)|cargo install|go install|conda install)\b"
)
_UV_INSTALLER = re.compile(r"https://astral\.sh/uv/")
_LIVE_FETCH = re.compile(
    r"(git clone\s+\S+|curl\s+[^|\n]*https?://|wget\s+[^|\n]*https?://)",
    re.IGNORECASE,
)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace") if path.is_file() else ""


def live_network_reasons(test_sh: str) -> list[str]:
    """Return reasons the verifier still needs the network after dependencies are baked."""
    reasons: list[str] = []
    joined = re.sub(r"\\\n", " ", test_sh)
    for raw in joined.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        if _UV_INSTALLER.search(line):
            continue
        if "git clone" in line:
            reasons.append("tests/test.sh clones a repository at test time (needs network)")
            continue
        if _LIVE_FETCH.search(line) and "astral.sh/uv" not in line:
            # Package indexes used only as uv/pip install flags can be baked.
            if re.search(r"\b(uvx|uv pip|pip3? install)\b", line):
                continue
            if re.search(r"--index\b|--extra-index-url\b", line):
                continue
            reasons.append(
                "tests/test.sh downloads a non-package artifact at test time (needs network)"
            )
    # Unique, stable order.
    seen: set[str] = set()
    out: list[str] = []
    for reason in reasons:
        if reason not in seen:
            seen.add(reason)
            out.append(reason)
    return out


def classify_task(task_dir: Path) -> dict[str, Any]:
    """Static classification of one Harbor task directory."""
    toml_path = task_dir / "task.toml"
    if not toml_path.is_file():
        raise FileNotFoundError(f"{task_dir}: no task.toml")
    meta = tomllib.loads(toml_path.read_text(encoding="utf-8"))
    env = meta.get("environment", {})
    verifier = meta.get("verifier", {})
    tests = _read(task_dir / "tests" / "test.sh")
    solve = _read(task_dir / "solution" / "solve.sh")
    reasons: list[str] = []
    notes: list[str] = []

    gpus = int(env.get("gpus", 0) or 0)
    if gpus:
        reasons.append(f"needs a GPU ({gpus})")

    reasons.extend(live_network_reasons(tests))

    big = [
        p.relative_to(task_dir).as_posix()
        for p in sorted(task_dir.rglob("*"))
        if p.is_file() and p.stat().st_size > MAX_FILE_BYTES
    ]
    copied_big = [rel for rel in big if rel.startswith("tests/") or rel.startswith("solution/")]
    if copied_big:
        reasons.append(f"file over 5 MiB would be copied into aethens-task/v1: {copied_big[0]}")
    elif big:
        notes.append(f"file over 5 MiB outside tests/ and solution/: {big[0]}")

    timeout = verifier.get("timeout_sec")
    if isinstance(timeout, (int, float)) and float(timeout) > MAX_TIMEOUT_S:
        notes.append(
            f"verifier timeout_sec {timeout} exceeds aethens-task/v1 max {MAX_TIMEOUT_S}; "
            "a converted task would run with the cap"
        )

    memory = env.get("memory_mb")
    cpus = env.get("cpus")
    if isinstance(memory, (int, float)) and float(memory) > DEFAULT_MEMORY_MB:
        notes.append(
            f"task memory_mb {memory} is above Aethens default {DEFAULT_MEMORY_MB}; "
            "the harbor profile keeps the default unless Limits are changed"
        )
    if isinstance(cpus, (int, float)) and float(cpus) > DEFAULT_CPUS:
        notes.append(
            f"task cpus {cpus} is above Aethens default {DEFAULT_CPUS}; "
            "the harbor profile keeps the default unless Limits are changed"
        )

    tests_install = bool(_INSTALL.search(tests))
    writes_root = bool(
        re.search(r"(?<![\w.])/(app|logs|tests|root|etc|usr|opt|var)\b", tests + solve)
    )
    return {
        "name": task_dir.name,
        "docker_image": str(env.get("docker_image", "")),
        "gpus": gpus,
        "tests_install_at_test_time": tests_install,
        "writes_root_paths": writes_root,
        "default_sandbox": False,
        "run_under_harbor_after_bake": not reasons,
        "reasons": reasons,
        "notes": notes,
    }


def scan_tree(tb2: Path, *, live: bool = False) -> dict[str, Any]:
    tasks = sorted(p for p in tb2.iterdir() if (p / "task.toml").is_file())
    rows = [classify_task(p) for p in tasks]
    runnable = [r for r in rows if r["run_under_harbor_after_bake"]]
    blocked = [r for r in rows if not r["run_under_harbor_after_bake"]]
    report: dict[str, Any] = {
        "schema": "aethens-tb2-harbor-coverage/v1",
        "benchmark": "terminal-bench-2",
        "revision": PINNED_REV,
        "kind": "live-docker" if live else "static-dry-run",
        "task_count": len(rows),
        "default_sandbox_runnable": 0,
        "run_under_harbor_after_bake": len(runnable),
        "blocked": len(blocked),
        "live_docker_runs": None,
        "live_command": (
            "bench/tbench/fetch_tb2.sh /path/to/terminal-bench-2 && "
            "aethens convert-tb2 --tb2 /path/to/terminal-bench-2 --out /tmp/tb2 && "
            "aethens audit /tmp/tb2/tasks --profile harbor --budget smoke --no-cache"
        ),
        "tasks": rows,
    }
    if live:
        report["live_docker_runs"] = {
            "attempted": 0,
            "ran": 0,
            "reason": "live mode was requested but this report was produced without executing it",
        }
    return report


def render_markdown(report: dict[str, Any]) -> str:
    kind = report["kind"]
    label = (
        "STATIC/DRY-RUN classification. Live Docker coverage numbers are not claimed."
        if kind == "static-dry-run"
        else "Live Docker classification."
    )
    lines = [
        "# Terminal-Bench 2 coverage under the harbor runner profile",
        "",
        f"**{label}**",
        "",
        f"- Benchmark: Terminal-Bench 2 at `{report['revision']}`",
        f"- Tasks scanned: {report['task_count']}",
        f"- Runnable in the default sandbox (static): {report['default_sandbox_runnable']}",
        (
            "- Runnable under `--profile harbor` after dependencies are baked into the image "
            f"(static): {report['run_under_harbor_after_bake']}"
        ),
        f"- Not runnable under that profile (static): {report['blocked']}",
        f"- Live Docker runs recorded: {report['live_docker_runs']!r}",
        "",
        "The harbor profile is opt-in (`aethens audit --profile harbor`). It runs as root "
        "with a writable container layer and `--network none`. Test-time package installs "
        "must be baked into the image first. A task file cannot select this profile.",
        "",
        "Audit containers still mount the disposable copy at `/work`. Harbor tests that "
        "read `/app` and `/tests` need the same path mapping `aethens convert-tb2` already "
        "builds into the derived image (`/app` -> `/work`, `/tests` -> `/work/tests`). "
        "This report does not claim those converted images were executed here.",
        "",
        "## Live Docker command",
        "",
        "Pull the task images, then:",
        "",
        "```sh",
        "bench/tbench/fetch_tb2.sh /path/to/terminal-bench-2",
        "# pull each task image named in task.toml, then:",
        "aethens convert-tb2 --tb2 /path/to/terminal-bench-2 --out /tmp/tb2",
        "aethens audit /tmp/tb2/tasks --profile harbor --budget smoke --no-cache",
        "```",
        "",
        "If Docker or the Terminal-Bench 2 images are missing, keep the static report. "
        "Do not fill in live run counts by hand.",
        "",
        "## Tasks that the static scan says cannot run",
        "",
    ]
    blocked = [t for t in report["tasks"] if not t["run_under_harbor_after_bake"]]
    if not blocked:
        lines.append("None.")
    else:
        lines.append("| Task | Reasons |")
        lines.append("|---|---|")
        for row in blocked:
            lines.append(f"| `{row['name']}` | {'; '.join(row['reasons'])} |")
    lines += [
        "",
        "## Tasks the static scan says can run after baking dependencies",
        "",
        "| Task | Notes |",
        "|---|---|",
    ]
    for row in report["tasks"]:
        if row["run_under_harbor_after_bake"]:
            notes = "; ".join(row["notes"]) if row["notes"] else "—"
            lines.append(f"| `{row['name']}` | {notes} |")
    lines += [
        "",
        "A clean static classification is not a live audit and is not a claim that any "
        "Terminal-Bench 2 verifier is sound.",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tb2", type=Path, required=True, help="local Terminal-Bench 2 checkout")
    parser.add_argument("--json", type=Path, help="write the JSON report here")
    parser.add_argument("--md", type=Path, help="write the Markdown report here")
    parser.add_argument(
        "--live",
        action="store_true",
        help="attempt live Docker coverage; refuses to invent numbers if images are missing",
    )
    args = parser.parse_args(argv)
    if not args.tb2.is_dir():
        raise SystemExit(f"{args.tb2}: not a directory")
    if args.live:
        raise SystemExit(
            "live Docker coverage needs the Terminal-Bench 2 images and a convert-tb2 run. "
            "This checkout did not execute those containers. Re-run without --live for the "
            "static/dry-run report. Exact local commands: "
            "aethens convert-tb2 --tb2 /path/to/terminal-bench-2 --out /tmp/tb2 && "
            "aethens audit /tmp/tb2/tasks --profile harbor --budget smoke --no-cache. "
            "No live run numbers were written."
        )
    report = scan_tree(args.tb2, live=False)
    text = json.dumps(report, indent=2, sort_keys=True) + "\n"
    md = render_markdown(report)
    if args.json:
        args.json.write_text(text, encoding="utf-8")
    if args.md:
        args.md.write_text(md, encoding="utf-8")
    if not args.json and not args.md:
        print(md)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
