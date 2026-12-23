"""Docker runner: the default and the only mode that isolates task code from the host.

Every default run uses: --network none, memory and memory-swap limits (no swap), --cpus,
--pids-limit,
a read-only root filesystem with a size-limited tmpfs on /tmp, --cap-drop ALL,
--security-opt no-new-privileges, a non-root user, --pull never, and a bind mount of a disposable
copy of the task as /work. The opt-in ``harbor`` profile (CLI ``--profile harbor`` only) keeps
--network none, the resource limits, --cap-drop ALL, no-new-privileges and --pull never, and
instead runs as root with a writable container layer. Dependencies must already be in the image.
The container is always removed and the copy always deleted, including
on timeouts, exceptions and SIGINT, SIGTERM or SIGHUP. After SIGKILL, a helper process does it
(``runner.reaper``). The docker CLI is called with argument lists only.

``/work`` is a host directory, so no Docker flag limits what is written there. ``runner.disk`` looks
at it while the verifier runs, and a run that fills the disk is stopped.

Timeout accounting (D-064): ``timeout_s`` limits the verifier's run time inside the container, not
the time ``docker run`` spends creating, starting and tearing the container down. Under heavy host
load that overhead alone reached 20+ seconds and turned fast, passing verifiers into timeouts. The
runner polls the daemon until the container is running, then waits ``timeout_s`` of host-monotonic
time from that observation (never longer than ``timeout_s + STARTUP_GRACE_S`` from launch). After a
normal exit, a container whose daemon-recorded run time (FinishedAt - StartedAt) exceeds
``timeout_s`` is still reported as timed out, but that daemon delta is capped by the host-monotonic
time during which the container was observed running. Create time, teardown time and a forward
clock jump therefore cannot invent a timeout (D-064).
"""

from __future__ import annotations

import contextlib
import json
import os
import re
import stat
import subprocess
import tempfile
import threading
import time
import uuid
from collections.abc import Mapping
from dataclasses import replace
from datetime import datetime
from pathlib import Path
from typing import NamedTuple

from aethens._signals import hold_signals
from aethens.errors import ContainerStartError, DockerUnavailableError, RunnerError
from aethens.runner.base import (
    CANCEL_POLL_S,
    RunResult,
    RunSpec,
    TailPump,
    raise_if_cancelled,
    run_quiet,
    validate_env,
    validate_image,
)
from aethens.runner.disk import DiskGuard
from aethens.runner.reaper import reaper_for
from aethens.runner.workdir import build_workdir, remove_tree

NOBODY = "65534:65534"
# Extra wall time allowed for container creation, start and teardown on a loaded host (D-064).
STARTUP_GRACE_S = 60.0
# The docker CLI adds the "proxies" of ~/.docker/config.json, password included, to the environment
# of every container, unless the variable is set explicitly. There is no network to use them on.
_PROXY_NAMES = ("HTTP_PROXY", "HTTPS_PROXY", "FTP_PROXY", "NO_PROXY", "ALL_PROXY")
_NO_PROXIES = {spelled: "" for name in _PROXY_NAMES for spelled in (name, name.lower())}
# How often to re-ask the daemon while the container has not started yet or is tearing down, and
# how often to look at the disk.
POLL_S = 0.5
# How long an interrupted run waits for a container that the daemon is still creating.
CREATE_GRACE_S = 5.0
_TS = re.compile(r"^(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.(\d+))?(Z|[+-]\d\d:\d\d)$")


def parse_docker_time(value: str) -> float | None:
    """Parse a Docker RFC 3339 timestamp (nanosecond precision) to epoch seconds; None if unset."""
    m = _TS.match(value or "")
    if m is None or m.group(1).startswith("0001-"):
        return None
    frac = (m.group(2) or "0")[:6].ljust(6, "0")
    zone = "+00:00" if m.group(3) == "Z" else m.group(3)
    try:
        return datetime.fromisoformat(f"{m.group(1)}.{frac}{zone}").timestamp()
    except ValueError:
        return None


def in_container_seconds(state: Mapping[str, object] | None) -> float | None:
    """FinishedAt - StartedAt from a container State, both on the daemon's clock."""
    if not state:
        return None
    start = parse_docker_time(str(state.get("StartedAt", "")))
    end = parse_docker_time(str(state.get("FinishedAt", "")))
    if start is None or end is None or end < start:
        return None
    return end - start


