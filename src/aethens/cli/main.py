"""Entry point for the ``aethens`` console script. The only module that prints or exits.

Exit codes: 0 pass, 1 findings at or above --fail-on, 2 tool error, 3 timeout (a gold-solution run
in C001 or C002 hit the task's timeout, so the gold verdict could not be established).
Precedence: 2 > 3 > 1 > 0.

An unexpected internal error, a report that cannot be written, SIGTERM, SIGHUP and Ctrl-C (SIGINT)
are tool errors (2): an uncaught exception would make Python exit 1, which CI reads as "findings".
Python also exits 120 when stdout or stderr cannot be flushed at the end; ``_discard`` avoids that.
The signals are turned into exceptions so every runner's cleanup (container removal, temp
directories) still runs; the message then says what that cleanup confirmed.
"""

from __future__ import annotations

import argparse
import contextlib
import os
import shlex
import signal
import sys
import time
import traceback
import warnings
from collections.abc import Callable, Iterable, Iterator, Mapping
from pathlib import Path
from typing import Any, TextIO

from aethens import __version__
from aethens._signals import HOLD_S, STOP_SIGNALS
from aethens._text import log_text
from aethens.adapters import load_task, load_tasks
from aethens.audit import default_jobs, refuse_unsupported, run_audit
from aethens.cache import DockerImageDigest, ResultCache, default_cache_dir
from aethens.checks import (
    C001GoldSanity,
    C002Flakiness,
    C003LabeledCandidates,
    C004MutationProbes,
    C005OrderDependence,
    C006OverSpecified,
    C007RewardHacking,
    C008HarborVerifier,
    Check,
    CheckContext,
)
from aethens.errors import (
    AethensError,
    AuditConfigError,
    DockerUnavailableError,
    FieldMapError,
    ImporterError,
    MissingFileError,
    RunnerError,
    SchemaError,
)
from aethens.harbor.loader import is_harbor_only
from aethens.importers import read_jsonl, write_tasks
from aethens.importers.bigcodebench import bigcodebench_drafts
from aethens.importers.common import TaskDraft
from aethens.importers.evalplus import humanevalplus_drafts, mbppplus_drafts
from aethens.importers.swe_jsonl import load_field_map, mapped_instance_id, swe_jsonl_drafts
from aethens.importers.swebench import swebench_drafts
from aethens.models import Budget, Report, Severity
from aethens.probes import one_mutant, partial_gold, read_gold, write_probes
from aethens.report import render_json, render_markdown
from aethens.runner import DockerRunner, LocalRunner, Runner, RunResult, RunSpec
from aethens.runner.docker import LEDGER
from aethens.scaffold import write_example
from aethens.summary import build_summary, render_summary_json, render_summary_markdown
from aethens.tb2convert import convert_tree

ALL_CHECKS: dict[str, type[Check]] = {
    "C001": C001GoldSanity,
    "C002": C002Flakiness,
    "C003": C003LabeledCandidates,
    "C004": C004MutationProbes,
    "C005": C005OrderDependence,
    "C006": C006OverSpecified,
    "C007": C007RewardHacking,
    "C008": C008HarborVerifier,
}

IMPORT_FORMATS: dict[str, Callable[[Iterable[Mapping[str, Any]]], Iterator[TaskDraft]]] = {
    "mbppplus": mbppplus_drafts,
    "humanevalplus": humanevalplus_drafts,
    "bigcodebench": bigcodebench_drafts,
    "swebench": swebench_drafts,
}
IMPORT_ID_FIELDS = {
    "mbppplus": "task_id",
    "humanevalplus": "task_id",
    "bigcodebench": "task_id",
    "swebench": "instance_id",
    "swe-jsonl": "instance_id",
}

EXIT_OK, EXIT_FINDINGS, EXIT_TOOL_ERROR, EXIT_TIMEOUT = 0, 1, 2, 3
GOLD_TIMING_CHECKS = ("C001", "C002")

UNSAFE_WARNING = (
    "WARNING: --unsafe-local runs task and candidate code on this machine without container "
    "isolation. It can read your files and use your network. Only use it on code you trust."
)
HARBOR_WARNING = (
    "WARNING: --profile harbor runs task code as root in a container with a writable root "
    "filesystem. Network is still disabled (--network none). Dependencies must already be "
    "baked into the image. Use this profile only on a disposable machine."
)

