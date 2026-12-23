"""Run checks over tasks and assemble a Report. Library code: no printing, no exit codes."""

from __future__ import annotations

import contextlib
import os
import signal
import threading
import time
import types
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import replace
from datetime import UTC, datetime

from aethens import __version__
from aethens._signals import STOP_SIGNALS, hold_signals
from aethens.cache import ResultCache, cache_key, task_environment
from aethens.checks.base import Check, CheckContext, repro
from aethens.errors import (
    AethensError,
    AuditConfigError,
    RunCancelledError,
    UncacheableTaskError,
)
from aethens.models import Coverage, Finding, Report, Task
from aethens.runner import Runner, RunResult, RunSpec

# One task's checks share a check instance with the other workers. run() must not mutate self.
_TaskPart = tuple[tuple[Finding, ...], tuple[Coverage, ...]]


def default_jobs() -> int:
    """How many tasks ``--jobs`` runs at once when the flag is omitted.

    Capped at 4, the worker count the bench already uses (D-035). Each task may start a
    container limited to 1 GiB, so the default stays small; pass ``--jobs`` to raise it.
    """
    return max(1, min(os.cpu_count() or 1, 4))


def run_audit(
    tasks: Sequence[Task],
    checks: Sequence[Check],
    ctx: CheckContext,
    *,
    jobs: int = 1,
    cache: ResultCache | None = None,
    image_fingerprint: Callable[[str], str] | None = None,
) -> Report:
    """Audit every task with every check.

    ``jobs`` is how many tasks run at once. The default is 1, so existing callers stay
    sequential (the bench has its own pool and must not gain a second one). Findings and
    coverage are concatenated in input task order, then check order. That order does not
    depend on which task finishes first. Each task still calls the same runner: its own
    disposable copy and its own container or process group. Nothing here changes Docker flags.

    ``cache`` stores one entry per task after that task's checks all finish. Pass
    ``image_fingerprint`` when the runner mode is ``docker`` (see
    :class:`aethens.cache.DockerImageDigest`). ``started_at`` and ``duration_s`` describe this
    call, including cache hits, not the wall time of the original cached executions.
    """
    if isinstance(jobs, bool) or not isinstance(jobs, int) or jobs < 1:
        raise AuditConfigError(f"jobs must be an integer >= 1, got {jobs!r}")
    refuse_unsupported(tasks, checks)
    started = datetime.now(UTC).replace(microsecond=0).isoformat()
    t0 = time.monotonic()
    parts = _run_tasks(tasks, checks, ctx, jobs, cache, image_fingerprint)
    findings = tuple(finding for found, _covered in parts for finding in found)
    coverage = tuple(item for _found, covered in parts for item in covered)
    return Report(
        tool_version=__version__,
        task_ids=tuple(task.id for task in tasks),
        checks_run=tuple(check.id for check in checks),
        budget=ctx.budget,
        seed=ctx.seed,
        findings=findings,
        coverage=coverage,
        started_at=started,
        duration_s=round(time.monotonic() - t0, 3),
    )


def refuse_unsupported(tasks: Sequence[Task], checks: Sequence[Check]) -> None:
    """Raise when a check can say nothing about one of the tasks, because of the task's format.

    Its silence would read as a clean result, and its findings would be about the format.
    """
    for task in tasks:
        for check in checks:
            reason = check.unsupported(task)
            if reason is not None:
                raise AuditConfigError(
                    f"{check.id} cannot check {task.id}: {reason}. "
                    "Audit Harbor directories and aethens-task/v1 tasks in separate runs."
                )


class _StoppableRunner:
    """The audit's runner, plus its cancel event: an interrupt stops the runs in flight.

    Without it, leaving the pool waits for every remaining run of every task already started.
    That took longer than the grace period of ``docker stop`` or a CI cancel, and the SIGKILL
    that follows leaves the containers running.
    """

    def __init__(self, inner: Runner, cancel: threading.Event) -> None:
        self.mode = inner.mode
        self._inner = inner
        self._cancel = cancel

    def run(self, spec: RunSpec) -> RunResult:
        if self._cancel.is_set():
            raise RunCancelledError("the audit was interrupted; no further run is started")
        return self._inner.run(replace(spec, cancel=self._cancel))


