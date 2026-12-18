# Design: benchmark layouts (LW-02) and RL adapters (LW-01)

Status: design only. This document does not add a loader, a flag, or a runner.
`aethens audit` isolation is unchanged. Nothing here is implemented.

The published Terminal-Bench 2 and SWE-bench notes were confirmed with each
benchmark's own harness. This design does not grade those benchmarks.

## What already exists

`aethens-task/v1` is the only layout the auditor reads. A run copies `starter/`,
then one overlay, then `tests/`, and runs `verifier` as an argument list inside
the sandbox. The sandbox flags stay as they are: no network, capabilities
dropped, no new privileges, non-root, a read-only root filesystem, and a
disposable copy of the task.

`aethens convert-tb2` turns a local Terminal-Bench 2 checkout into that layout.
It only accepts the standard Harbor `tests/test.sh` template. The gold overlay
comes from one throwaway container that runs the task's own `solve.sh` as root
with network. That container is preparation. It is not the audit sandbox.
Converted tasks are not committed. The command is not part of `make check`.

`aethens probes` writes an unreviewed partial-gold overlay and one mutant from a
task that is already `aethens-task/v1`. It does not download a benchmark and it
does not write a C003 label.

PR #3 (`feat/adapters`) is an open importer draft. It stays open. It is waiting
on decision D-080 and on the SWE-bench licence. This design does not merge it.

## LW-02: read a Harbor or SWE-bench task

Goal, if the owner accepts this design later: the CLI can read a Terminal-Bench 2
task or a SWE-bench instance directory without a separate script, and the audit
sandbox still has no network.

Proposed shape. Not built.

1. A layout loader is a pure function from a foreign directory to an
   `aethens-task/v1` directory on disk. It does not run the verifier and it does
   not call `DockerRunner`.
2. Terminal-Bench 2. Detect `task.toml` plus `tests/test.sh`. Refuse, with the
   same reasons `aethens.tb2convert` already uses, when `test.sh` is not the
   standard template, the image `WORKDIR` is outside `/app`, a GPU is required,
   or a file is over 5 MiB. Do not pull images inside `aethens audit`.
3. The gold overlay needs the oracle run (`solve.sh` as root, with network).
   That stays the explicit `aethens convert-tb2` command. `aethens audit` must
   not start that container. A task whose gold is not already an overlay is
   skipped with a reason, not given a weaker sandbox.
4. SWE-bench. A future `aethens load swebench INSTANCE_DIR` would write an
   `aethens-task/v1` directory from files the user already has (problem
   statement, test patch, gold patch). It must not download the dataset. No
   instance file is committed until its licence is recorded in `bench/LICENSES.md`.
5. After a layout is written, the existing checks C001–C007 run on it. This
   design adds no check. A first-`DTSTART` check for Terminal-Bench 2 issue 107
   is still not part of it.
6. If a task cannot be expressed as an overlay under the current sandbox, the
   loader skips it. It does not add a Harbor profile (root, writable root
   filesystem, or network) to the auditor.

## LW-01: RL adapters

`ROADMAP.yaml` lists Gymnasium, verifiers, inspect_evals, and OpenEnv under
`deferred_until_evidence`. The phase-4 note still says adapters wait until three
users ask, unless the owner waives that. This design does not waive it.

Proposed shape, only after that waiver, one adapter at a time, behind an
explicit flag. Not built.

1. An adapter writes an `aethens-task/v1` directory. It does not step an
   environment inside the Aethens process. Task and candidate code stay in the
   runner (AGENTS.md rule 8).
2. The flag would be explicit, for example `aethens audit --adapter NAME PATH`.
   The default stays `aethens-task/v1` with no adapter.
3. A Gymnasium adapter would map an environment to a task only when the verifier
   is already a command the sandbox can run. Importing Gymnasium and calling
   `reset` or `step` in the tool process is out of scope.
4. Harbor is the layout in LW-02, not a second runner. There is no rootful
   Harbor profile in this design.
5. No hosted runner, and no network inside the audit sandbox.

## What this design refuses

- Vendoring Terminal-Bench, SWE-bench, or Gymnasium task files.
- Changing Docker isolation, check severities, thresholds, or the report schema.
- Merging PR #3.
- Implementing a loader or an adapter in the same change as this document.
- Treating a clean `aethens` report as a claim that a Harbor or SWE-bench
  verifier is sound.

## Decisions still with Ani

- Whether to waive the three-user trigger for a single adapter.
- The SWE-bench licence and D-080, before any SWE-bench loader merges.
- Whether the oracle container (root, network, `solve.sh`) stays a separate
  command. This design says it does.