# Shown by `aethens` and `aethens audit --help`. Kept in one place so the two texts cannot drift.
HELP_EPILOG = """\
examples:
  aethens init demo
  aethens audit demo --budget smoke --check C001
  aethens audit path/to/task --format markdown --fail-on warning
  aethens audit path/to/tasks --summary-out /tmp/aethens-summary
  aethens probes demo --out /tmp/probes
  aethens convert-tb2 --tb2 /path/to/terminal-bench-2 --out /tmp/tb2

exit codes:
  0  no finding at or above --fail-on
  1  findings at or above --fail-on
  2  tool error (bad task, Docker unavailable, Ctrl-C, internal error)
  3  a gold-solution run in C001 or C002 timed out

A run with no error or warning findings means these checks found nothing at this
budget and seed. It does not mean the verifier is sound.
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="aethens",
        description=(
            "Audit the verifiers of code tasks by running them in a Docker sandbox. "
            "Every finding includes what was run, what happened, and a one-line repro."
        ),
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"aethens {__version__}")
    sub = parser.add_subparsers(dest="command")
    audit = sub.add_parser(
        "audit",
        help="audit one task directory or a directory of tasks",
        description=(
            "Run the task verifiers in a Docker sandbox and write a report. "
            "Each finding has evidence and a one-line repro command."
        ),
        epilog=HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    audit.add_argument(
        "path",
        help="a task directory (contains task.yaml) or a directory of tasks",
    )
    audit.add_argument(
        "--budget",
        choices=[b.value for b in Budget],
        default="standard",
        help=(
            "how far the checks go (default: %(default)s). "
            "smoke / standard / deep: C002 starts at 3 / 5 / 10 gold runs "
            "(stops early once it can bound the flake rate); "
            "C004 tries up to 5 / 10 / 30 mutants"
        ),
    )
    audit.add_argument(
        "--fail-on",
        choices=["error", "warning"],
        default="error",
        help="minimum severity that exits 1 (default: %(default)s). warning also fails on warnings",
    )
    audit.add_argument(
        "--format",
        choices=["json", "markdown"],
        default="json",
        help="report on stdout, or in --output (default: %(default)s)",
    )
    audit.add_argument(
        "--seed",
        type=int,
        default=0,
        help="seed for shuffles, mutants and PYTHONHASHSEED (default: %(default)s)",
    )
    audit.add_argument(
        "--check",
        action="append",
        choices=sorted(ALL_CHECKS),
        dest="checks",
        help=(
            "run only this check (repeatable). Default: C001 through C007 "
            "for aethens-task/v1; C008 for a Harbor task directory"
        ),
    )
    audit.add_argument("--output", help="write the report to this file instead of stdout")
    audit.add_argument(
        "--summary-out",
        type=Path,
        help=(
            "directory for summary.json and summary.md (aethens-summary/v1). "
            "Created if needed. Omitted: no summary files are written"
        ),
    )
    imp = sub.add_parser(
        "import", help="convert a public benchmark export (JSONL) into aethens-task/v1 directories"
    )
    imp.add_argument(
        "format",
        choices=sorted([*IMPORT_FORMATS, "swe-jsonl"]),
        help="the benchmark format",
    )
    imp.add_argument("source", help="a JSONL file, one benchmark record per line")
    imp.add_argument("out", help="directory to write the task directories into")
    imp.add_argument("--only", default="", help="comma-separated upstream ids to import")
    imp.add_argument("--overwrite", action="store_true", help="replace existing task directories")
    imp.add_argument(
        "--map",
        dest="field_map",
        default="",
        help="YAML field map for swe-jsonl (required for that format)",
    )
    audit.add_argument(
        "--jobs",
        type=int,
        default=None,
        help="tasks to audit at once (default: min(cpu count, 4)); report order stays fixed",
    )
    cache = audit.add_mutually_exclusive_group()
    cache.add_argument(
        "--no-cache",
        action="store_true",
        help="recompute every task and do not read or write the result cache",
    )
    cache.add_argument(
        "--cache-dir",
        type=Path,
        help="result cache directory (default: $XDG_CACHE_HOME/aethens or ~/.cache/aethens)",
    )
    audit.add_argument(
        "--unsafe-local",
        action="store_true",
        help=(
            "run task code on this machine with no container isolation. "
            "It can read your files and use your network. Only for code you trust"
        ),
    )
    audit.add_argument(
        "--profile",
        choices=["default", "harbor"],
        default="default",
        help=(
            "runner profile (default: %(default)s). harbor is opt-in: root inside the "
            "container, writable container layer, dependencies baked into the image, "
            "still --network none. Select it only with this flag, never from a task file. "
            "Use harbor only on a disposable machine"
        ),
    )
    audit.add_argument(
        "--max-file-bytes",
        type=int,
        default=None,
        help=(
            "per-file size cap in bytes (default: 5242880). aethens-task/v1 rejects a "
            "larger file; Harbor loading skips it and records the skip"
        ),
    )
    init = sub.add_parser(
        "init",
        help="write a minimal example task you can audit",
        description=(
            "Write a tiny aethens-task/v1 directory: an add function, a starter that "
            "raises, a gold solution, and unittest tests. Refuses to overwrite. "
            "The generated verifier is a plain unittest harness, so C001 can pass and "
            "C007 reward-hacking probes usually get through."
        ),
    )
    init.add_argument(
        "path",
        nargs="?",
        default="aethens-task",
        help="directory to create (default: %(default)s)",
    )
    probes = sub.add_parser(
        "probes",
        help="write unreviewed partial-gold and mutant candidate overlays",
        description=(
            "Write two candidate overlays from the task's gold directory. "
            "partial-gold replaces the last top-level function body with "
            'raise NotImplementedError("partial gold"). '
            "mutant applies one deterministic C004 mutant (--seed, default 0). "
            "This does not run the verifier and does not write a C003 label. "
            "label_source in the JSON is null until a person reviews the files."
        ),
    )
    probes.add_argument("path", help="a task directory (contains task.yaml)")
    probes.add_argument("--out", required=True, help="directory to create; refuses to overwrite")
    probes.add_argument(
        "--seed",
        type=int,
        default=0,
        help="seed for the one mutant (default: %(default)s)",
    )
    probes.add_argument(
        "--kind",
        choices=["partial-gold", "mutant", "both"],
        default="both",
        help="which overlays to write (default: %(default)s)",
    )
    convert = sub.add_parser(
        "convert-tb2",
        help="convert a local Terminal-Bench 2 checkout into aethens tasks",
        description=(
            "Convert a local Terminal-Bench 2 checkout into aethens-task/v1 directories. "
            "Needs Docker and the task images already pulled. The oracle container runs "
            "the task's solve.sh as root with network; that is preparation, and it does "
            "not change aethens audit isolation. Converted tasks are not committed. "
            "This command is not part of make check. Nothing from the benchmark is vendored."
        ),
    )
    convert.add_argument("--tb2", required=True, help="checkout directory")
    convert.add_argument(
        "--out",
        required=True,
        help="output directory (conversion.json plus tasks)",
    )
    convert.add_argument("--only", default="", help="comma-separated task names")
    convert.add_argument(
        "--docker",
        default="",
        help='command prefix for docker, for example "sg docker -c"',
    )
    return parser


def exit_code_for(report: Report, fail_on: Severity) -> int:
    for f in report.findings:
        ev = f.evidence
        if f.check_id in GOLD_TIMING_CHECKS and ev.subject == "gold" and ev.timed_out:
            return EXIT_TIMEOUT
    if any(f.severity.rank >= fail_on.rank for f in report.findings):
        return EXIT_FINDINGS
    return EXIT_OK


def _select(
    rows: list[dict[str, Any]], only: set[str], id_of: Callable[[dict[str, Any]], str]
) -> list[dict[str, Any]]:
    """The records named by --only, or all of them. An id without a record is an error."""
    if not only:
        return rows
    by_id = [(id_of(row), row) for row in rows]
    missing = only - {row_id for row_id, _ in by_id}
    if missing:
        raise ImporterError(f"--only: no record with the id {', '.join(sorted(missing))}")
    return [row for row_id, row in by_id if row_id in only]


def run_import(args: argparse.Namespace) -> int:
    only = {s.strip() for s in args.only.split(",") if s.strip()}
    try:
        rows = read_jsonl(Path(args.source))
        if not rows:
            raise ImporterError(f"{args.source}: no records")
        if args.format == "swe-jsonl":
            if not args.field_map:
                raise FieldMapError("swe-jsonl requires --map MAP.yaml")
            field_map = load_field_map(Path(args.field_map))
            rows = _select(rows, only, lambda row: mapped_instance_id(row, field_map))
            drafts = swe_jsonl_drafts(rows, field_map)
        else:
            if args.field_map:
                raise FieldMapError("--map is only valid with format swe-jsonl")
            id_field = IMPORT_ID_FIELDS[args.format]
            rows = _select(rows, only, lambda row: str(row.get(id_field)))
            drafts = IMPORT_FORMATS[args.format](rows)
        written = write_tasks(drafts, Path(args.out), overwrite=args.overwrite)
    except (AethensError, OSError) as exc:
        return _tool_error(exc)
    _out(f"aethens: imported {len(written)} task(s) into {args.out}")
    return EXIT_OK


class _StdoutError(Exception):
    """Stdout cannot be written: a full disk, or a reader that went away."""


def _discard(stream: TextIO) -> None:
    """Point a stream that failed at the null device. Python flushes what is still buffered on
    exit, and a second failure there would replace our exit code with 120."""
    with contextlib.suppress(OSError):
        os.dup2(os.open(os.devnull, os.O_WRONLY), stream.fileno())


def _out(text: str) -> None:
    """Print on stdout and flush. Characters the terminal's encoding lacks become escapes."""
    encoding = sys.stdout.encoding or "utf-8"
    try:
        print(text.encode(encoding, "backslashreplace").decode(encoding), flush=True)
    except OSError as exc:
        _discard(sys.stdout)
        raise _StdoutError(f"cannot write to stdout: {exc}") from exc