def _run_tasks(
    tasks: Sequence[Task],
    checks: Sequence[Check],
    ctx: CheckContext,
    jobs: int,
    cache: ResultCache | None,
    image_fingerprint: Callable[[str], str] | None,
) -> list[_TaskPart]:
    # Set on a stop signal and on any interrupt out of the pool. A task still inside _execute when
    # this is set must not be cached: a terminal SIGINT is delivered to the whole process group, so
    # a verifier can die with KeyboardInterrupt and look like an ordinary failure (false C002).
    cancel = threading.Event()
    ctx = replace(ctx, runner=_StoppableRunner(ctx.runner, cancel))
    with _note_interrupts(cancel):
        if jobs == 1 or len(tasks) <= 1:
            try:
                return [
                    _audit_one(task, checks, ctx, cache, image_fingerprint, cancel)
                    for task in tasks
                ]
            except BaseException as exc:
                # KeyboardInterrupt and SIGTERM's Terminated are not Exception. A check or
                # runner error is: the sibling that already finished may still be cached.
                if not isinstance(exc, Exception):
                    cancel.set()
                raise
        # Threads: a task spends its time waiting on the runner. Each run already has its own
        # work directory and container name (DockerRunner) or process group (LocalRunner).
        pool = ThreadPoolExecutor(max_workers=min(jobs, len(tasks)), thread_name_prefix="aethens")
        futures: list[Future[_TaskPart]] = []
        try:
            futures = [
                pool.submit(_audit_one, task, checks, ctx, cache, image_fingerprint, cancel)
                for task in tasks
            ]
            # result() in submission order, so completion order cannot change the report.
            return [fut.result() for fut in futures]
        except BaseException as exc:
            # Same rule as the sequential path: only an interrupt drops in-flight results.
            if not isinstance(exc, Exception):
                cancel.set()
            for fut in futures:
                fut.cancel()
            raise
        finally:
            # Wait for tasks already in the pool so each runner's finally still removes its
            # container. After an ordinary error those tasks finish all their checks, and may be
            # cached. After an interrupt ``cancel`` stops their current runs, so the wait is one
            # cleanup. A further signal must not end the wait early, or containers stay behind.
            # Not-yet-started tasks were cancelled. Their results are not cached (D-068).
            with hold_signals(cancel.set):
                pool.shutdown(wait=True, cancel_futures=True)


@contextlib.contextmanager
def _note_interrupts(cancel: threading.Event) -> Iterator[None]:
    """Set ``cancel`` as soon as the main thread sees a stop signal, then run the usual handler.

    Only signals that already have a Python handler are watched. The default action of SIGTERM
    and SIGHUP is not changed for a library caller.
    """
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    previous: dict[int, Callable[[int, types.FrameType | None], object]] = {}

    def handler(signum: int, frame: types.FrameType | None) -> None:
        cancel.set()
        previous[signum](signum, frame)

    for signum in STOP_SIGNALS:
        usual = signal.getsignal(signum)
        if callable(usual):
            previous[signum] = usual
            signal.signal(signum, handler)
    try:
        yield
    finally:
        for number, usual in previous.items():
            signal.signal(number, usual)


def _audit_one(
    task: Task,
    checks: Sequence[Check],
    ctx: CheckContext,
    cache: ResultCache | None,
    image_fingerprint: Callable[[str], str] | None,
    cancel: threading.Event,
) -> _TaskPart:
    if cache is None:
        return _execute(task, checks, ctx)
    environment = task_environment(task, ctx, image_fingerprint)
    try:
        key = cache_key(task, checks, ctx, environment=environment)
    except UncacheableTaskError as exc:
        cache.note_uncacheable(f"{task.id}: {exc}")
        return _execute(task, checks, ctx)
    hit = cache.get(key, task.id)
    if hit is not None:
        found, covered = hit
        return _refresh_repro(found, task, ctx), covered
    found, covered = _execute(task, checks, ctx)
    # Checked after the runs return: an interrupt during them must not be stored.
    if not cancel.is_set():
        try:
            if cache_key(task, checks, ctx, environment=environment) == key:
                cache.put(key, task.id, found, covered)
            else:
                cache.note_not_stored(f"{task.id}: its files changed during the audit")
        except AethensError as exc:  # the result is good, only the next run cannot reuse it
            cache.note_not_stored(f"{task.id}: {exc}")
    return found, covered


def _execute(task: Task, checks: Sequence[Check], ctx: CheckContext) -> _TaskPart:
    findings: list[Finding] = []
    coverage: list[Coverage] = []
    for check in checks:
        found, covered = check.run_with_coverage(task, ctx)
        findings.extend(found)
        coverage.extend(covered)
    return tuple(findings), tuple(coverage)


def _refresh_repro(
    findings: tuple[Finding, ...], task: Task, ctx: CheckContext
) -> tuple[Finding, ...]:
    """Repro paths depend on the working directory. Recompute them on a cache hit."""
    return tuple(replace(finding, repro=repro(task, finding.check_id, ctx)) for finding in findings)
