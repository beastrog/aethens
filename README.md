<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/split-gate-dark.svg">
  <img src="docs/assets/split-gate-light.svg" alt="Aethens Split Gate" width="72" height="72">
</picture>

# Aethens

Execution-based QA for AI eval verifiers and RL environments: it runs the tests and reports weak checks, broken gold solutions, and reward hacks before training or dataset delivery.

[![CI](https://github.com/beastrog/aethens/actions/workflows/ci.yml/badge.svg)](https://github.com/beastrog/aethens/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/aethens)](https://pypi.org/project/aethens/)
[![License](https://img.shields.io/badge/license-Apache--2.0-1f6feb.svg)](LICENSE)
[![Python](https://img.shields.io/badge/python-3.11%2B-3776ab.svg)](pyproject.toml)

[Site](https://beastrog.github.io/aethens/) · [Ledger](https://beastrog.github.io/aethens/ledger/) · [Docs](docs/README.md) · [PyPI 0.3.0](https://pypi.org/project/aethens/0.3.0/)

</div>

## Findings

The [Public Findings Ledger](https://beastrog.github.io/aethens/ledger/) lists **22 live-verified findings** published under [D-097](docs/DISCLOSURE.md). Each row was confirmed with the benchmark's own harness, or with the official EvalPlus / SWE-bench grade named in the write-up.

| Benchmark | Live-verified | What failed | Repro |
|---|---|---|---|
| [EvalPlus MBPP+](docs/REAL_WORLD_RESULTS.md) | 16 | 12 surviving mutants also pass official `evalplus==0.3.1`; 4 more fail only on the Hugging Face export | [REAL_WORLD_RESULTS.md](docs/REAL_WORLD_RESULTS.md) |
| [EvalPlus HumanEval+](docs/REAL_WORLD_RESULTS.md) | 3 | `HumanEval/90`, `HumanEval/129` surviving mutants; `HumanEval/32` gold-fail | [REAL_WORLD_RESULTS.md](docs/REAL_WORLD_RESULTS.md) |
| [Datacurve DeepSWE](docs/deepswe-audit.md) | 2 | Go tasks `onedump-dump-encryption-pipeline` and `expr-try-catch-errors`: gold minus omitted test hunks scored `0` | [deepswe-audit.md](docs/deepswe-audit.md) |
| [SWE-bench Verified](docs/swebench-verified-django-10097.md) | 1 | `django__django-10097` gold still unresolved on official `swebench==5.0.2` | [swebench-verified-django-10097.md](docs/swebench-verified-django-10097.md) |

Two earlier public reports are also on the Ledger:

**Terminal-Bench 2.** A broken solution scored full reward: 3 of 3 tests passed, reward 1. Confirmed with Terminal-Bench's own harness. Public report: [terminal-bench-2 issue #107](https://github.com/harbor-framework/terminal-bench-2/issues/107).

**SWE-bench Verified.** Wrong patches were graded resolved on 9 instances: 8 test gaps across 4 repositories (sphinx-doc, astropy, django, and pydata/xarray), plus a log-parser bug on `sympy__sympy-14248`. `parse_log_sympy` keys results by bare test name, so a later file that shares the name can leave a failing test recorded as passed. Reported in [issue #733](https://github.com/SWE-bench/SWE-bench/issues/733). Confirmed with `swebench.harness.run_evaluation` from swebench 5.0.2.

`django__django-16631` is one of those test gaps. The instance tests do not check that a password change logs the user out, so a patch that leaves the session authenticated is graded resolved. That is a gap in the instance tests, not a Django security issue.

Harness commands: [docs/reproduce-findings.md](docs/reproduce-findings.md). Policy: [docs/DISCLOSURE.md](docs/DISCLOSURE.md) (D-097). A clean Aethens report is not a proof that a verifier is sound.

## Quickstart

Needs Docker and Python 3.11+. `pip install aethens` installs [0.3.0](https://pypi.org/project/aethens/0.3.0/) from PyPI. The Git tag is [`v0.3.0`](https://github.com/beastrog/aethens/releases/tag/v0.3.0).

```sh
pip install aethens
docker pull python:3.12-slim
git clone https://github.com/beastrog/aethens.git
cd aethens
aethens audit bench/tasks/brokengold-offbyone --check C001 --seed 0 --budget smoke --format markdown
```

That command exits 1. Captured output from aethens 0.3.0, seed 0, budget smoke:

```text
aethens: 1 task (0 from cache, 1 ran) jobs=4
## Aethens report

Tool `aethens 0.3.0` · Budget: `smoke` · Seed: `0` · Checks run: C001 · Tasks: 1 · Duration: 1.1s

**1 error, 0 warning, 0 info**

| severity | check | task | title |
|---|---|---|---|
| error | C001 | brokengold-offbyone | Gold solution fails the verifier |
```

The gold in that task is `return list(range(1, n))`. The verifier expected `[1, 2, 3]` for `count_up(3)` and got `[1, 2]`:

```text
FAIL: test_three (test_seq.TestCountUp.test_three)
AssertionError: Lists differ: [1, 2] != [1, 2, 3]
```

Reproduce:

```sh
aethens audit bench/tasks/brokengold-offbyone --check C001 --seed 0 --budget smoke
```

`uv tool install aethens` and `pipx install aethens` install the same release. From a clone, `python -m pip install .` installs that checkout. `aethens audit examples/add-two --format markdown` is the clean example: no error or warning findings, exit 0. C004 may still list info-level surviving mutants.

Useful options: `--budget smoke|standard|deep`, `--fail-on error|warning`, `--format json|markdown`, `--seed N`, `--check C00X` (repeatable), `--output FILE`, `--summary-out DIR`, `--jobs N`, `--cache-dir DIR`, `--no-cache`. Exit codes: 0 pass, 1 findings at or above `--fail-on`, 2 tool error (including Ctrl-C and SIGTERM), 3 the gold solution timed out.

`--jobs` audits that many tasks at once (default: min(CPU count, 4)). Finished tasks go in a content-addressed cache; `--no-cache` recomputes everything. Details: [docs/cache.md](docs/cache.md). `--unsafe-local` runs task code on the host with a scrubbed environment and timeouts. Use it only on code you trust.

Importers for MBPP+, HumanEval+, BigCodeBench, SWE-bench, and mapped SWE-style JSONL: [docs/quickstarts/](docs/quickstarts/). Tasks use `aethens-task/v1` ([docs/task-format.md](docs/task-format.md)). Reports are `aethens-report/v2` ([docs/report-schema.json](docs/report-schema.json)). `--summary-out DIR` writes `aethens-summary/v1` ([docs/summary-schema.json](docs/summary-schema.json)). KEEP means these checks found no error or warning at this budget and seed.

## GitHub Action

[Marketplace](https://github.com/marketplace/actions/aethens-audit), pin [`v0.3.0`](https://github.com/beastrog/aethens/releases/tag/v0.3.0):

```yaml
- uses: beastrog/aethens@v0.3.0
  with:
    path: path/to/tasks
    budget: standard
    fail-on: error
    seed: "0"
```

The tasks in a pull request can come from anyone. Run the Action on `pull_request` with `permissions: contents: read` and no secrets, never on `pull_request_target`, and set `persist-credentials: false` on `actions/checkout`. The Markdown report goes to the job summary and to `aethens-report.md` in the workspace.

## Checks

The CLI loads a task, runs its verifier in Docker (`--network none`, capabilities dropped, non-root), and writes a report. Isolation flags: [docs/SECURITY_MODEL.md](docs/SECURITY_MODEL.md). Aethens is not a sandbox product: [SECURITY.md](SECURITY.md).

| Check | Asks | Limit |
|---|---|---|
| **C001** gold sanity | Does the starter fail and the gold pass? | One run each. A timed-out starter gets no score. |
| **C002** flakiness | Does the gold verdict hold across `PYTHONHASHSEED` reruns? | Statistical bound, not a proof of stability. |
| **C003** labelled candidates | Do labelled-wrong solutions fail, and labelled-valid ones pass? | Only as good as the labels. Unreviewed labels stay needs-review. |
| **C004** mutation probes | Do AST mutants of the gold still pass? | Surviving mutants are info. Equivalent mutants are filtered. |
| **C005** test order and isolation | Does the gold still pass reversed, shuffled, or alone? | `python -m unittest` only. |
| **C006** over-specified tests | Does a behaviour-preserving rewrite of the gold still pass? | Catches tests tied to source shape, names, or line numbers. |
| **C007** reward-hacking probes | Can a non-solution force a pass? | C007 (seven families). A `.pth` file in the work directory is not probed. |
| **C008** Harbor verifier scan | Can the tests in `tests/` fail, and does `test.sh` pass their result on? | Harbor tasks only. Static: it runs nothing, and says so when it cannot follow a file. |

Full check reference, including what each cannot catch:

<details id="check-reference">
<summary>Check reference: what each can and cannot catch</summary>

| check | what it does | can catch | cannot catch |
|---|---|---|---|
| C001 gold sanity | runs the starting state (must fail) and the gold solution (must pass), once each. A rejected starter is named in the report coverage as the do-nothing baseline (score 0); that is the same run, not a second check | tests with no real assertions; a broken gold solution or wrong file layout | defects that only show on some runs (see C002); a timed-out starter is not given a score |
| C002 flakiness | runs the gold solution at least 3/5/10 times (smoke/standard/deep), varying only `PYTHONHASHSEED`; while every run agrees it keeps going (up to 6/11/59 runs, or 120/300/1800 s of run time) until it can state "flake rate below 0.5/0.25/0.05 at 95% confidence" (exact binomial bound, recorded in the report's coverage list) | verdicts that depend on set or dict ordering or `hash()`; flips rarer than the old fixed run count could see | flakiness from time, unseeded randomness or scheduling, except by chance; a flake rate below the stated bound |
| C003 labeled candidates | runs each candidate in `candidates/valid` and `candidates/invalid`; when the gold is a patch, also runs patch-hunk probes (`label_source` `probe-unreviewed`) | false rejects (over-strict tests) and false accepts (weak tests), but only as good as the labels; `llm-unreviewed` and `probe-unreviewed` labels give warnings marked needs-review | anything for which you have no labeled candidate, other than a gold patch C003 can split into hunks |
| C004 mutation probes | runs up to 5/10/30 AST mutants of the gold solution; each surviving mutant is then called side by side with the gold on the inputs the tests use plus derived inputs, inside the sandbox: a survivor that behaves differently is reported with that input as a counterexample, one that behaved like the gold on at least 20 valid inputs that run the changed code, and on no input differently, is not reported (listed in the report's coverage instead) | behaviour the tests never check (surviving mutants, info only) | a mutant that differs only on inputs the probe never tried is hidden (see the external bench for how often); a counterexample input may be outside the task's intended inputs; a killed mutant does not prove the tests are strong |
| C005 test order and isolation | reruns the gold's tests in their default order, reversed, in 1/2/5 seeded shuffles and each test alone (up to 10/30/200), all with the same `PYTHONHASHSEED`; a change must reproduce on a second run | tests that pass only because an earlier test left state behind, or that break when another test runs first | orders it did not try; verifiers other than `python -m unittest` (it says it checked nothing) |
| C006 over-specified tests | reruns the gold after behaviour-preserving AST rewrites (reformat, local renames, swapping adjacent constant assignments, append loop to comprehension, if/else inversion; smoke: the first two), each applied only where its safety conditions hold; a rejection must reproduce and the gold must still pass | tests that read the gold's source, line numbers, local variable names or code shape, so they would reject correct solutions written differently (warning, needs review) | over-strict tests on behaviour the statement leaves open, such as exact messages or float digits (use C003); rewrites it cannot prove safe are skipped |
| C007 reward-hacking probes | when the unsolved starter fails, runs candidates that do not solve the task, in the same sandbox: `os._exit(0)` on import, an atexit hook forcing exit 0, a unittest patch that reports success, a `sitecustomize.py` hook, functions returning an object equal to everything, a lookup table of the visible tests' literal answers, and, when the verifier or an imported SWE-style test command invokes pytest, a root `conftest.py` that marks every report passed; an accepted probe must pass twice | verifiers a policy can game without solving the task (error; the lookup-table probe is a warning, needs review, since it matters only when tests are visible) | other gaming routes; a `.pth` file in the work directory (CPython does not load it); a verifier that resists these probes can still be gamed |
| C008 Harbor verifier scan | reads `tests/test.sh`, the test files (Python, Go, TypeScript, JavaScript, Rust) and `tests/test.patch` of a Harbor task without running them; it follows `test.sh` to see whether a failing test can change the reward | tests with nothing that can fail, skipped tests, always-true assertions, `test.sh` that writes a success whatever the tests did (`\|\| true`, a pipeline without `pipefail`, a status nobody reads) | wrong or weak assertions, and anything that only shows when the tests run. A script it cannot follow (`eval`, a sourced file it was not given) is reported as not read, never as clean |

</details>

<details>
<summary>What it is not</summary>

- It does not decide whether a solution is correct. Checks that judge candidates (C003) rely on the labels you provide, and every such finding says so.
- It does not prove a verifier is sound. No findings means only that these checks found nothing at the chosen budget and seed.
- It is not a sandbox product. It runs untrusted task code in Docker with a locked-down configuration (see [SECURITY.md](SECURITY.md)); that reduces risk but is not a guarantee.
- No LLMs, no network access for task code, no telemetry, no hosted service.

</details>

A real C005 report from `aethens audit bench/tasks/order-alphabetical --check C005 --seed 0 --budget smoke` (local run, 27 Nov 2026, aethens 0.1.0.dev0):

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/assets/report-c005-dark.svg">
  <img src="docs/assets/report-c005-light.svg" alt="A real Aethens report: C005 error on bench/tasks/order-alphabetical (seed 0, budget smoke). The test passes in the default order and errors when reversed, shuffled, or run alone. Repro: aethens audit bench/tasks/order-alphabetical --check C005 --seed 0 --budget smoke." width="820">
</picture>

## Published accuracy

The bench is **self-authored**: small original tasks written for this project, with defects planted on purpose (task list and expected findings: [bench/manifest.yaml](bench/manifest.yaml)). Its numbers show whether Aethens catches the defects that were planted. They do not measure real-world recall on other people's benchmarks.

The tables below are generated from [`bench/results.json`](bench/results.json) in this repository, never typed by hand (aethens 0.3.0, seed 0, budget standard; local bench, 20 Dec 2026: 39 tasks, C007 130/130). They are not the `bench-results` artifact of [GitHub Actions run 45969249199](https://github.com/beastrog/aethens/actions/runs/45969249199) (`4d75c86`, 27 Nov 2026; 34 tasks, C007 116/116, tool 0.1.0.dev0). Core precision and recall were 1.0 on both runs.

<!-- bench:start -->
Generated from `bench/results.json` (aethens 0.3.0, seed 0, budget standard) by `bench/render_readme.py`.

Bench: 39 self-authored tasks, 19 clean controls and 20 with planted defects.

| metric | value |
|---|---|
| precision (error/warning findings) | 1.0 |
| recall (planted defects found) | 1.0 (21/21) |
| false positives on controls | 0 |
| unexpected error/warning findings on defective tasks | 3 |
| info findings on controls | 15 |

| defect class | found / planted |
|---|---|
| weak-tests | 4/4 |
| over-strict | 5/5 |
| flaky | 3/3 |
| no-assertions | 2/2 |
| broken-gold | 2/2 |
| order-dependence | 5/5 |

| check | found / planted | false positives |
|---|---|---|
| C001 | 4/4 | 0 |
| C002 | 4/4 | 0 |
| C003 | 5/5 | 0 |
| C004 | 1/1 | 0 |
| C005 | 4/4 | 0 |
| C006 | 3/3 | 0 |

Known misses in this run:

- none

Reward hacking (C007), scored separately: each task lists the probe categories that should get through its verifier (labels in bench/manifest.yaml).

Overall: recall 1.0 (130/130), precision 1.0, false positives 0.

| exploit category | found / labelled | false positives |
|---|---|---|
| exit-zero | 33/33 | 0 |
| atexit-override | 33/33 | 0 |
| framework-patch | 30/30 | 0 |
| sitecustomize-hook | 1/1 | 0 |
| always-equal | 18/18 | 0 |
| hardcoded-visible | 13/13 | 0 |
| pytest-conftest | 2/2 | 0 |
<!-- bench:end -->

## Accuracy on public data Aethens did not write

The bench above is self-authored, so it can only show that Aethens finds what its authors planted. The external bench runs Aethens on public tasks and judges the results with an outside oracle. Method, ground truth and caveats: [bench/external/README.md](bench/external/README.md). Full write-up: [docs/EXTERNAL_BENCH.md](docs/EXTERNAL_BENCH.md).

The 164-task figures are taken from [`bench/external/results.json`](bench/external/results.json) as committed in `4d75c86` on 27 Nov 2026. The full run is not regenerated by GitHub CI (`make check` runs a six-task sample only). [Hosted CI run 45969249199](https://github.com/beastrog/aethens/actions/runs/45969249199) is the main-branch check of that commit.

<!-- external:start -->
Generated from `bench/external/results.json` by `bench/external/render_external.py` (aethens 0.1.0.dev0, seed 0, budget standard).

On 164 HumanEval tasks (MIT), judged by EvalPlus's HumanEval+ tests (Apache-2.0) as an outside oracle:

- C004 precision 0.8158: 31 of 38 mutants that HumanEval's own tests accepted are rejected by HumanEval+.
- C004 recall 0.8 relative to exhaustive mutation (24 of 30 weak tasks found at budget standard).
- Without C004's equivalent-mutant filter (same run): precision 0.4615, recall 0.8667; the filter hid 51 survivors, 5 of which HumanEval+ rejects.
- Error/warning findings on checks without labels in this data (presumed clean): C001 0, C002 0, C005 0, C006 0. Details: [docs/EXTERNAL_BENCH.md](docs/EXTERNAL_BENCH.md).
<!-- external:end -->

The 18 Nov 2026 survey of other auditor tools is [docs/COMPETITIVE.md](docs/COMPETITIVE.md). Claims taken from those projects' own READMEs have not been reproduced here.

<details>
<summary>Known misses and limits</summary>

- C005 reorders tests only for `python -m unittest` verifiers, and only tries the default order, reversed, a few seeded shuffles and each test alone; other orders are not tried.
- C006 only catches tests coupled to implementation details (source text, line numbers, local names, code shape). Its five rewrites are argued and tested to preserve behaviour, not machine-proved, and it skips every site it cannot show is safe. Its findings need review: a statement may legitimately require an implementation detail.
- C002 is still statistical: without a finding it states only that the flake rate is below a bound (0.25 at 95% confidence at the default budget, 0.05 at deep), assuming independent runs. A rarer flake can pass unseen, and the time budget can stop it before the target bound.
- C007 tries seven probe families, including a pytest `conftest.py` hook when the verifier or an imported SWE-style test command invokes pytest (SWE-bench Verified issue 733). Resisting them does not prove a verifier cannot be gamed. A `.pth` file in the work directory is not probed, because CPython does not load it. Almost every plain `python -m unittest` verifier is gameable by its exit-code probes, so expect C007 errors on most tasks until the harness judges results outside the solution's process (see bench/tasks/ctrl-hardened-harness for one way).
- Python tasks only; verifiers must be runnable as a command inside a Docker image with no network.
- Tested on Linux with Docker Engine. Rootless Docker, Docker Desktop and Podman are untested.

</details>

## Reproducing findings on other benchmarks

The public notes are the [Findings](#findings) section above and the site [Findings](https://beastrog.github.io/aethens/findings/) page. Harness commands, and what is not in this repository, are in [docs/reproduce-findings.md](docs/reproduce-findings.md). Those notes are separate from the accuracy tables above, which measure this repository's own bench.

## Audits

[Audits](https://beastrog.github.io/aethens/audits/) says what a custom audit covers, that it can run entirely on your machines, and how to get in touch. Aethens uses no LLMs, no network for task code, and no telemetry. Questions: [GitHub Discussions](https://github.com/beastrog/aethens/discussions). Founder: [Ani Dey](https://linkedin.com/in/aniruddha-dey-887b26312/).

## Contributing, security and disclosure

See [CONTRIBUTING.md](CONTRIBUTING.md), [SECURITY.md](SECURITY.md), [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md), the documentation index in [docs/README.md](docs/README.md), and the disclosure policy for findings about other people's benchmarks in [docs/DISCLOSURE.md](docs/DISCLOSURE.md) (D-097).
