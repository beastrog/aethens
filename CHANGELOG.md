# Changelog

All notable changes are recorded here. The format follows Keep a Changelog; versions follow SemVer.

## [Unreleased]

### Added
- README: shields.io badges for accumulated unique visitors and the latest 14-day unique count. A daily workflow writes them to the `stats` branch when the `TRAFFIC_TOKEN` secret is set, and skips without failing when it is not.
- Docs: the 7 C004 survivors HumanEval+ did not reject are labelled in `docs/EXTERNAL_BENCH.md` (0 equivalent, 4 out of precondition, 3 real gaps the oracle also misses), plus the 5 filter-hidden survivors HumanEval+ rejects. Precision 0.8158 and recall 0.8 are unchanged. The next planned check, in `ROADMAP.yaml`, is a C007 pytest `conftest.py` hook, citing SWE-bench issue 733.
- Public findings, in the README and on the site: a Terminal-Bench 2 broken solution scored full reward (3/3 tests, reward 1), and SWE-bench Verified graded wrong patches resolved on 9 instances (8 test gaps across 4 repositories, plus the sympy log-parser bug), linked to SWE-bench issue 733. `django__django-16631` is described as a test gap, not a Django security issue. The probes are not part of v0.1.0. Each result was confirmed with the benchmark's own harness.
- Docs: `docs/reproduce-findings.md` records how the two public findings (Terminal-Bench 2 issue 107 and SWE-bench issue 733) were confirmed with each benchmark's own harness. The probes are not in v0.1.0. Follow-ups are tracked as LW-01, LW-02 and LW-03 in `ROADMAP.yaml` and are not started. The short notes stay in the README Findings section and on the site Findings page.
- CLI: `aethens` and `aethens audit --help` now show a copy-paste example, the exit codes (0/1/2/3), what `--budget`, `--fail-on`, `--format` and `--seed` do, and the limit that a clean report is not a proof the verifier is sound.
- CLI: `aethens init [PATH]` writes a minimal `aethens-task/v1` task (default directory `aethens-task`) so an installed copy can be tried without cloning the repository. It refuses to overwrite existing files. The printed next step runs C001 only, and says that a full audit's C007 probes usually pass this plain unittest harness.
- CI: a non-required `website build` job runs `npm ci` and `npm run build` in `website/` on pull requests and pushes to main that touch `website/**`, `bench/results.json`, `bench/external/results.json`, or the workflow file. It does not deploy, and it is not a required ruleset check.
- Docs section on the marketing site at `/docs/`: getting started, CLI, checks C001–C007, GitHub Action, report format, and FAQ. The site header links to it.

### Changed
- CI: the website build job runs on every pull request, so a docs-only change still builds the site. It still does not deploy.
- CLI: a missing task, a `task.yaml` schema error, or Docker being unavailable still exits 2, and now prints an `aethens: hint:` line with the next step (`aethens init`, the task schema, or Docker / `--unsafe-local`). The exception text is unchanged. `aethens init` errors do not get that hint.
- Launch copy: the site and package metadata say version 0.1.0 (not on PyPI yet). Bench provenance stays `0.1.0.dev0`, which is the `tool_version` recorded in `bench/results.json`. Public docs no longer list audit prices. The hosted-CI card is labelled "Not available".
- v0.1.0 is on PyPI and the GitHub Marketplace. Public install text leads with `pipx install aethens` (`uv tool install` and `pip install` too); installing a clone is secondary. Action examples pin `beastrog/aethens@v0.1.0`.
- Site background: one fixed ground (fine dot grid, edge vignette, a warm spot that drifts a short way with the pointer) sits behind every page, including docs. The hero-only canvas field is removed. Touch and `prefers-reduced-motion` keep the ground still.
- The marketing site home page is short: hero, install command, a four-item strip, a findings teaser, and links. The problem, checks, example report, accuracy, comparison, and roadmap (audits and open source) each have their own page. Small interactions: reveal on scroll, a gold underline on nav links, a copy button on the install command, typed lines from a real report, and a card hover. `prefers-reduced-motion` leaves them still.

### Fixed
- Docker runner: the post-exit timeout cap now uses the host-monotonic time the container was observed running, not the full `docker run` wall time. The previous cap (total elapsed) still counted create and teardown, so a start or teardown longer than `timeout_s` combined with an inflated `FinishedAt - StartedAt` reported a fast verifier as timed out (`exit_code` `None`). That is the same symptom as `test_deterministic_under_seed` on hosted `check (3.12)` (run 45989844568, attempt 1): `[1, 1, None, 0, 1]` versus `[1, 1, 0, 0, 1]`. `timeout_s` still means in-container time; a genuinely slow run is still a timeout. Isolation settings are unchanged.

## [0.1.0] - 2026-11-27

### Added
- Community and repository metadata for a public open-source project: Contributor Covenant 2.1, contributing / support / governance guides, issue and pull-request templates, CODEOWNERS, Dependabot, a draft-only Release Drafter workflow, and a GitHub Sponsors button.
- `NOTICE` and `docs/LICENSING.md`, listing third-party notices and dependency licences. The sdist now ships both `LICENSE` and `NOTICE`.
- Documentation landing page at `docs/README.md`, and a redesigned root README with an in-repo wordmark, a real C005 report SVG, mermaid architecture, and generated bench tables.