def observed_run_upper_s(last_absent: float, stopped_at: float | None, now: float) -> float:
    """Host-monotonic upper bound on how long the container can have been running.

    ``last_absent`` is the last moment it was observed not running (launch, if the first look
    already saw it running). Once it is observed stopped, ``stopped_at`` freezes the bound so
    later teardown does not count.
    """
    end = now if stopped_at is None else stopped_at
    return max(0.0, end - last_absent)


def _container_phase(state: Mapping[str, object] | None) -> str:
    """``running``, ``stopped``, ``absent`` or ``unknown`` from a ``docker inspect`` State.

    ``running`` requires Status running and a real StartedAt. ``absent`` means the state object
    describes a container that has not started (``created`` and anything else that is not
    running or stopped). A missing state is not ``absent``: the caller has to tell "no such
    container" apart from an inspect that failed.
    """
    if not state:
        return "unknown"
    status = str(state.get("Status", ""))
    if status in ("exited", "dead", "removing"):
        return "stopped"
    started = parse_docker_time(str(state.get("StartedAt", "")))
    if status == "running" and started is not None:
        return "running"
    return "absent"


def capped_in_container_seconds(
    state: Mapping[str, object] | None, running_upper_s: float
) -> float | None:
    """Daemon in-container time, never larger than ``running_upper_s`` (D-064).

    ``running_upper_s`` must be the host-monotonic time the container could have been running,
    not the full ``docker run`` wall time. Capping by total wall time still counts create and
    teardown: a slow start or teardown longer than ``timeout_s``, plus a forward clock jump or a
    bogus FinishedAt/StartedAt pair, marks a fast verifier as timed out (exit code ``None``).
    """
    ran = in_container_seconds(state)
    if ran is None:
        return None
    return min(ran, max(running_upper_s, 0.0))


class CleanupLedger:
    """Which containers this process started and whether their removal was confirmed, plus work
    directories that could not be deleted.

    Read by the CLI after SIGTERM or Ctrl-C so its message states what cleanup actually did.
    Every update and the summary read go through ``_lock`` so a reader never sees ``started``
    and ``unconfirmed`` from different moments. It is re-entrant because the SIGTERM handler
    raises in the main thread: if that ever unwinds while the main thread holds the lock, the
    CLI's own summary read on the same thread must not deadlock.
    """

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self.started = 0
        self.unconfirmed: set[str] = set()
        self._directories: set[str] = set()

    def reset(self) -> None:
        with self._lock:
            self.started = 0
            self.unconfirmed.clear()
            self._directories.clear()

    def pending(self, name: str) -> None:
        """``name`` may exist from now on until a removal is confirmed."""
        with self._lock:
            self.unconfirmed.add(name)

    def mark_started(self) -> None:
        """The ``docker run`` process exists (Popen succeeded)."""
        with self._lock:
            self.started += 1

    def confirm_absent(self, name: str) -> None:
        """``name`` is known not to exist: removed, or never created."""
        with self._lock:
            self.unconfirmed.discard(name)

    def snapshot(self) -> tuple[int, list[str]]:
        """``(started, sorted unconfirmed names)`` read together under the lock."""
        with self._lock:
            return self.started, sorted(self.unconfirmed)

    def left_behind(self, directory: Path) -> None:
        """``directory`` could not be deleted, for example because it holds another user's files."""
        with self._lock:
            self._directories.add(str(directory))

    def directories_left(self) -> list[str]:
        with self._lock:
            return sorted(self._directories)


LEDGER = CleanupLedger()


_PROFILES = ("default", "harbor")
# Harbor profile (D-084 option (a), OD6): root inside the container, writable layer,
# dependencies already in the image. Network stays off.
HARBOR_USER = "0:0"


class _Waited(NamedTuple):
    exited: bool  # docker run returned on its own, before any limit
    running_upper_s: float  # see observed_run_upper_s
    ran: bool  # the container was observed running or stopped
    stopped: bool  # it was observed stopped
    disk_exceeded: bool = False  # it wrote too much, so it has to be killed


