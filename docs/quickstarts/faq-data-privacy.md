# Does any data leave the machine?

Aethens uses no LLMs, no network for task code, and no telemetry.

The statements below match [SECURITY_MODEL.md](../SECURITY_MODEL.md) where they
overlap. That page is the security-review source for flags, disk writes, and
open review items.

## Local audit

A local `aethens audit` does not send the task, the report, or a telemetry
event anywhere. `src/` does not call an HTTP library. The audit container
is `--network none`, and the run is `--pull never`. The `docker` CLI talks
to the local daemon.

The report is printed to stdout, or written to the path passed as
`--output`. The library does not upload it.

A default `aethens audit` also writes a result cache. `default_cache_dir`
in `src/aethens/cache.py` uses `$XDG_CACHE_HOME/aethens`, or
`~/.cache/aethens` when that variable is unset or empty. `--cache-dir`
chooses another directory. `--no-cache` reads and writes nothing there.
The cache stays on the machine.

`aethens import` reads a local JSONL file and writes task directories. The
importer never runs code and never uses the network.

## What does use the network

Two other entry points do use the network. They are not the audit sandbox.

1. The composite Action (`action.yml`) pulls each image in the `images`
   input (default `python:3.12-slim`) with `docker pull`, then installs this
   action's checkout with `pip`. That install can download dependencies.
   The audit step then runs `aethens audit` with `--output aethens-report.md`
   and appends that file to `GITHUB_STEP_SUMMARY`. GitHub stores the job
   summary with the workflow run, so the report text leaves the runner as
   part of that run. The audit process itself still uses `--pull never` and
   `--network none`.
2. `aethens convert-tb2` (`convert` in `src/aethens/tb2convert.py`) is
   preparation, not an audit. The oracle container is started with
   `docker run -d --name aethens-tb2-oracle-<task> --entrypoint sleep <digest> infinity`.
   That argument list does not pass `--network none`, `--user`, `--read-only`,
   `--cap-drop`, or `--pull`. The function's comment describes this step as
   `solve.sh` run as root with network. The same command later runs
   `docker build` from a Dockerfile that copies `ghcr.io/astral-sh/uv:0.9.5`
   and installs packages, which uses the network during the build. Output is
   the directory the user passed, including `aethens-image/Dockerfile`.

`--unsafe-local` also stays on the machine, but it is not isolated. See
[SECURITY_MODEL.md](../SECURITY_MODEL.md).

Fetching a public export (`bench/real/fetch_real.py`, `bench/external/fetch.py`)
and `docker pull` or `docker build` of a task image use the network on the
host, before the audit. Those steps are outside the audit sandbox. They
download data onto the machine. They do not upload the task or the report.

## What this page does not claim

Docker is not a perfect boundary against a kernel or daemon bug. Open review
items O1, O2, and O3 are stated in [SECURITY_MODEL.md](../SECURITY_MODEL.md).
A clean report is not a proof that a verifier is sound
([reading-reports.md](reading-reports.md)).
