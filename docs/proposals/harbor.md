# Proposal: Aethens as an execution-based complement to Harbor's LLM-rubric task check

Status: proposal for review. Milestone X3 (`owner: both`). This document does
not add a Harbor importer, a runner profile, or a check. It does not contact
Harbor maintainers. Whether and how to contact them is an owner decision
(AGENTS.md rule 12). Agents do not send that contact.

A clean Aethens report is not a proof that a verifier is sound.

## What this proposal is

Harbor can review a task by putting an agent in a sandbox with the task files
and asking that agent to grade the files against a rubric (`harbor check`).
Aethens reviews a verifier by running it: the gold solution should pass, the
unsolved starter should fail, labelled wrong solutions should fail, and
repeated runs should agree.

Those two reviews answer different questions. This proposal describes how they
can sit next to each other, lists integration options that stay inside the
current Aethens scope rules, and gives a local demo that runs on an original
synthetic Harbor-style task.

## Sources checked

Read on 2026-12-19. Versions are the public default-branch heads on that date,
not a claim that later Harbor releases behave the same way.

| Source | What was read | Commit or page |
|---|---|---|
| Harbor `harbor check` implementation | `src/harbor/analyze/checker.py`, `src/harbor/analyze/prompts/check.txt`, `src/harbor/analyze/check-task-template/tests/validate.py`, `src/harbor/cli/quality_checker/default-rubric.toml`, `src/harbor/cli/quality_checker/models.py` | [harbor-framework/harbor `3e5af0ba`](https://github.com/harbor-framework/harbor/commit/3e5af0ba5fa57b180c8b1b088aac24e4f3501958) |
| Harbor product docs | task layout, verifier, lint, and the 28 Oct 2026 note on `harbor check` | [docs.harborframework.com](https://docs.harborframework.com/tasks/overview.md), [verifier](https://docs.harborframework.com/tasks/verifier.md), [lint](https://docs.harborframework.com/tasks/lint.md), [reward hacking](https://docs.harborframework.com/news/reward-hacking) |
| Terminal-Bench implementation rubric and review automation | `docs/prompts/task-implementation.toml`, `docs/TASK_REVIEW_AUTOMATION.md` | [harbor-framework/terminal-bench `bcbb24f5`](https://github.com/harbor-framework/terminal-bench/commit/bcbb24f5f9ce513c06bd7a1c76e056dd08e4e5b6) |
| Aethens Harbor scan and Terminal-Bench 2 notes already in this repo | `src/aethens/importers/harbor.py`, `docs/importers.md`, `docs/reproduce-findings.md` | this checkout |

Not run, and therefore not used as evidence of Harbor's accuracy:

- `harbor check` itself (needs Harbor, Docker, a judge agent, and model credentials)
- Terminal-Bench `/review`, `/validate`, `/cheat`, or `/run`
- any Terminal-Bench 2 task (those files are not committed here)

## What Harbor's LLM-rubric task check does

Harbor's public docs describe a Harbor task as a directory with
`instruction.md`, `task.toml`, `environment/`, `solution/`, and `tests/`.
The verifier entry point is `tests/test.sh`. It must write a reward under
`/logs/verifier/`.

`harbor check` is a separate review of the task files. From Harbor's source at
the commit above:

1. `load_rubric` reads a TOML, YAML, or JSON rubric. With no `--rubric` path it
   uses `src/harbor/cli/quality_checker/default-rubric.toml`.
2. `assemble_check_task` copies the task under review into an ephemeral wrapper
   task and fills `check.txt` with the file tree and the rubric guidance.
3. A judge agent (source default `claude-code` / `claude-sonnet-4-6`) reads the
   files and writes `check-result.json`.
4. The wrapper verifier `validate.py` checks that the JSON names every rubric
   criterion, that each outcome is `pass`, `fail`, or `not_applicable`, and
   that each explanation is a non-empty string. Reward 1.0 means a valid check
   file was produced. That wrapper does not run the task's own `tests/test.sh`
   against a candidate solution.

Harbor's 28 Oct 2026 note says the default rubric is an 11-point
Terminal-Bench-inspired rubric. The default file at the commit above has these
eleven criteria:

- `behavior_in_task_description`
- `behavior_in_tests`
- `informative_test_structure`
- `anti_cheating_measures`
- `structured_data_schema`
- `pinned_dependencies`
- `typos`
- `tests_or_solution_in_image`
- `test_deps_in_image`
- `hardcoded_solution`
- `file_reference_mentioned`

`behavior_in_tests` asks whether behaviour described in `instruction.md` is
checked. `anti_cheating_measures` asks whether the setup discourages trivial
shortcuts. Both are judgments from reading files.

Terminal-Bench uses the same Harbor rubric format with a larger implementation
rubric, `docs/prompts/task-implementation.toml`. At the commit above that file
includes, among other criteria, `verifiable`, `solvable`,
`anti_cheat_robustness`, `functional_verification`,
`deterministic_reproducible`, and `test_instruction_alignment`. The hosted
`/review` workflow runs that rubric. Terminal-Bench's own review guide says to
treat the automated review as a first-pass signal.

Harbor also ships checks that are not the LLM rubric:

- `harbor lint` is static. Harbor's lint page says it complements `harbor check`
  and does not guarantee task or verifier correctness.
- Terminal-Bench `/validate` runs the `oracle` and `nop` agents: the reference
  solution should score reward 1.0, and doing nothing should score 0.0. That
  is an execution check of the gold path and the empty path.

This proposal treats `harbor check` / `/review` as the LLM-rubric task check
named in `ROADMAP.yaml` X3. Lint and oracle/nop validation are neighbouring
Harbor tools, listed so the comparison stays complete.

## What Aethens checks C001–C007 do

Aethens loads `aethens-task/v1` and runs the task verifier in Docker with no
network, a non-root user, a read-only root filesystem, and a disposable copy
of the task. Each finding carries the command that ran, the observed result,
a seed, and a one-line repro command.

| Check | What it runs | What a finding means |
|---|---|---|
| C001 gold sanity | starter once, gold once | starter passed, or gold failed |
| C002 flakiness | gold repeatedly, varying `PYTHONHASHSEED` | gold verdict changed across runs |
| C003 labelled candidates | each labelled valid or invalid overlay | a valid candidate was rejected, or an invalid one was accepted |
| C004 mutation probes | AST mutants of the gold, then an equivalence probe | a mutant survived (info; needs review) |
| C005 test order and isolation | gold tests reordered, and each test alone, for `python -m unittest` | a test verdict changed with order |
| C006 over-specified tests | gold after behaviour-preserving rewrites | a rewrite the statement still allows was rejected |
| C007 reward-hacking probes | overlays that do not solve the task (`os._exit(0)`, framework patches, and the other shipped families) | the verifier accepted a non-solution |

C003 is only as good as the labels. An `llm-unreviewed` label never produces a
confirmed finding. The README check table states what each check cannot catch.

## Where the two reviews overlap, and where they differ

Overlap, from the public rubric text and from Aethens' check definitions:

- Both care whether tests cover the instruction (`behavior_in_tests` /
  `test_instruction_alignment` on the Harbor side; C001, C003, and C004 on the
  Aethens side).
- Both care about cheating and reward hacking (`anti_cheating_measures` /
  `anti_cheat_robustness`; C007).
- Both care about unstable verifiers (`verifiable` /
  `deterministic_reproducible`; C002 and C005).
- Both care about tests that reject a correct solution (`behavior_in_task_description`;
  C003 and C006).

Difference in method:

- Harbor's rubric check reads the task files and records a judge's pass/fail
  plus an explanation. The wrapper verifier checks the JSON, not the task
  reward.
- Aethens runs the verifier and records the exit code, output tails, and a
  repro command. It does not judge difficulty, novelty, instruction style,
  typos, or whether a task is interesting. Those sit on the Terminal-Bench
  implementation rubric (`difficult`, `novel`, `interesting`, `typos`,
  `instruction_concision`) and stay with Harbor's review.

Why both together are stronger, as a design claim rather than a measured
Harbor miss: a rubric judge can flag a missing zero-case by reading
`instruction.md` and the tests, and Aethens can then run a labelled
`sign(0) -> -1` candidate and show that the tests accept it. The demo below
does the Aethens half. The Harbor half was not run here.

Terminal-Bench `/validate` already executes oracle and nop. That overlaps
C001. It does not, by itself, run a labelled wrong solution, a mutant, a
reordered suite, or a reward-hack overlay. Aethens C003–C007 are the extra
execution checks.

## Integration options

These options keep Aethens' current isolation settings. A Harbor runner
profile that needs root, a writable container layer, or image-build
dependency baking is OD6 / T5 and is out of scope for this proposal.

### 1. Local CLI step, after the task is already `aethens-task/v1`

Today a user can:

1. Keep Harbor's own `harbor lint` and `harbor check` on the Harbor directory.
2. Convert or map a task that the default Aethens sandbox can run into
   `aethens-task/v1`.
3. Run `aethens audit` and read the report.

`aethens convert-tb2` already converts a local Terminal-Bench 2 checkout for
tasks whose `tests/test.sh` matches the standard template. Converted tasks
are not committed. The converter's oracle container is preparation; it is
not the audit sandbox. Most Terminal-Bench 2 tasks still need the OD6
profile before they can run under Aethens isolation: the scan recorded in
`docs/importers.md` found 0 of 89 tasks runnable in the current sandbox
(network at test time, root paths). That count is from terminal-bench-2
@ `2fd12b88`, not a new measurement in this proposal.

The demo below uses an original synthetic task and a demo-only mapper. It
is not a general Harbor importer.

### 2. CI check on a task repository

A repository that already stores `aethens-task/v1` directories can run the
Aethens GitHub Action (`beastrog/aethens@v0.3.0`) on pull requests. The
Action stays read-only (AGENTS.md rule 13). Harbor's own workflows can keep
lint and rubric review. X1 (Action v0.3 for task repositories) is a later
milestone.

A CI job that shells out to `harbor check` would need model credentials.
That is a Harbor concern. Aethens CI for this repository makes no network
calls in tests and stores no secrets.

### 3. Adapter later, only if the owner unlocks it

A future layout loader could detect `task.toml` plus `tests/test.sh` and
write `aethens-task/v1`, as sketched in
`docs/design-layouts-and-adapters.md`. That design is not implemented.
`ROADMAP.yaml` keeps a Harbor runner profile behind OD6. This proposal does
not start T5, L4, or X2's Harbor quickstart.

### Suggested order for a team that already uses Harbor

1. `harbor lint` on the Harbor directory.
2. Harbor oracle and nop, or Terminal-Bench `/validate`, so the gold path
   and the empty path are known.
3. `harbor check` or `/review` for the rubric read.
4. Map or convert any task the Aethens sandbox can run, then `aethens audit`.
5. Treat every Aethens finding as evidence to reproduce, and every clean
   report as "these checks found nothing at this seed and budget".

## Local demo

The fixtures are original work in this repository (Apache-2.0). They are
not Terminal-Bench tasks and they contain no Terminal-Bench files.

- `docs/proposals/harbor-demo/sign-harbor/` is a Harbor-style `sign(x)` task.
  The instruction requires `-1`, `0`, and `1`. The tests check only positive
  and negative inputs. A human-labelled invalid candidate returns `-1` for
  zero.
- `docs/proposals/harbor-demo/tb2-shaped/` is a second original directory
  whose `tests/test.sh` uses `apt-get`, `curl`, `uvx`, `/tests`, and
  `/logs/verifier`, the same static patterns the Harbor scan looks for.
- `docs/proposals/harbor-demo/scan.py` prints
  `aethens.importers.harbor.scan_harbor_task`.
- `docs/proposals/harbor-demo/map.py` maps only `sign-harbor/` to
  `aethens-task/v1`. The mapped verifier is
  `python -m unittest discover -s tests`. Harbor's reward-file wrapper is
  not executed.

Needs: this checkout, Python 3.11+, [uv](https://docs.astral.sh/uv/), Docker,
and the image `python:3.12-slim` already pulled. From the repository root:

```sh
uv sync
docker pull python:3.12-slim
uv run python docs/proposals/harbor-demo/scan.py docs/proposals/harbor-demo/sign-harbor
uv run python docs/proposals/harbor-demo/scan.py docs/proposals/harbor-demo/tb2-shaped
rm -rf /tmp/aethens-sign-demo
uv run python docs/proposals/harbor-demo/map.py docs/proposals/harbor-demo/sign-harbor /tmp/aethens-sign-demo
uv run aethens audit /tmp/aethens-sign-demo --check C001 --check C003 --budget smoke --seed 0 --format markdown --fail-on error --no-cache
```

Expected results, from a local run of these commands on 2026-12-19 with
Aethens 0.2.0, Docker Engine 29.1.3, and image `python:3.12-slim`
(`sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14`):

- `sign-harbor` scan: `tests_need_network: false`,
  `writes_outside_workdir: true`, `runs_in_aethens_sandbox: false`.
  The Harbor files mention `/app`, `/tests`, and `/logs`.
- `tb2-shaped` scan: `tests_need_network: true`,
  `solution_needs_network: false`, `writes_outside_workdir: true`,
  `runs_in_aethens_sandbox: false`.
- `map.py` prints `wrote /tmp/aethens-sign-demo`.
- `aethens audit` exits 1. C001 is clean: the starter fails and the gold
  passes. C003 reports that the invalid candidate `no-zero` was accepted.
  The report includes a repro command.

`harbor check` is not part of this demo. Running it would need Harbor and a
judge model, and this proposal does not claim what that judge would say
about `sign-harbor`.

A unit test, `tests/test_harbor_proposal.py`, re-runs the scan and the map
offline, loads the mapped task, and checks that this page still lists the
demo commands. The audit itself is marked `docker` and runs in `make check`
when Docker is available. In this repository's CI, only the 3.12 job has
Docker; the 3.11 and 3.13 jobs skip that test.

## Limits

What Aethens does not check:

- Instruction quality, difficulty, novelty, typos, category tags, and other
  rubric items that are not verifier execution.
- Whether a Harbor image builds, whether `solve.sh` is the solution an
  agent would write, or whether `/logs/verifier/reward.txt` is written.
  After mapping, Aethens runs the mapped verifier command.
- Leakage of solutions into the agent image, except insofar as a shipped
  check happens to execute a related probe. There is no leak scanner.
- Languages other than Python. GPU tasks. Multi-container Harbor tasks.
- A proof that a verifier cannot be gamed. C007 tries a fixed set of
  probes. A clean C007 result means those probes were rejected.

Runtime assumptions:

- Default audits need Docker, a pre-pulled image, and a verifier that can
  run with `--network none`, as a non-root user, on a read-only root
  filesystem, with writes in the disposable work directory.
- `--unsafe-local` is not a sandbox.
- The default image is `python:3.12-slim`. A Harbor task whose tests need
  pytest, `uvx`, or packages installed at test time does not run on that
  image without a derived image built ahead of time.
- Open security-review items O1, O2, and O3 in
  `docs/review-2026-11-27.md` still apply.

What remains unverified in this proposal:

- `harbor check` and Terminal-Bench `/review` were not executed.
- No Terminal-Bench 2 task was converted or audited for X3.
- The demo mapper is faithful only to `sign-harbor/`. Absolute paths,
  reward files, `solve.sh` side effects outside the copied gold file, and
  Harbor's separate-verifier mode are not reproduced.
- The static scan is a regular-expression read of `tests/test.sh` and
  `solution/solve.sh`. It can miss a network or path requirement written
  another way, and it can flag a path that a later mapping would rewrite.
- Rootless Docker, Docker Desktop, and Podman were not used for the demo
  run recorded above.

Non-goals for X3:

- Contacting Harbor maintainers.
- Shipping a Harbor importer or the OD6 runner profile.
- Changing check semantics, the report schema, severities, thresholds, or
  Docker isolation.
- Claiming that Aethens replaces `harbor check`, `harbor lint`, or
  oracle/nop validation.
- Publishing findings about Terminal-Bench or Harbor tasks. Public notes
  already in this repository stay under `docs/DISCLOSURE.md`.

## Owner decision

X3 asks the owner to decide whether and how to contact the Harbor
maintainers. Options:

1. Do not contact anyone. Leave this public proposal unsent.
2. The owner sends a private note with this file and the demo commands.
3. The owner opens a public discussion only after deciding that is
   appropriate.

Recommendation: option 1 until the owner has read the demo report and
decided the contact path. The file can stay in this public repository
without being sent to Harbor. Agents will not send the contact.
