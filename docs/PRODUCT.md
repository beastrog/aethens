# Product

Positioning, scope, architecture, and limits for Aethens. This page replaces the
engineering parts of the old plan (sections 3 to 5). It does not set the build
order. That is `ROADMAP.yaml`.

## Positioning

Aethens runs a task's verifier against solutions it should accept and solutions
it should reject, and shows the evidence, so the tests can be checked before
anyone trains or evaluates on them.

The focus is verifier QA for tasks written by people or by models. A finding is
evidence from a run: what was executed, what came back, and a command that
repeats it. A clean report is not a proof that a verifier is sound.

Who it is for: maintainers of benchmarks and environments, teams that train or
evaluate on code tasks, and labs that want to run the same checks themselves.

The durable advantage is verified real-world findings, language-agnostic Harbor
QA, and repeat customer trust. Deterministic checks alone are not the moat:
other tools already ship overlapping probes. See [COMPETITIVE.md](COMPETITIVE.md).

## Scope

In the tree now:

- Task format `aethens-task/v1`: a directory with `task.yaml`, starter files,
  tests, a gold solution, and optional labelled candidate overlays. See
  [task-format.md](task-format.md).
- Checks C001–C007. What each one asks, and what it cannot catch, is the check
  table in the [README](../README.md).
- Report `aethens-report/v2` as JSON and Markdown
  ([report-schema.json](report-schema.json)). `--summary-out DIR` also writes
  `aethens-summary/v1` ([summary-schema.json](summary-schema.json)). Exit codes
  are 0, 1, 2, and 3.
- A command-line tool and a composite GitHub Action.
- A self-authored bench whose precision and recall are generated from
  [`bench/results.json`](../bench/results.json), plus an external HumanEval run
  recorded in [`bench/external/results.json`](../bench/external/results.json).
- `aethens probes` and `aethens convert-tb2`. They prepare files. They do not
  grade SWE-bench or Terminal-Bench. An audit still uses the sandbox below.

The current published CLI still audits Python `aethens-task/v1` tasks, plus the
importers and the opt-in Harbor profile already in this tree. The next
engineering priority (OD15, 2026-12-22) is language-agnostic Harbor support for
Go, TypeScript, Rust, and JavaScript, ahead of new Python-only checks.

Still not in this release: generating candidates with a model, languages other
than Python except that Harbor work, adapters for Gymnasium, verifiers,
inspect_evals, or OpenEnv, dashboards, a hosted service, telemetry, and
`aethens-shield`.

## Architecture

Python 3.11+ package. The library does not print and does not choose an exit
code. Modules:

- `models` — typed Task, Candidate, Finding, Report
- `errors` — typed failures
- `adapters` — task loader (`load_task`)
- `runner` — `DockerRunner` by default, `LocalRunner` only with an explicit
  opt-in
- `checks` — one class per check, `run(task, ctx) -> list[Finding]`
- `report` — JSON and Markdown
- `cli` — the only place that prints and maps results to exit codes

`aethens probes` and `aethens convert-tb2` live beside the audit path. The
converter's preparation container is not the audit sandbox. See
[SECURITY.md](../SECURITY.md).

Every finding carries a check id, severity, task id, evidence (what ran, what
happened, output tails), a seed, a one-line repro command, a confidence value,
and a limits note. A candidate label carries its `label_source`. An unreviewed
label never produces a confirmed finding.

## Limits

Task code does not run in the Aethens process. `DockerRunner.build_argv` in
`src/aethens/runner/docker.py` builds one `docker run` with `--network none`,
`--memory` equal to `--memory-swap`, `--cpus`, `--pids-limit`, `--read-only`,
a size-limited `/tmp` tmpfs, `--cap-drop ALL`, `--security-opt no-new-privileges`,
a non-root `--user`, `--pull never`, and a bind mount of a disposable copy at
`/work`, and `--entrypoint ""` so an image ENTRYPOINT cannot intercept the
verifier command. Defaults in `Limits` (`src/aethens/runner/base.py`) are 1024 MiB of
memory, 1.0 CPU, 256 pids, 256 MiB of tmpfs, and 64 KiB kept from each output
stream. The loader's default timeout is 60 seconds, maximum 3600
(`src/aethens/adapters/task_loader.py`). The runner calls Docker with an
argument list, not a shell.

`--profile harbor` is opt-in and off by default. `DockerRunner.build_argv` then
runs as root (`--user 0:0`) with a writable container layer, still
`--network none`. Dependencies must already be in the image. Use it only on a
disposable machine. A task file cannot select this profile.

`--unsafe-local` runs task code on the host with a scrubbed environment, rlimits
where the OS supports them, and a process group that is killed after the run.
It is not a sandbox.

Open items from the 27 Nov 2026 security review: O1 (writes to `/work` have no
hard quota; a run that fills the disk is stopped), O2 (a killed Aethens process
can leave a container running; a helper process removes it) and O3 (docker exit
code 125) are reduced, not closed. They are stated in
[SECURITY_MODEL.md](SECURITY_MODEL.md). How to report a vulnerability is
[SECURITY.md](../SECURITY.md).
