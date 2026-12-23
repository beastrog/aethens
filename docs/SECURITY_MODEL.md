# Security model

What runs where, which Docker flags the audit uses, what is written to disk,
what can leave the machine, and which review items are still open. Flags and
limits below are taken from the code. A flag that is not in
`DockerRunner.build_argv` is not an audit-sandbox flag.

This page is for a security review of the tool. How to report a vulnerability
is [SECURITY.md](../SECURITY.md).

## What runs where

| Step | Where it runs | Code |
|---|---|---|
| Load and validate the task | The Aethens process. No task code runs here. | `load_task` in `src/aethens/adapters/task_loader.py` |
| Copy the task into a disposable directory | The host, under the temporary directory | `DockerRunner.run`, `build_workdir` in `src/aethens/runner/workdir.py` |
| Verifier, gold, candidates, mutants | A new container, by default | `DockerRunner.build_argv`, `DockerRunner._execute` |
| Same work with `--unsafe-local` | A child process on the host. No container. | `LocalRunner.run` in `src/aethens/runner/local.py` |
| Report text | The Aethens process, then stdout or `--output` | `src/aethens/cli/main.py` (the `--output` branch) |
| `aethens convert-tb2` preparation | Other containers and a `docker build`. Not the audit sandbox. | `convert` in `src/aethens/tb2convert.py` |

The CLI chooses the runner in `src/aethens/cli/main.py`: `LocalRunner` only when
`--unsafe-local` is set, otherwise `DockerRunner`. `--profile harbor` constructs
`DockerRunner(profile="harbor")`. A task file cannot select that profile:
`load_task` in `src/aethens/adapters/task_loader.py` rejects `profile`,
`runner`, `runner_profile`, and `harbor` keys.

## Audit sandbox

`DockerRunner.build_argv` builds one argument list. For the default `Limits`
in `src/aethens/runner/base.py` the isolation arguments are:

```text
docker run
  --name aethens-<16 hex chars>
  --label aethens.run=1
  --pull never
  --network none
  --log-driver none
  --memory 1024m
  --memory-swap 1024m
  --cpus 1.0
  --pids-limit 256
  --read-only
  --tmpfs /tmp:rw,nosuid,nodev,size=256m
  --cap-drop ALL
  --security-opt no-new-privileges
  --user <uid>:<gid>
  --mount type=bind,src=<disposable work dir>,dst=/work
  --workdir /work
  -e HOME=/tmp
  -e PYTHONDONTWRITEBYTECODE=1
  -e PYTHONUNBUFFERED=1
  -e HTTP_PROXY=
  -e HTTPS_PROXY=
  -e FTP_PROXY=
  -e NO_PROXY=
  -e ALL_PROXY=
  -e http_proxy=
  -e https_proxy=
  -e ftp_proxy=
  -e no_proxy=
  -e all_proxy=
  -e <each name from the run's own env, sorted>
  --entrypoint ""
  <image>
  <command...>
```

`tests/test_runner_unit.py` (`test_docker_argv_has_every_isolation_flag`)
checks these strings. Details that match the function:

- `--memory` and `--memory-swap` are both `Limits.memory_mb` (default 1024),
  so there is no extra swap.
- `--cpus`, `--pids-limit`, and the tmpfs size come from `Limits.cpus` (1.0),
  `Limits.pids` (256), and `Limits.tmpfs_mb` (256).
- `DockerRunner._user` uses the host uid and gid. If either is 0, it uses
  `65534:65534` (`NOBODY` in `src/aethens/runner/docker.py`). The test
  `test_docker_user_never_root` covers the root case. The default profile
  never passes `--user 0:0`.
- The host environment is not copied in. The fixed variables above are set
  (including empty proxy variables so a daemon default cannot inject a proxy),
  then `spec.env`. `validate_env` rejects a name that is not
  `[A-Za-z_][A-Za-z0-9_]*` or a value that contains a NUL.
- `--log-driver none` stops the daemon writing the verifier's stdout and
  stderr to an unbounded log file on the host. Aethens still keeps the last
  `Limits.max_output_bytes` of each stream in memory.