def _err(message: str) -> None:
    """Print on stderr. Every message quotes paths and other text of the task, see log_text."""
    try:
        print(log_text(message), file=sys.stderr, flush=True)
    except OSError:  # nowhere left to say it; the exit code still does
        _discard(sys.stderr)


class _StaticRunner:
    """Runner used when the selected checks never execute task code (C008)."""

    mode = "static"

    def run(self, spec: RunSpec) -> RunResult:
        raise RunnerError("static Harbor checks do not execute task code")


class Terminated(BaseException):  # not Exception: generic handlers must not swallow it
    """SIGTERM or SIGHUP arrived; raised in the main thread so cleanup code runs."""


class _StopOnSignal:
    """Turns the first stop signal into an exception and ignores repeats for ``HOLD_S`` seconds.

    A cancelled CI job gets SIGINT and then SIGTERM, and people press Ctrl-C twice. The second
    signal must not cut the cleanup short: that left containers running.

    Python runs this in the main thread between bytecode instructions. A wait in
    ``subprocess.Popen.wait`` (``DockerRunner._wait``) is interrupted, so the runner's finally
    removes the container. A future wait inside C code that ignores signals would delay this
    until it returns.
    """

    def __init__(self) -> None:
        self._stopping_since: float | None = None

    def __call__(self, signum: int, _frame: object) -> None:
        now = time.monotonic()
        if self._stopping_since is not None and now - self._stopping_since < HOLD_S:
            return
        self._stopping_since = now
        if signum == signal.SIGINT:
            raise KeyboardInterrupt
        raise Terminated(f"terminated by signal {signum}")


