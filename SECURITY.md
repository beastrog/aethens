# Security

The audit sandbox is described, flag by flag, in [docs/SECURITY_MODEL.md](docs/SECURITY_MODEL.md).

## Threat model

Aethens runs code it should not trust: task tests, gold solutions, candidate solutions and mutants,
often written by other people or by models. The design assumes that code may be malicious.

What Aethens does (src/aethens/runner/docker.py, tested in tests/test_runner_docker.py):

- Task code never runs in the Aethens process. By default every run is a Docker container with
  `--network none`, memory and memory-swap limits (no swap), a CPU limit, a pids limit, a read-only
  root filesystem with a size-limited `/tmp` tmpfs, `--cap-drop ALL`,
  `--security-opt no-new-privileges`, a non-root user, and `--pull never`.
- The container sees only a disposable copy of the task (starter, then the solution overlay, then the
  tests), mounted at `/work`. The original task directory is never mounted. Symlinks are copied as
  plain files, up to a limit.
- Containers are removed and copies deleted after timeouts, errors, Ctrl-C, SIGTERM and SIGHUP. Runs
  in progress are stopped at once, also with `--jobs`, and the CLI's message names any container whose
  removal it could not confirm. If the Aethens process itself is killed with SIGKILL (or by the OOM
  killer), a small helper process removes what is left. If that helper is killed as well, a container
  lives on until its verifier exits, which for a hung verifier is never. Every Aethens container
  carries the label `aethens.run=1`; remove leftovers with
  `docker ps -aq --filter label=aethens.run=1 | xargs -r docker rm -f`.
- Output is capped (the last 64 KiB per stream are kept in memory), and `--log-driver none` keeps the
  daemon from writing it to a log file on the host.
- A run that fills the disk is stopped: more than 8 GiB or 1,000,000 files in `/work`, or a nearly
  full filesystem. This is checked twice per second, so it limits the damage; it is not a quota.
- The docker CLI is called with argument lists only; no shell. The task loaders reject symlinks that
  leave the task directory, `..` and absolute paths, special files, oversized files, and image names
  or ids that could be read as command-line options.
- The host environment is not passed into containers, and neither are the proxy settings that the
  docker CLI would copy from its configuration file.
- Text from a task (file names, test output) is escaped before it reaches a terminal, a CI log or a
  Markdown report, so it cannot hide findings or issue GitHub Actions workflow commands.

## Harbor profile

`--profile harbor` is off by default and can be selected only on the command line
(`DockerRunner.__init__` and `aethens.cli.main`). A task file cannot turn it on
(`load_task` in `src/aethens/adapters/task_loader.py`).

`DockerRunner.build_argv` in `src/aethens/runner/docker.py` still passes
`--network none`, `--pull never`, memory, CPU and pids limits, `--cap-drop ALL`,
and `--security-opt no-new-privileges`. It omits `--read-only` and sets
`--user 0:0` (`DockerRunner._user`, `HARBOR_USER`). Dependencies must already be
baked into the image. Use this profile only on a disposable machine. Details:
[docs/SECURITY_MODEL.md](docs/SECURITY_MODEL.md).

What it does not protect against:

- Container escapes through kernel or Docker vulnerabilities. Docker is not a perfect boundary. For
  hostile inputs, run Aethens in a disposable VM.
- The opt-in harbor profile, which runs as root with a writable container layer.
- Resource use within the limits (for example a task that burns its full CPU and time budget).
- Bursts of disk use in `/work`. The disposable copy is a bind mount of a host directory, so writes
  there are not limited by the read-only root filesystem or the `/tmp` size limit, only by the check
  described above. For a hard limit, point `TMPDIR` at a dedicated, size-limited filesystem.
- `--unsafe-local` mode, which runs code directly on your machine with only a scrubbed environment,
  rlimits and timeouts. It offers no isolation and is for trusted code only.
- Malicious Docker images named in `task.yaml`. Aethens never pulls images during a run, but whatever
  image you pulled is what runs.
- `python -m aethens` started inside an untrusted checkout. Python then looks for modules in the
  current directory first, so a file named `yaml.py` there runs on your machine. Use the `aethens`
  command, which does not do that, or `python -P -m aethens`.

## Reporting a vulnerability

Please report security problems privately, not in a public issue or discussion.

Use [GitHub private vulnerability reporting](https://github.com/beastrog/aethens/security/advisories/new)
for this repository: **Security** → **Report a vulnerability**. Include steps to reproduce, the
Aethens version (`aethens --version` or the commit), and whether the issue is in the auditor, the
sandbox, the GitHub Action, or the default examples.

You should get a reply within 7 days. Please allow up to 90 days for a fix before public disclosure.

Do not file a public issue, open a public pull request that demonstrates the exploit, or discuss the
vulnerability in Discussions while it is unfixed.

## Supported versions

The version in this tree is `0.4.0`. Security fixes land on `main` and in the most recent
published release. `v0.3.0` is the latest tag until `v0.4.0` is published.