- There is no `--rm`. `DockerRunner.run` calls `DockerRunner._remove`, which
  runs `docker rm -f -v` on that container name, including after a timeout or
  an exception. The argv also has no `--privileged`, no custom seccomp
  profile, and no AppArmor profile. This page does not claim a particular
  daemon default for profiles the command does not set.
- The image is whatever `task.yaml` names, or `python:3.12-slim` when the
  field is omitted (`DEFAULT_IMAGE` in `task_loader.py`). Every image the
  runner, loaders, cache and `convert-tb2` accept is checked with
  `valid_image` so a value docker could read as an option is refused.
- `--pull never` means this command does not download an image. A missing
  image raises `ContainerStartError` from `DockerRunner._execute`.
- `--entrypoint ""` clears the image ENTRYPOINT so the explicit verifier
  command runs. Images such as `bigcodebench/bigcodebench-evaluate` otherwise
  intercept that command. An ENTRYPOINT that only prepared the environment is
  also skipped. Isolation flags are unchanged.

## Harbor profile (`--profile harbor`)

Off by default. Selected only with `aethens audit --profile harbor`. Use it
only on a disposable machine. `DockerRunner.build_argv` in
`src/aethens/runner/docker.py` builds the harbor argument list. Compared with
the default sandbox:

- `--network none` is still set (`DockerRunner.build_argv`).
- `--pull never`, `--memory`, `--memory-swap`, `--cpus`, `--pids-limit`,
  `--tmpfs /tmp:rw,nosuid,nodev,size=…`, `--cap-drop ALL`, and
  `--security-opt no-new-privileges` stay (`DockerRunner.build_argv`,
  `Limits` in `src/aethens/runner/base.py`).
- `--read-only` is omitted, so the container layer is writable
  (`DockerRunner.build_argv` when `self.profile == "harbor"`).
- `--user` is `0:0` (`HARBOR_USER`, `DockerRunner._user`). This root has no
  capabilities, so it cannot write to files of another user. Whenever the
  container's user is not the owner of the copy in `/work`, `_open_up` makes that
  copy writable for every user; its parent directory is private (mode `0700`).
- Directories that the container's root leaves in `/work` cannot be deleted by a
  normal user. `DockerRunner._give_back` then starts one more container with the
  same image and flags that runs `chmod -R a+rwX /work`.
- The image must already contain the verifier's dependencies. The runner
  does not install packages and does not enable the network to install them.
- `tests/test_harbor_profile.py` (`test_harbor_profile_argv_root_writable_still_no_network`)
  and `tests/test_harbor_docker.py` check these flags.

Root plus a writable layer is weaker isolation than the default sandbox.
A malicious verifier can write anywhere in the container filesystem.
`--network none` still blocks outbound connections. Review items O1, O2,
and O3 still apply.

`timeout_s` is the verifier's time inside the container, not container create
and teardown time. `DockerRunner._wait` allows `timeout_s + STARTUP_GRACE_S`
of wall time from launch (`STARTUP_GRACE_S` is 60). It polls at `POLL_S`
(0.5 seconds) until the container is observed running. A verifier can
therefore run up to about one poll interval past `timeout_s` before it is
killed. The task default is 60 seconds and the maximum is 3600
(`DEFAULT_TIMEOUT_S`, `MAX_TIMEOUT_S` in `task_loader.py`).

## What is written to disk, and where

- `DockerRunner.run` creates a directory with `tempfile.mkdtemp(prefix="aethens-run-")`.
  `tmp_root` defaults to `None`, so this is the process temporary directory
  (`TMPDIR` when set, otherwise the platform default). The copy lives in
  `work/` inside that directory. `build_workdir` in
  `src/aethens/runner/workdir.py` copies each layer with `copy_tree`: symlinks
  are followed within limits, and cycles, links that multiply the content, and
  layers that disagree about a file or directory are refused. The `finally` block
  deletes the directory with `remove_tree` after the container removal attempt.
- C003, C004, C006 and C007 also keep one changed copy of a solution per task in
  progress, in a directory `aethens-overlay-*` next to it. It is deleted after
  the runs that use it.
- The container's `/work` is a bind mount of that `work/` directory. Writes
  there are writes to the host directory. See O1 below.
- The container's `/tmp` is the tmpfs from `--tmpfs`. It is not a directory
  on the host filesystem.
