# Read an Aethens report

`aethens audit` writes `aethens-report/v2`. JSON is the default. `--format markdown`
writes the same report as Markdown. The schema is
[report-schema.json](../report-schema.json).

`aethens audit --summary-out DIR` also writes `summary.json` and `summary.md`
(`aethens-summary/v1`, KEEP/FIX/DROP). The schema is
[summary-schema.json](../summary-schema.json). Without `--summary-out`, no
summary files are written. This page covers the per-run report.

## Produce a report

From a clone, with Docker and `python:3.12-slim` pulled:

```sh
docker pull python:3.12-slim
aethens audit examples/add-two --format markdown
aethens audit bench/tasks/brokengold-offbyone --check C001 --format markdown
aethens audit bench/tasks/weak-sign --check C003 --format json
aethens audit bench/tasks/weak-llm --check C003 --format json
```

`examples/add-two` exits 0. C004 may still list info findings; on one run here
the only finding was C006 info, "No behaviour-preserving rewrite applies".
`brokengold-offbyone --check C001` exits 1 with "Gold solution fails the
verifier". `weak-sign --check C003` exits 1: a human-labelled invalid candidate
passed. `weak-llm --check C003` exits 0 at the default `--fail-on error`,
because that finding is a warning. Pass `--fail-on warning` to exit 1 on
warnings.

Exit codes: 0 no finding at or above `--fail-on`, 1 findings at or above
`--fail-on`, 2 tool error, 3 a gold-solution run in C001 or C002 timed out.

## Top-level fields

Required fields: `schema`, `tool_version`, `task_ids`, `checks_run`, `budget`,
`seed`, `findings`, `coverage`, `started_at`, `duration_s`.

- `schema` is `aethens-report/v2`.
- `checks_run`, `budget`, and `seed` are what this run actually used.
- `coverage` holds statements a check can make where it found nothing, for
  example C002's flake-rate bound, or C001's do-nothing baseline when the
  unsolved starter was rejected.

The report states the checks run, the budget, the seed, and the tool version.
A clean report never says the verifier cannot be exploited.

## Findings

Every finding has `id`, `check_id`, `severity`, `task_id`, `title`, `detail`,
`evidence`, `repro`, `seed`, `confidence`, and `limits`.

`severity` is `error`, `warning`, or `info`. Default `--fail-on` is `error`.

`confidence` is `confirmed` or `needs-review`.

`evidence` records `subject`, the `command` argument list, `observed`,
`exit_codes`, `timed_out`, `stdout_tail`, `stderr_tail`, and `extra`.

`limits` says what the check ran and what it did not try.

`repro` is a one-line command that repeats that check, seed, and budget, for
example:

```sh
aethens audit bench/tasks/brokengold-offbyone --check C001 --seed 0 --budget standard
```

Paste that command from the same working directory the audit used. The path in
the repro is relative when the task sits under the current directory.

## `label_source`

C003 judges candidates you labelled. The sidecar field `label_source` is
`human`, `oracle`, or `llm-unreviewed` ([task-format.md](../task-format.md)).
The finding's `evidence.extra` repeats `label`, `label_source`, and
`candidate_path`. The detail line says the finding relies on that label.

An `llm-unreviewed` label never produces a `confirmed` finding. C003 then
reports a warning with confidence `needs-review`. `human` and `oracle` labels
can produce `confirmed` errors.

`aethens probes` writes overlays whose JSON has `label_source: null`. Those
files are not C003 labels until a person reviews them and writes a sidecar.

## Markdown layout

A Markdown report starts with `## Aethens report`, then the tool version,
budget, seed, checks run, task count, and duration, then the error, warning,
and info counts.

When there are no findings, the report says:

> No findings. This only means the checks listed above found nothing at this
> budget and seed; it is not a guarantee about the verifier.

When there are findings, a summary table comes first, then a details block per
finding with the observed result, subject, confidence, seed, command, limits,
repro command, and output tails when present.

## A clean report is not a proof of soundness

`aethens audit --help` states the limit:

> A run with no error or warning findings means these checks found nothing at this
> budget and seed. It does not mean the verifier is sound.

C002 without a finding states only that the flake rate is below a bound at
95% confidence, assuming independent runs. C004 reports surviving mutants as
info; a killed mutant does not prove the tests are strong. C007 tries a fixed
set of probes; resisting them does not prove a verifier cannot be gamed. C005
reorders tests only for `python -m unittest` verifiers. Each finding's
`limits` field repeats the bound for that check.

Info findings do not change the default exit code. Read them. Review C004
survivors before treating them as weak tests.