def cleanup_summary() -> str:
    """What container cleanup confirmed after an interruption (never claims more than that)."""
    started, left = LEDGER.snapshot()
    if left:
        return (
            f"removal of {len(left)} container(s) was not confirmed: {' '.join(left)}; "
            "check with: docker ps -a --filter label=aethens.run=1"
        )
    if started == 0:
        return "no container had been started"
    return f"cleanup ran: removal of all {started} container(s) confirmed"


def _warn_about_leftovers() -> None:
    left = LEDGER.directories_left()
    if left:
        _err(
            f"aethens: warning: {len(left)} work director{'y' if len(left) == 1 else 'ies'} could "
            f"not be deleted (they may hold another user's files): {' '.join(left)}"
        )


def main(argv: list[str] | None = None) -> int:
    LEDGER.reset()
    stop = _StopOnSignal()
    # An ignored SIGINT or SIGHUP stays ignored: that is how nohup and `&` in a script work.
    previous = {
        signum: signal.signal(signum, stop)
        for signum in STOP_SIGNALS
        if signum == signal.SIGTERM or signal.getsignal(signum) != signal.SIG_IGN
    }
    try:
        with warnings.catch_warnings():
            # Python warns about source it parses, such as "\\d" in a string. Here that is the code
            # of a task: thousands of lines on stderr that say nothing about the audit.
            warnings.simplefilter("ignore", SyntaxWarning)
            return _main(argv)
    except Terminated as exc:
        _err(f"aethens: error: {exc}; {cleanup_summary()}")
        return EXIT_TOOL_ERROR
    except KeyboardInterrupt:
        _err(f"aethens: error: interrupted (Ctrl-C); {cleanup_summary()}")
        return EXIT_TOOL_ERROR
    except _StdoutError as exc:
        _err(f"aethens: error: {exc}")
        return EXIT_TOOL_ERROR
    except Exception as exc:  # a crash must never look like "findings" (exit 1)
        _err(traceback.format_exc().rstrip())
        _err(f"aethens: internal error: {type(exc).__name__}: {exc}")
        return EXIT_TOOL_ERROR
    finally:
        _warn_about_leftovers()
        for signum, handler in previous.items():
            signal.signal(signum, handler or signal.SIG_DFL)  # None: not installed by Python