- Verifier output is not spilled to a file. `DockerRunner._execute` keeps the
  last `Limits.max_output_bytes` bytes of each stream in memory (default
  65536) via `TailPump` and `tail_text` in `src/aethens/runner/base.py`.
- The report is printed to stdout, or written to the path passed as
  `--output`. The library does not upload it.
- A default `aethens audit` also writes a result cache. `default_cache_dir`
  in `src/aethens/cache.py` uses `$XDG_CACHE_HOME/aethens`, or
  `~/.cache/aethens` when that variable is unset or empty. `--cache-dir`
  chooses another directory. `ResultCache` creates a directory it owns at
  mode `0700` and writes each finished task as a JSON entry at mode `0600`
  (`os.replace` of an fsynced temp file). `--no-cache` reads and writes
  nothing there. The layout is described in [cache.md](cache.md). The cache
  stays on the machine.
- The loader reads the task tree in place. `scan_tree` in
  `src/aethens/_tree.py` rejects a symlink that escapes the task directory, a
  dangling symlink, a non-regular file, more than 100 directories inside each
  other, and a file larger than `MAX_FILE_BYTES` (5 MiB). Harbor loading skips an
  oversized or binary file and records the skip instead of failing the task;
  `--max-file-bytes` raises the cap, with a 64 MiB ceiling. `task.yaml`,
  `task.toml` and label files have their own limit of 256 KiB. The limits are in
  `src/aethens/limits.py`.
- The cache key needs a hash of every file of the task. Files are hashed in blocks,
  and a task of more than 1 GiB is audited without the cache.
- Every image name the runner, loaders, cache and `convert-tb2` accept is
  checked with `valid_image` so a value docker could read as an option is
  refused.

## What the Aethens process does with task content

No task code runs in the Aethens process, but it does parse task files and print
parts of them. Both are attack surfaces:

- Python files are parsed with `ast` to build probes (C003, C004, C006, C007). A file
  over 512 KiB, or one the parser or printer cannot take, gets no probes, and C004
  names it. C008 reads Go, TypeScript, JavaScript, Rust, Python and `test.sh` with its
  own readers (`src/aethens/harbor/`). They are written to need time that grows with
  the size of the file, and `tests/test_linear_time.py` checks that with hostile input.
- File names, test output and task ids end up on a terminal, in a CI log, in Markdown
  and in a job summary. `src/aethens/_text.py` makes control, invisible and
  bidirectional characters visible, escapes Markdown and HTML, marks every further
  line of a message, and takes GitHub Actions workflow commands (`::error::`,
  `##[group]`) and `@name` mentions apart with an invisible character.

## What leaves the machine

A local `aethens audit` does not send the task, the report, or a telemetry
event anywhere. `src/` does not call an HTTP library. The audit container
is `--network none`, and the run is `--pull never`. The `docker` CLI talks
to the local daemon.

Two other entry points do use the network. They are not the audit sandbox.

1. The composite Action (`action.yml`) pulls each image in the `images`
   input (default `python:3.12-slim`) with `docker pull`, then installs this
   action's checkout with `python -I -m pip` (isolated mode so a workspace
   `pip.py` cannot run). That install can download dependencies. The audit
   step removes any prior `aethens-report.md`, runs `aethens audit -- PATH`,
   and appends at most 1 MiB of that report to `GITHUB_STEP_SUMMARY`. While
   `aethens` runs, the step turns workflow commands off (`::stop-commands::`).
   GitHub stores the job summary with the workflow run, so the report text leaves
   the runner as part of that run. The audit process itself still uses
   `--pull never` and `--network none`. Image names from the `images` input
   are pulled with `set -f` so shell globbing cannot rewrite them.
2. `aethens convert-tb2` (`convert` in `src/aethens/tb2convert.py`) is
   preparation, not an audit. The oracle container is started with
   `docker run -d --name aethens-tb2-oracle-<task> --entrypoint sleep <digest> infinity`.
   That argument list does not pass `--network none`, `--user`, `--read-only`,
   `--cap-drop`, or `--pull`. The function's comment describes this step as
   `solve.sh` run as root with network. The same command later runs
   `docker build` from a Dockerfile that copies `ghcr.io/astral-sh/uv:0.9.5`
   and installs packages, which uses the network during the build. Output is
   the directory the user passed, including `aethens-image/Dockerfile`. A task
   with a symlink out of its directory is not converted, and what is kept of
   docker's output is capped.