### Changed
- CI: the `check` job matrix now includes Python 3.13. Docker-marked tests and the bench (`make check`) run only on 3.12; 3.11 and 3.13 run lint, mypy, and `pytest -m "not docker"`. Required-check names `check (3.11)` and `check (3.12)` are unchanged. Making `check (3.13)` a required ruleset check is an owner decision and is not done in this change.
- Marketing site published accuracy now cites hosted CI run 45969249199 (`4d75c86`): external C004 precision 0.8158 / recall 0.80 with the equivalent-mutant filter (0.4615 / 0.8667 without). `info_on_controls` is 6. The Pages workflow always builds the site so real build errors still fail, and skips deploy when Pages is not enabled. Contact is GitHub Discussions and the founder LinkedIn; no email.
- C004 filters equivalent mutants (D-065): each surviving mutant is run side by side with the gold, inside the sandbox, on the inputs the task's tests pass plus inputs derived from them. A survivor that behaves differently is reported with the counterexample input; one that behaves like the gold on at least 20 valid inputs is not reported and is listed in the report's coverage. Mutants with bytecode identical to the gold are never selected (TCE). On the external HumanEval bench: precision 0.4615 -> 0.8158, recall 0.8667 -> 0.80 (same run, filter off vs on). **Changes C004's output; owner approval requested.**

### Fixed
- Docker runner tests assert cleanup by this test's workdir bind mounts, not by requiring the global `label=aethens.run` container set to be unchanged, which flaked on a shared daemon. Leftover containers created by the test are still a failure; isolation settings are unchanged.
- Docker runner: the post-exit timeout check caps daemon `FinishedAt - StartedAt` by the host's elapsed wait, matching D-064. A forward clock jump (or a bogus timestamp pair) could previously mark a fast verifier as timed out (`exit_code` `None`), which made `test_deterministic_under_seed` fail on hosted `check (3.12)` with `[1, None, 0, 0, 1]` versus `[1, 1, 0, 0, 1]`. `timeout_s` still means in-container time; a genuinely slow run is still a timeout. Isolation settings are unchanged.
- CLI: an unexpected internal error, an unwritable `--output` path, SIGTERM and Ctrl-C now exit 2 (tool error) instead of 1 ("findings"), a traceback or a raw signal death. SIGTERM is turned into an exception so the Docker runner's normal cleanup (its `finally`, which removes the container) still runs; there is no separate sweep of `label=aethens.run=1`. The message states what cleanup confirmed: no container started, all removals confirmed, or the names of containers whose removal was not confirmed (hardening review F4-F6, post-merge review of #5).
- The example tasks (examples/add-two, examples/word-format) now use hardened tests: the solution runs in a separate `python -I` child, only its JSON answers are judged in the test process, type-strictly, with seeded hidden cases. C007 found their old verifiers gameable (exit-zero, atexit-override, framework-patch, always-equal; hardcoded-visible as a warning), which made the README quickstart and the action-selftest exit 1. C007 is unchanged; the old plain task is kept as the C007 unit-test fixture tests/fixtures/plain-add.
- Docker runner: `timeout_s` now limits the verifier's run time inside the container, not the time `docker run` spends creating, starting and removing it. On a heavily loaded host that overhead alone exceeded 20 s and turned passing runs into timeouts (the intermittent C002 false positive on bench control ctrl-tags-sorted). Total wall time per run is capped at `timeout_s + 60 s`. A kill sent before the container existed could also leave a hung verifier running for 30 s; container removal now retries with backoff (D-064). **Changes how timeouts are measured; owner approval requested.**

### Added
- D5: check C007 (reward-hacking probes): runs six families of non-solutions (early exit, atexit override, unittest patch, sitecustomize hook, always-equal objects, hardcoded visible answers) through the same sandbox and reports those the verifier accepts. Bench grows to 34 tasks with per-task exploit labels and per-category recall, scored separately from the core metrics; two hardened-harness controls stay silent.
- D4: C002 is adaptive: it keeps rerunning while the gold agrees until it can state "flake rate below p at 95% confidence" (p = 0.5/0.25/0.05 by budget, time-capped), and reports a 95% Clopper-Pearson interval when it finds flakiness. Report schema bumped to `aethens-report/v2`, which adds a `coverage` list; v1 reports still load.
- D3: check C006 (over-specified tests): reruns the gold after behaviour-preserving AST rewrites and warns (needs review) when the tests reject one. Bench grows to 31 tasks (3 planted over-specification defects, 2 controls).
- D2: external bench on public data Aethens did not write: HumanEval tasks (MIT) judged with EvalPlus HumanEval+ (Apache-2.0) as an outside oracle; per-check results generated into docs/EXTERNAL_BENCH.md and the README; a 6-task vendored sample runs offline in `make check` with a regression gate.
- D1: check C005 (test order and isolation): reruns the tests reversed, in seeded shuffles and one at a time, and reports every test whose verdict changes and reproduces. Bench grows to 26 tasks; order-alphabetical and order-generated are now caught (expected check moved to C005).
- B1: project skeleton, typed models (Task, Candidate, Finding, Report), typed errors, `make check`, CI workflow.
- B2: aethens-task/v1 loader and validator with typed errors; two example tasks; docs/task-format.md.
- B3: runner with Docker default (no network, memory/CPU/pids limits, read-only rootfs, all capabilities dropped, no-new-privileges, non-root, disposable copy, guaranteed cleanup) and explicit unsafe-local mode.
- B4: checks C001 (gold sanity) and C002 (flakiness), minimal `aethens audit` (JSON), first bench fixtures with manifest.
- B5: checks C003 (labeled candidates, label_source aware) and C004 (AST mutation probes, info only); bench grows to 15 tasks.
- B6: aethens-report/v1 JSON Schema, Markdown reports, full `aethens audit` CLI with exit codes 0/1/2/3, bench runner with precision/recall and a baseline regression gate; bench grows to 22 tasks.
- B7: composite GitHub Action, README with generated bench numbers and limits, SECURITY, CONTRIBUTING, CODE_OF_CONDUCT, issue templates, disclosure policy, release workflow with Trusted Publishing.