class DockerRunner:
    mode = "docker"

    def __init__(
        self,
        docker_bin: str = "docker",
        tmp_root: Path | None = None,
        profile: str = "default",
    ) -> None:
        if profile not in _PROFILES:
            raise RunnerError(
                f"unknown runner profile {profile!r}; expected one of: {', '.join(_PROFILES)}"
            )
        self.docker_bin = docker_bin
        self.tmp_root = tmp_root
        self.profile = profile
        self.mode = "docker" if profile == "default" else "docker-harbor"
        self._checked = False

    # --- availability -------------------------------------------------------------------------

    def ensure_available(self) -> None:
        try:
            r = run_quiet([self.docker_bin, "version", "--format", "{{.Server.Version}}"], 30)
        except (FileNotFoundError, PermissionError, subprocess.TimeoutExpired) as exc:
            raise DockerUnavailableError(f"docker CLI not usable: {exc}") from exc
        if r.returncode != 0:
            raise DockerUnavailableError(f"docker daemon not reachable: {r.stderr.strip()[:300]}")
        self._checked = True

    # --- argv ---------------------------------------------------------------------------------

    def _user(self) -> str:
        if self.profile == "harbor":
            return HARBOR_USER
        uid, gid = os.getuid(), os.getgid()
        if uid == 0 or gid == 0:
            return NOBODY
        return f"{uid}:{gid}"

    def build_argv(self, spec: RunSpec, workdir: Path, name: str) -> list[str]:
        validate_image(spec.image)
        validate_env(spec.env)
        if "," in str(workdir) or "=" in str(workdir):
            raise RunnerError(f"work directory path not usable in --mount: {workdir}")
        lim = spec.limits
        env = {
            "HOME": "/tmp",  # noqa: S108 - container tmpfs
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONUNBUFFERED": "1",
            **_NO_PROXIES,
            **spec.env,
        }
        argv = [
            self.docker_bin,
            "run",
            "--name",
            name,
            "--label",
            "aethens.run=1",
            "--pull",
            "never",
            "--network",
            "none",
            # The attached output is all that is read. The default driver also writes it to a file
            # on the host, without any limit.
            "--log-driver",
            "none",
            "--memory",
            f"{lim.memory_mb}m",
            "--memory-swap",
            f"{lim.memory_mb}m",
            "--cpus",
            f"{lim.cpus}",
            "--pids-limit",
            str(lim.pids),
        ]
        # Default sandbox: read-only root. Harbor profile (OD6): writable container layer
        # so Harbor verifiers can write /logs and other root paths. --network none stays.
        if self.profile != "harbor":
            argv.append("--read-only")
        argv += [
            "--tmpfs",
            f"/tmp:rw,nosuid,nodev,size={lim.tmpfs_mb}m",  # noqa: S108 - container tmpfs
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--user",
            self._user(),
            "--mount",
            f"type=bind,src={workdir},dst=/work",
            "--workdir",
            "/work",
        ]
        for k in sorted(env):
            argv += ["-e", f"{k}={env[k]}"]
        # Clear the image ENTRYPOINT so the explicit verifier argv runs. Images such as
        # bigcodebench/bigcodebench-evaluate set ENTRYPOINT to their own evaluator, which
        # would otherwise intercept the command and crash before tests run. Isolation
        # flags above are unchanged.
        argv += ["--entrypoint", ""]
        argv.append(spec.image)
        argv += list(spec.command)
        return argv

    # --- helpers ------------------------------------------------------------------------------

    def _read_state(self, name: str) -> tuple[dict[str, object] | None, bool]:
        """Return ``(state, absent)``. ``absent`` is True only for "no such container"."""
        try:
            r = run_quiet([self.docker_bin, "inspect", "--format", "{{json .State}}", name], 60)
        except subprocess.TimeoutExpired as exc:
            raise RunnerError(f"docker inspect {name} did not answer within 60 s") from exc
        except OSError as exc:
            raise RunnerError(f"docker inspect {name} could not run: {exc}") from exc
        if r.returncode != 0:
            # Docker 29 says "no such object"; older engines say "no such container".
            err = r.stderr.lower()
            return None, "no such container" in err or "no such object" in err
        try:
            state = json.loads(r.stdout)
        except (ValueError, RecursionError) as exc:
            raise RunnerError(f"docker inspect {name} returned {r.stdout[:200]!r}") from exc
        return (state, False) if isinstance(state, dict) else (None, False)

    def _inspect(self, name: str) -> dict[str, object] | None:
        state, _absent = self._read_state(name)
        return state

    def _phase(self, name: str) -> str:
        """``running``, ``stopped``, ``absent`` or ``unknown`` for the named container.

        ``absent`` is only a positive "not running" answer (no such container, or a state that
        has not started). A daemon error is ``unknown`` and must not move the pre-start mark:
        doing so would hide a verifier that ran through the inspect failures.
        """
        state, absent = self._read_state(name)
        if absent:
            return "absent"
        if state is None:
            return "unknown"
        return _container_phase(state)

    def _remove(self, name: str) -> bool:
        # Retry with backoff: removal right after a kill, or on a loaded daemon, can race
        # ("removal ... is already in progress"); a container left behind is a cleanup bug.
        for attempt in range(6):
            try:
                r = run_quiet([self.docker_bin, "rm", "-f", "-v", name], 60)
            except subprocess.TimeoutExpired:
                continue
            except OSError:
                return False  # the docker CLI is gone; the copy must still be deleted
            err = r.stderr.lower()
            # Docker 29's inspect says "no such object"; rm still says "no such container".
            if r.returncode == 0 or "no such container" in err or "no such object" in err:
                return True
            time.sleep(0.5 * (attempt + 1))
        return False

    # --- run ----------------------------------------------------------------------------------

    def run(self, spec: RunSpec) -> RunResult:
        raise_if_cancelled(spec)
        if not self._checked:
            self.ensure_available()
        name = f"aethens-{uuid.uuid4().hex[:16]}"
        reaper = reaper_for(self.docker_bin)
        other_user = self._user() != f"{os.getuid()}:{os.getgid()}"
        tmp = Path(tempfile.mkdtemp(prefix="aethens-run-", dir=self.tmp_root))
        work = tmp / "work"
        try:
            reaper.watch(name, tmp)
            work.mkdir()
            build_workdir(spec.layers, work)
            if other_user:
                # The container's user has no capabilities, root included, so it needs the
                # permission bits to write to files that belong to us.
                _open_up(work)
            argv = self.build_argv(spec, work, name)
            return self._execute(spec, argv, name, DiskGuard(work, spec.limits))
        finally:
            with hold_signals():
                removed = self._remove(name)
                if removed:
                    LEDGER.confirm_absent(name)
                    if other_user and _has_directories_of_others(work):
                        self._give_back(spec, tmp)
                if not remove_tree(tmp, repair=removed):
                    LEDGER.left_behind(tmp)
                if removed:
                    reaper.release(name)

    def _give_back(self, spec: RunSpec, tmp: Path) -> None:
        """Have the container's user open up the directories that it left in the work directory.

        A verifier that runs as root (harbor profile) leaves directories, such as pytest's cache,
        that a normal user cannot empty. One more container, with the same image and the same
        limits, changes their mode. If the image has no chmod, the ledger reports the rest.
        """
        name = f"aethens-{uuid.uuid4().hex[:16]}"
        chmod = replace(
            spec, command=("chmod", "-R", "a+rwX", "/work"), env={}, timeout_s=60.0, cancel=None
        )
        work = tmp / "work"
        reaper = reaper_for(self.docker_bin)
        reaper.watch(name, tmp)
        try:
            argv = self.build_argv(chmod, work, name)
            self._execute(chmod, argv, name, DiskGuard(work, spec.limits))
        except (RunnerError, OSError):
            return
        finally:
            if self._remove(name):
                LEDGER.confirm_absent(name)
                reaper.release(name)

    def _execute(self, spec: RunSpec, argv: list[str], name: str, disk: DiskGuard) -> RunResult:
        limit = spec.limits.max_output_bytes
        start = time.monotonic()
        # Pending before Popen, so a signal that lands once the docker CLI runs can never
        # leave a live container unlisted. Counted as started only after Popen succeeds: a
        # docker CLI that never ran created nothing, and _remove treats "No such container"
        # as success, so counting it would report "removal of all N container(s) confirmed".
        LEDGER.pending(name)  # until run()'s finally confirms the removal
        proc: subprocess.Popen[bytes] | None = None
        try:
            # Held: a signal between the fork and the assignment would lose the docker CLI, which
            # then creates its container after _remove found nothing to remove. The signal is
            # raised at the end of the block, so the block has to be inside the try.
            with hold_signals():
                try:
                    proc = subprocess.Popen(  # noqa: S603 - argument list, never a shell
                        argv,
                        stdin=subprocess.DEVNULL,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                    )
                except OSError:
                    LEDGER.confirm_absent(name)  # the docker CLI never ran, so nothing exists
                    raise
                LEDGER.mark_started()
            assert proc.stdout is not None and proc.stderr is not None
            out, err = TailPump(proc.stdout, limit), TailPump(proc.stderr, limit)
            waited = self._wait(proc, name, spec, start, disk)
            if not waited.exited:
                with contextlib.suppress(OSError, subprocess.TimeoutExpired):
                    run_quiet([self.docker_bin, "kill", name], 60)
            try:
                proc.wait(timeout=30)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        finally:
            with hold_signals():
                if proc is not None and proc.poll() is None:
                    self._end_cli(proc, name)
        # Ctrl-C reaches the docker CLI too, which passes it on to the verifier: not a verdict.
        raise_if_cancelled(spec)
        duration = time.monotonic() - start
        out.join()
        err.join()
        stdout, t1 = out.result()
        stderr, t2 = err.result()
        state = self._inspect(name)
        started = waited.ran or (
            state is not None and str(state.get("StartedAt", "")) > "0001-01-01T00:00:00Z"
        )
        if not started:
            # Also when the wait ran into its limit: a container that never ran has no verdict.
            ending = (
                f"docker exit {proc.returncode}" if waited.exited else f"after {duration:.0f} s"
            )
            raise ContainerStartError(
                f"container for image {spec.image!r} did not start "
                f"({ending}): {stderr.strip()[-500:]}"
                + (
                    f" -- try: docker pull {spec.image} (or docker load a saved image)"
                    if "No such image" in stderr
                    else ""
                )
            )
        if waited.exited:
            self._require_agreement(name, state, proc.returncode, stderr)
        elif waited.stopped:
            # The verifier finished in time; only the docker CLI did not come back.
            raise RunnerError(
                f"container {name} stopped, but docker run did not return within {duration:.0f} s"
            )
        timed_out = not waited.exited and not waited.disk_exceeded
        ran = capped_in_container_seconds(state, waited.running_upper_s)
        if not timed_out and ran is not None and ran > spec.timeout_s:
            # It exited by itself, but only after running longer than its timeout (D-064).
            timed_out = True
        oom = bool(state and state.get("OOMKilled"))
        code = None if timed_out else proc.returncode
        return RunResult(
            exit_code=code,
            timed_out=timed_out,
            oom_killed=oom,
            stdout_tail=stdout,
            stderr_tail=stderr,
            duration_s=round(duration, 3),
            truncated=t1 or t2,
            mode=self.mode,
            argv=tuple(argv),
            disk_exceeded=waited.disk_exceeded,
        )

    def _end_cli(self, proc: subprocess.Popen[bytes], name: str) -> None:
        """Kill the docker CLI of an interrupted run, once its container exists.

        While the daemon is still creating the container, ``_remove`` would find nothing, and the
        container would be left behind.
        """
        deadline = time.monotonic() + CREATE_GRACE_S
        try:
            with contextlib.suppress(RunnerError):  # the daemon does not answer
                while proc.poll() is None and time.monotonic() < deadline:
                    if self._inspect(name) is not None:
                        break
                    time.sleep(0.05)
        finally:
            proc.kill()
            proc.wait()

    def _require_agreement(
        self, name: str, state: Mapping[str, object] | None, code: int, stderr: str
    ) -> None:
        """Raise unless the container itself ended with the docker CLI's exit code.

        The CLI's code is the verdict, but the CLI can also die, or report a daemon error, while
        the verifier is still running. A verifier that itself exits 125 agrees, so it still counts
        as a verifier failure (review item O3, OD12).
        """
        problem = _disagreement(state, code)
        if problem is None:
            return
        time.sleep(POLL_S)  # the daemon may still be recording the exit
        problem = _disagreement(self._inspect(name), code)
        if problem is not None:
            raise RunnerError(
                f"docker run exited {code}, but {problem}, so this run has no verdict: "
                f"{stderr.strip()[-300:]}"
            )

    def _wait(
        self,
        proc: subprocess.Popen[bytes],
        name: str,
        spec: RunSpec,
        t0: float,
        disk: DiskGuard,
    ) -> _Waited:
        """Wait for ``docker run`` to exit, up to the timeout, the hard cap or a filled disk.

        ``running_upper_s`` is a host-monotonic upper bound on verifier run time: time before the
        container was observed running and time after it was observed stopped do not count (D-064).
        The kill clock starts when the container is first observed running and uses the monotonic
        clock only, so a daemon clock step cannot shorten ``timeout``. The hard cap remains
        ``timeout + STARTUP_GRACE_S`` from launch. The first observation can be up to ``POLL_S``
        late, so a verifier may run that much past ``timeout`` before it is killed; the post-exit
        check still flags a daemon run time over ``timeout`` when the observed window agrees.
        """
        timeout = spec.timeout_s
        longest_wait = CANCEL_POLL_S if spec.cancel is not None else float("inf")
        hard = t0 + timeout + STARTUP_GRACE_S
        # The container cannot be running before launch. The first poll may already see it
        # running, in which case this stays at ``t0`` and the bound includes that short gap.
        last_absent = t0
        running_mark: float | None = None
        stopped_at: float | None = None

        def waited(now: float, *, exited: bool, disk_exceeded: bool = False) -> _Waited:
            return _Waited(
                exited=exited,
                disk_exceeded=disk_exceeded,
                running_upper_s=observed_run_upper_s(last_absent, stopped_at, now),
                ran=running_mark is not None or stopped_at is not None,
                stopped=stopped_at is not None,
            )

        while True:
            raise_if_cancelled(spec)
            now = time.monotonic()
            if now >= hard:
                return waited(now, exited=False)
            if running_mark is not None and now - running_mark >= timeout:
                return waited(now, exited=False)
            if stopped_at is not None:
                # Verifier already stopped. Wait out teardown until the client exits or the
                # hard cap, without letting that wait grow the in-container bound.
                wait_for = hard - now
            else:
                # Keep polling after the container is running so a stop is observed even when
                # `docker run` is slow to return. Waiting out the rest of timeout_s without
                # looking lets teardown count as verifier time and marks a fast run timed out.
                wait_for = min(POLL_S, hard - now)
                if running_mark is not None:
                    wait_for = min(wait_for, timeout - (now - running_mark))
            try:
                proc.wait(timeout=max(min(wait_for, longest_wait), 0.05))
            except subprocess.TimeoutExpired:
                now = time.monotonic()
            else:
                return waited(time.monotonic(), exited=True)
            if stopped_at is not None:
                continue
            if disk.exceeded():
                return waited(now, exited=False, disk_exceeded=True)
            if now >= hard or (running_mark is not None and now - running_mark >= timeout):
                return waited(now, exited=False)
            try:
                kind = self._phase(name)
            except RunnerError:
                kind = "unknown"  # the daemon is too busy to answer; ask again shortly
            if kind == "running" and running_mark is None:
                running_mark = now
            elif kind == "stopped":
                stopped_at = now
            elif kind == "absent" and running_mark is None:
                # Positively not started yet. An unknown inspect must not move this mark.
                last_absent = now