`--unsafe-local` also stays on the machine, but it is not isolated. See below.

## `--unsafe-local`

`LocalRunner.run` refuses to construct unless `allow_unsafe_local` is true,
which the CLI sets only for `--unsafe-local`. It copies the task under
`tempfile.mkdtemp(prefix="aethens-local-")`, keeps a separate `home/`
directory, and runs `python -I` plus `src/aethens/runner/_limiter.py`. The
child environment is `PATH`, `HOME`, `PYTHONDONTWRITEBYTECODE`,
`PYTHONUNBUFFERED`, and the run's own variables. The address-space rlimit is
`Limits.memory_mb` megabytes and the file-size rlimit is 256 MiB
(`_FSIZE_BYTES`). The process group is killed with `SIGKILL` after every run,
timeout or not. `RLIMIT_AS` is not enforced on macOS (recorded in
`docs/STATUS.md`). This mode is for code you already trust.

## Open review items

The security review dated 2026-11-27 is in
[review-2026-11-27.md](review-2026-11-27.md). That review was done by the
same agent that built the tool, so it is not an independent review. The items
below were open after it. O1 and O2 are reduced since D-098 and D-099, and O3 by
the checks of `_require_agreement`. None of them is closed.

| Id | Severity in that review | Status | What is true in the code now |
|---|---|---|---|
| O1 | high | reduced, not fixed | `/work` is a bind mount of a host temporary directory (`DockerRunner.build_argv` `--mount`, `DockerRunner.run`). The read-only root filesystem and the `/tmp` tmpfs size do not apply to it. `DiskGuard` (`src/aethens/runner/disk.py`) looks at it every 0.5 seconds and stops the run when it holds more than `Limits.work_mb` (8 GiB) or `Limits.work_files` (1,000,000 entries), or when less than 1 GiB is left on the filesystem and the run has used 256 MiB or more. This is a poll, not a quota: a fast writer passes the limit by what it writes in one interval, and a file that was deleted while it is open is only seen by the last rule. A disk with less than 1 GiB free when the run starts can still be filled. With `--profile harbor`, the writable container layer and image volumes are not counted, although the free-space rule sees them when they are on the same filesystem. |
| O2 | medium | reduced, not fixed | Cleanup runs in `DockerRunner.run`'s `finally`, which needs the process to still be alive. For `SIGKILL` and the OOM killer, a small helper process (`src/aethens/runner/reaper.py`) sees its pipe close and removes the containers and work directories that are left. It cannot help when it is killed too, for example when a CI job kills the whole process tree or the machine stops, and it does not know the `aethens-overlay-*` directories. Containers are labelled `aethens.run=1`. `SECURITY.md` gives the removal command. |
| O3 | low | partially mitigated; the review says the original case was not reproduced | If the container never started, `DockerRunner._execute` raises `ContainerStartError`. If it did start, the docker CLI's exit code is returned as the verifier result only when the container itself ended with the same code (`_require_agreement`). A daemon error of 125 while the verifier is still running is a tool error. A verifier that itself exits 125 still counts as a verifier failure (OD12). |

Other limits, also current:

- Docker is not a perfect boundary against a kernel or daemon bug.
- The command can use its full CPU, memory, pid, and time budget. That is
  inside the limits, not a bypass of them.
- The verifier and the solution run in the same container, so a hostile solution
  can print the marker lines that C004 and C005 read from that container's output.
  It can change the verdict on its own task that way, and nothing else.
- An unexpected error in one check ends the whole audit with exit code 2. It is
  not contained to the task that caused it.
- An image named in `task.yaml` is not inspected. `--pull never` only refuses
  to download one during the run.
- Rootless Docker, Docker Desktop, and Podman are not covered by the tests
  recorded in `docs/STATUS.md`.

## Reporting a vulnerability

Report it in private. The process, the expected reply window, and the address
of GitHub private vulnerability reporting are in
[SECURITY.md](../SECURITY.md). Do not open a public issue or a public pull
request that demonstrates the problem while it is unfixed.