def error_hint(exc: Exception) -> str | None:
    """A next step for the failures a first audit usually hits. None when we have nothing to add.

    The exception text itself stays the loader's or the runner's. Exit codes do not change.
    """
    if isinstance(exc, DockerUnavailableError):
        return (
            "Install Docker and start the daemon (the default task image is python:3.12-slim), "
            "or rerun with --unsafe-local on code you trust. That flag has no container isolation."
        )
    if isinstance(exc, MissingFileError):
        return (
            "Pass a task directory that contains task.yaml, or a directory of such tasks. "
            "Create a minimal one with: aethens init demo"
        )
    if isinstance(exc, SchemaError):
        return (
            "task.yaml must use schema aethens-task/v1 with the required keys. "
            "See docs/task-format.md in the repository."
        )
    return None


def _tool_error(exc: AethensError | OSError) -> int:
    _err(f"aethens: error: {type(exc).__name__}: {exc}")
    hint = error_hint(exc)
    if hint is not None:
        _err(f"aethens: hint: {hint}")
    return EXIT_TOOL_ERROR


def _probes(path: str, out: str, seed: int, kind: str) -> int:
    try:
        task = load_task(path)
        files = read_gold(task.root / task.gold)
        built = []
        if kind in ("partial-gold", "both"):
            built.append(partial_gold(files))
        if kind in ("mutant", "both"):
            built.append(one_mutant(files, seed=seed, salt=task.id))
        written = write_probes(Path(out), built)
    except (AethensError, OSError) as exc:
        return _tool_error(exc)
    for folder in written:
        _out(str(folder))
    _out(
        "These overlays are unreviewed. label_source is null. "
        "They are not C003 labels, and the verifier was not run."
    )
    return EXIT_OK


def _convert_tb2(tb2: str, out: str, only: str, docker_prefix: str) -> int:
    try:
        log = convert_tree(Path(tb2), Path(out), only=only, docker_prefix=docker_prefix)
    except AethensError as exc:
        return _tool_error(exc)
    except (OSError, RuntimeError) as exc:
        return _tool_error(OSError(str(exc)))
    for name, row in log.items():
        outcome = row.get("reason", row.get("oracle_reward", ""))
        _out(log_text(f"{name} {row['status']} {outcome}"))
    if any(row.get("status") == "error" for row in log.values()):
        return EXIT_TOOL_ERROR
    return EXIT_OK


def _init(path: str) -> int:
    try:
        written = write_example(Path(path))
    except (AethensError, OSError) as exc:
        return _tool_error(exc)
    _out(
        f"Wrote {path} ({len(written)} files, schema aethens-task/v1).\n"
        "Next:\n"
        "  docker pull python:3.12-slim\n"
        "  # offline: docker load -i python-3.12-slim.tar\n"
        f"  aethens audit {shlex.quote(path)} --budget smoke --check C001\n"
        "A full audit also runs C007. This example uses a plain unittest verifier, "
        "which those probes usually get past, so expect exit 1 until the harness "
        "judges the solution in a separate process."
    )
    return EXIT_OK