def _disagreement(state: Mapping[str, object] | None, code: int) -> str | None:
    if state is None:
        return "docker inspect cannot find the container"
    status = str(state.get("Status", ""))
    if status in ("running", "paused", "restarting"):
        return f"the container is still {status}"
    recorded = state.get("ExitCode")
    if isinstance(recorded, int) and recorded != code:
        return f"the container's own exit code is {recorded}"
    return None


def _has_directories_of_others(top: Path) -> bool:
    """Whether another user may own a directory below ``top``. Root can delete those anyway."""
    if os.getuid() == 0:
        return False
    try:
        for parent, names, _files in os.walk(top):
            for name in names:
                if os.lstat(os.path.join(parent, name)).st_uid != os.getuid():
                    return True
    except (OSError, RecursionError):  # too deep to look at, so the verifier made it
        return True
    return False


def _open_up(path: Path) -> None:
    """Make the disposable copy writable for every user. Its parent directory stays private.

    What the owner may execute, everyone may: a verifier such as ``./run.sh`` needs that.
    """
    for dirpath, _dirnames, filenames in os.walk(path):
        os.chmod(dirpath, 0o777)  # noqa: S103 - private disposable copy
        for f in filenames:
            file = Path(dirpath) / f
            mode = stat.S_IMODE(file.stat().st_mode)
            os.chmod(file, mode | (0o777 if mode & stat.S_IXUSR else 0o666))