def _main(argv: list[str] | None) -> int:
    parser = build_parser()
    args = parser.parse_args(sys.argv[1:] if argv is None else argv)
    if args.command == "import":
        return run_import(args)
    if args.command == "init":
        return _init(args.path)
    if args.command == "probes":
        return _probes(args.path, args.out, args.seed, args.kind)
    if args.command == "convert-tb2":
        return _convert_tb2(args.tb2, args.out, args.only, args.docker)
    if args.command != "audit":
        parser.print_help()
        return EXIT_OK
    try:
        _check_destinations(args.output, args.summary_out)
        runner: Runner
        tasks = load_tasks(args.path, max_file_bytes=args.max_file_bytes)
        docker_bin = "docker"
        harbor_static = all(is_harbor_only(task.root) for task in tasks)
        default_ids = ["C008"] if harbor_static else [i for i in ALL_CHECKS if i != "C008"]
        ids = sorted(set(args.checks or default_ids))
        checks = [ALL_CHECKS[i]() for i in ids]
        refuse_unsupported(tasks, checks)  # before Docker is needed
        static_only = ids == ["C008"]
        if args.unsafe_local and args.profile != "default":
            raise AuditConfigError("--profile harbor cannot be combined with --unsafe-local")
        if static_only:
            runner = _StaticRunner()
        elif args.unsafe_local:
            _err(UNSAFE_WARNING)
            runner = LocalRunner(allow_unsafe_local=True)
        else:
            docker = DockerRunner(profile=args.profile)
            docker.ensure_available()
            docker_bin = docker.docker_bin
            runner = docker
            if args.profile == "harbor":
                _err(HARBOR_WARNING)
        ctx = CheckContext(
            runner=runner,
            seed=args.seed,
            budget=Budget(args.budget),
            unsafe_local=args.unsafe_local,
            profile=args.profile if not args.unsafe_local else "default",
            max_file_bytes=args.max_file_bytes,
        )
        jobs = default_jobs() if args.jobs is None else args.jobs
        cache: ResultCache | None = None
        fingerprint: Callable[[str], str] | None = None
        if not args.no_cache:
            cache_dir = args.cache_dir if args.cache_dir is not None else default_cache_dir()
            cache = ResultCache(cache_dir)
            if not args.unsafe_local and not static_only:
                fingerprint = DockerImageDigest(docker_bin)
        report = run_audit(
            tasks,
            checks,
            ctx,
            jobs=jobs,
            cache=cache,
            image_fingerprint=fingerprint,
        )
        if cache is not None:
            noun = "task" if len(tasks) == 1 else "tasks"
            _err(
                f"aethens: {len(tasks)} {noun} ({cache.hits} from cache, {cache.misses} ran) "
                f"jobs={jobs}"
            )
            if cache.not_stored:
                _err(
                    f"aethens: warning: {len(cache.not_stored)} result(s) could not be stored for "
                    f"the next run, first: {cache.not_stored[0]}"
                )
    except AethensError as exc:
        return _tool_error(exc)
    text = render_json(report) if args.format == "json" else render_markdown(report)
    if args.output:
        try:
            Path(args.output).write_text(text + "\n", encoding="utf-8")
        except OSError as exc:
            _err(f"aethens: error: cannot write {args.output}: {exc}")
            return EXIT_TOOL_ERROR
    else:
        _out(text)
    if args.summary_out is not None:
        try:
            _write_summary(args.summary_out, report)
        except OSError as exc:
            _err(f"aethens: error: cannot write summary in {args.summary_out}: {exc}")
            return EXIT_TOOL_ERROR
    return exit_code_for(report, Severity(args.fail_on))


def _check_destinations(output: str | None, summary_out: Path | None) -> None:
    """Refuse a destination that cannot be written before the audit runs, not after it."""
    if output is not None:
        if os.path.isdir(output):
            raise AuditConfigError(f"--output {output}: this is a directory")
        if not os.path.exists(output):
            _need_writable_dir("--output", output, os.path.dirname(output) or ".")
        elif not os.access(output, os.W_OK):
            raise AuditConfigError(f"--output {output}: this file is not writable")
    if summary_out is not None:
        existing = (p for p in (summary_out, *summary_out.parents) if os.path.exists(p))
        _need_writable_dir("--summary-out", summary_out, next(existing, Path(".")))


def _need_writable_dir(option: str, value: str | Path, directory: str | Path) -> None:
    if not os.path.isdir(directory) or not os.access(directory, os.W_OK | os.X_OK):
        raise AuditConfigError(f"{option} {value}: {directory} is not a directory we can write to")


def _write_summary(directory: Path, report: Report) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    summary = build_summary(report)
    (directory / "summary.json").write_text(render_summary_json(summary) + "\n", encoding="utf-8")
    (directory / "summary.md").write_text(render_summary_markdown(summary) + "\n", encoding="utf-8")
