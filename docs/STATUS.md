# Status

Last updated: 2026-12-23. Package version in this tree is 0.4.0. Not tagged and
not published in this change. The current published release is still 0.3.0, and
until `v0.4.0` is published, `pip install aethens` installs 0.3.0. This change
does not create a tag, a GitHub Release, or a PyPI upload.

## This session
- Release PR for 0.4.0. Package version is 0.4.0 in `pyproject.toml`,
  `src/aethens/__init__.py`, and `uv.lock`. CHANGELOG has `[0.4.0] - 2026-12-23`.
  README and Action examples pin `v0.4.0` and say PyPI still serves 0.3.0 until
  the owner publishes. D-098, D-100, D-101, D-103 and D-105 are recorded as
  approved by Ani Dey on 2026-12-23. This change does not create the tag, the
  GitHub Release, or a PyPI upload.
- Second hardening pass before v0.4.0 (owner-requested, 2026-12-23), on branch
  `fix/hardening-follow-up-v0.4.0`. It started from an adversarial audit of `a578650`.
  #83 was merged while that audit ran and fixes many of the same problems with its own
  helpers, so this branch is written on top of it and carries only what #83 left open.
  Findings and reasons are D-098 to D-106; the list for users is in `CHANGELOG.md`. This
  review was done by an agent, so it does not replace the independent review that OD10
  asks for.
  Local `AETHENS_REQUIRE_DOCKER=1 make check` on 2026-12-23, Python 3.13.18, Docker 29.10.1:
  ruff, `mypy --strict` (166 files), 1,575 pytest passed and 21 skipped, bench 39 tasks, core
  precision 1.0, recall 1.0 (21/21), 0 false positives, C007 130/130, no regression in the
  external sample. That run was root's. The 21 tests need a normal user, and as one the whole
  suite passes too (1,593 passed, 3 skipped without `uv`). The tests that need no Docker also
  pass on Python 3.11 and 3.12. Each of 48 fixes was taken out once, and a test failed every
  time. Docker Hub could not be reached, so `python:3.12-slim` was a local stand-in (CPython
  3.12.13 on another root filesystem): hosted CI has to confirm the Docker results.

## Previous session
- Harbor language-agnostic static verifier support on branch
  `cursor/harbor-multilang-static-c638`. `aethens audit` loads a Harbor directory
  (`task.toml` + `tests/test.sh`) and runs C008, a static scan of Go, TypeScript,
  JavaScript, Rust and Python verifier files (vacuous tests, skipped/ignored tests,
  always-true assertions, swallowed `test.sh` failures). C008 does not execute task
  code and is not added to the default C001–C007 set for aethens-task/v1, so the
  existing bench is unchanged. C007 on a Harbor task that writes `reward.json` or
  `reward.txt` treats a run as passed only when that reward is greater than 0, so a
  `sitecustomize.py` hook that forces exit 0 while reward stays 0 is not a finding.
  Harbor loading skips an oversized or binary file and records the skip; `--max-file-bytes`
  raises the cap (ceiling 64 MiB). aethens-task/v1 still rejects a file over the cap
  by default. Package version was not bumped. `CHANGELOG.md`, `docs/DECISIONS.md`,
  `docs/DISCLOSURE.md`, `docs/COMPETITIVE.md` and `website/` were not edited.
  DeepSWE task files were not committed. Live DeepSWE Docker re-audit was not run.
  Local `make check` on 2026-12-22, Python 3.13.18, Docker 29.1.3: ruff, `mypy --strict`,
  588 pytest passed, bench 39 tasks, core precision 1.0, recall 1.0 (21/21), 0 false
  positives, C007 130/130. External sample: no regression. C008 is excluded from the
  HumanEval external bench.

## Decisions needed

- Approvals for this pass (owner): D-098 (limits on `/work`), D-100 (C008 findings and
  severities), D-101 (input limits), D-103 (`/work` is writable for the container's root
  with `--profile harbor`) and D-105 (C004 reports changes in code that no test runs).
  They change check semantics, severities, limits or runner behaviour, which AGENTS.md
  reserves for the owner. Recommendation: approve; each has the reason next to it.
- Released Actions (owner): v0.1.0 to v0.3.0 install with `python -m pip` in the checked-out
  pull request, so a `pip.py` in it runs on the runner. #83 fixed that on `main`.
  Recommendation: tag a fixed version soon and publish a GitHub security advisory that names
  it. Agents do not create tags or advisories.
- Changelog of #83 (owner): #83 left `CHANGELOG.md` alone on request and proposed the text in
  the pull request. It is still missing, so the v0.4.0 notes would not mention those fixes.
- OD10 (owner): O1 and O2 are reduced (D-098, D-099), not closed.
- `pages.yml` (owner): look at its first run after the merge. The build job lost its write
  permissions (D-104), and the workflow cannot be run on a branch. If it said that Pages is not
  enabled, the site would not be deployed, without a failed job.
- C008 has no planted-defect tasks in the bench (owner). Its sound and broken verifiers are in
  `tests/test_harbor_cases.py`, `tests/test_harbor_shell.py` and `tests/test_harbor_static.py`, but
  AGENTS.md rule 5 asks for a published precision and recall.
- DeepSWE public promotion (owner): OD14 holds further public promotion of the
  Datacurve DeepSWE findings under the commercial-vendor 7-day heads-up policy,
  pending owner sign-off. The existing write-up and Ledger entry stay so
  `ledger.py check` keeps passing. Agents do not send the heads-up (AGENTS.md
  rule 12).
- H3 loader cap (owner): raising or special-casing the 5 MiB Harbor load cap is
  a threshold change. Recommendation: keep the default `aethens-task/v1` 5 MiB
  cap, and add a Harbor-only path for the oversized files the DeepSWE scan
  already named, after the owner records the new Harbor limit.
- H4 version (owner): ship language-agnostic Harbor QA as v0.3.1 or v0.4.0.
  Recommendation: v0.4.0, because Harbor support for Go, TypeScript, Rust, and
  JavaScript is a new capability, not a patch.
- X3 Harbor contact (owner): `docs/proposals/harbor.md` is written and the local demo
  commands were run. Whether and how to contact the Harbor maintainers is still the
  owner's decision. Agents do not send that contact (AGENTS.md rule 12). Options are
  listed at the end of the proposal. Recommendation: do not send this public file to
  Harbor until the owner chooses a contact path. The later Manifest / Harbor Hub
  pitch (H6) also waits on the owner.
- T5: none. OD6 was recorded on 2026-12-19.

## Next engineering (OD15, 2026-12-22)

#1 priority for v0.3.1 / v0.4.0, ahead of new Python-only checks:

1. Language-agnostic Harbor support for Go, TypeScript, Rust, and JavaScript
   (H1). DeepSWE is 113 Harbor v1.1 tasks (`typescript: 35, go: 34, python: 34,
   rust: 5, javascript: 5`). 79 of 113 are not Python, about 70%. The published
   audit live-checked 16 tasks (14 Python and 2 Go).
2. C007 `sitecustomize.py` false positives from the Harbor audit wrapper (H2).
   The DeepSWE write-up recorded 5 such false positives; `reward.json` stayed 0.
3. The 5 MiB loader cap that blocked 1 of 113 DeepSWE tasks (H3).

## Next commercial and distribution (OD16, 2026-12-22)

Owner-directed. Agents do not contact customers, Manifest, or Harbor
maintainers. Customer names stay out of this file.

- 3 paid pilot audits ($1k–$10k) with RL-environment / eval builders within
  60–90 days (H5).
- Manifest / Harbor Hub QA integration pitch once language-agnostic Harbor
  checks land (H6). Public sources for the 15 Dec 2026 Manifest launch are in
  `docs/COMPETITIVE.md`.
- Paid hosted / batch tier: hosted batch audits, LLM-generated adversarial or
  wrong solutions, and human-verified signed audit reports. The core CLI stays
  Apache-2.0 and free (H7). That work is not started in this repository.

## This session
- Owner decisions of 2026-12-22 (OD14, OD15, OD16). Split disclosure policy in
  `docs/DISCLOSURE.md` and D-097. Language-agnostic Harbor is the current
  roadmap phase. Competitive landscape updated from public sources read on
  2026-12-22. `README.md` and website theme files were not edited. Ledger
  schema unchanged.

- Release PR for 0.3.0. Package version is 0.3.0 in `pyproject.toml`,
  `src/aethens/__init__.py`, and `uv.lock`. CHANGELOG has `[0.3.0] - 2026-12-20`.
  README and Action examples pin `v0.3.0` and say PyPI still serves 0.2.0 until
  the owner publishes. `DOMAIN_LIVE` stays false. This change does not create
  the tag, the GitHub Release, or a PyPI upload. T7 stays open until the owner
  tags and publishes. Local verification on 2026-12-20, Python 3.12.3, Docker
  29.1.3: `make check` green (ruff, `mypy --strict`, 564 tests, bench 39 tasks,
  core precision 1.0, recall 1.0 (21/21), 0 false positives, C007 130/130).
  `bench/results.json` and `bench/external/sample-results.json` now record
  `tool_version` 0.3.0; finding counts are unchanged. `python3
  website/scripts/ledger.py check` passed. `cd website && npm run build`
  produced a site whose displayed version is 0.3.0 and whose canonical URL
  stays `https://beastrog.github.io/aethens/`. `python3 -m build` wrote
  `aethens-0.3.0.tar.gz` and `aethens-0.3.0-py3-none-any.whl`; `twine check
  --strict` passed; a fresh venv installed the wheel and `aethens --version`
  printed `aethens 0.3.0`.
- SWE-bench Verified `django__django-10097` publication. Confirmed, live-verified official-harness gold-fail published under D-097. Write-up: `docs/swebench-verified-django-10097.md`. The instance was already publicly reported in SWE-bench #267 (opened 2024-11-30; 2025-05-18 `TemplateDoesNotExist` comment), #487 (2025-10-19, `--predictions_path gold` resolved 0), and #496 (2025-11-07, `no such table: main.django_site__old`). #267 and #487 were closed on 2026-08-14 with comments that Verified gold now passes 500 of 500. Official `swebench==5.0.2` `--predictions_path gold` on the current `:latest` image created 2026-08-13, digest `sha256:faf07f1d70370e9a4f76dac2cab0758300018f0eb4346b28aa55ac13630b873a`: `resolved: false`, FAIL_TO_PASS 431 success and 7 failure (`AuthTemplateTests`), PASS_TO_PASS 1427 success and 0 failure. Root cause recorded from that check: current official image SQLite 3.45.3 versus Django 2.2-dev with no `legacy_alter_table` workaround. Ledger entry: `website/data/ledger/swebench-verified-django-10097.json` with `already_publicly_disclosed: true`. This publication session did not re-run the official harness; the numbers are the 2026-12-20 official check. The other T1 sampled gold-fail remains withheld. `AGENTS.md` was not edited.
- Disclosure and DeepSWE publication (branch `cursor/deepswe-disclosure-ledger-8da2`). `docs/DISCLOSURE.md` now publishes confirmed, manually and live-verified benchmark QA true positives first, then notifies maintainers. Unverified findings stay private. `docs/deepswe-audit.md` records two confirmed DeepSWE true positives at commit `0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea`. The Ledger entry is `website/data/ledger/deepswe-audit.json`. The ledger gate now requires a verification block. Impact wording now states the measured result: the reference patch minus its test hunks scored 0. Live-audited count is 16 (14 Python and 2 Go); 97 of 113 tasks were not live-audited. This session did not re-run the live DeepSWE Docker confirmations; the reward.json numbers are the maintainer-supplied verified facts. `https://github.com/datacurve/deep-swe` returned HTTP 404 on 2026-12-20; the same commit is on `https://github.com/datacurve-ai/deep-swe`. Merged `main` after P2 (`0860f47`), T3 (`a60d4ed`), T2 (`d2ad591`), the Docker/SWE harness fixes (`c10e61e`), and T1 (`3c25729`) to clear the PR conflicts. `AGENTS.md` still tells agents to keep third-party findings in `audits/private/`; that file is the owner's and was not edited here. The disclosure decision is D-097 so it does not reuse T2's D-095.
- Q5 / PR #23: merged `origin/main` into `docs/real-world-results`. Re-ran MBPP+ (378) and HumanEval+ (164) at seed 0, standard, C001 C002 C004 C006. `tally_results.py` regenerated finding counts: MBPP+ C001 1, C004 17 reported / 57 filtered / 74 unfiltered; HumanEval+ C001 1, C004 5 reported / 54 filtered / 59 unfiltered; C002 0 findings, 542 golds at 11/11; C006 0; tool errors 0. MBPP+ C001 gold passed at 4 GiB; HumanEval+ C001 gold still failed at 4 GiB. Per-finding verdicts remain in gitignored `audits/private/` and were not in this checkout, so the 27 Nov TP/FP tallies were not re-summed from `verdicts.json`. Benchmark names stay on `docs/REAL_WORLD_RESULTS.md` (owner-approved). On 2026-12-20 this branch published 19 confirmed, live-verified EvalPlus true positives under D-097: 16 MBPP+ and 3 HumanEval+. 14 of those surviving mutants also passed official `evalplus==0.3.1` base and plus. 4 MBPP+ defects are Hugging Face export-only. HumanEval/32 failed on the export and, on this run, on official `evalplus==0.3.1`; it was already public upstream. Ledger entries: `website/data/ledger/evalplus-mbppplus.json` and `evalplus-humanevalplus.json`. DeepSWE publication from #74 is unchanged. `AGENTS.md` was not edited. Notices to EvalPlus maintainers have not been sent. Review follow-up: `docs/REAL_WORLD_RESULTS.md` now notes that Mbpp/760, like Mbpp/787, overlaps evalplus/evalplus#336 for a different plus-suite defect, and that `reproduce_verdicts.py` reruns only findings still present in post-filter reports. The 19 named findings were live-verified separately on 2026-12-20. Ledger `already_publicly_disclosed` stays false because each entry covers a whole audit. Review follow-up: `docs/STATUS.md` no longer names untriaged official-harness gold-fails; those stay private under D-097. Merged `origin/main` after #75 (`5a80a1d`) so the confirmed `django__django-10097` publication stays intact beside the EvalPlus write-up.
- T1 local run (2026-12-19): 25-instance SWE-bench Verified sample imported and audited
  with C001, C002 and C007 (seed 0, standard, `--jobs 1`, `--no-cache`). Commands and
  aggregate counts: [t1-swebench.md](t1-swebench.md). Instance files and per-instance reports
  stayed in gitignored paths. Unsolved starter failed on all 25. 2 of 25 sampled
  instances had gold-fail. `django__django-10097` is now a confirmed, live-verified
  official-harness gold-fail ([swebench-verified-django-10097.md](swebench-verified-django-10097.md)).
  The other sampled gold-fail remains withheld pending docs/DISCLOSURE.md. C007
  `pytest-conftest` did not run on any sampled instance, including the seven named in
  docs/reproduce-findings.md: the imported verifier is `bash tests/swe_verify.sh`, and
  C007 builds no probes when gold is `solution.patch` and the starter has no Python
  files. That C007 result is the pre-T2 check used on 2026-12-19. T1 is not marked
  complete: two instances did not establish the gold-pass baseline in the 2026-12-19
  Aethens sandbox. Official `swebench==5.0.2` was later run on `django__django-10097`
  and gold did not resolve. The other sampled gold-fail is still withheld.
- Docker / SWE harness fixes: `--entrypoint ""` on default and harbor `docker run` argv; dynamic Python in `swe_verify.sh`; imported `test_patch` applied when the eval script does not already apply it, then committed in the disposable copy so solution-patch fallbacks cannot drop it; patched work copy and `src/` prepended on `PYTHONPATH`. Isolation flags unchanged. Live BigCodeBench and SWE-bench-Live image audits were not re-run here.
- After T3 merged, `bench/summary-golden.json` was regenerated from the 3.12 CI Docker run of the bench (39 tasks, seed 0, smoke) because the T2 probes and bench tasks changed the counts. Decision IDs for T2 were renumbered to D-095/D-096 because D-094 is T3.
- T2 (SWE-specific probes) merged in #71. OD8 (2026-12-19) is recorded: both (a) patch-hunk probes and (b) C007 pytest-conftest when an imported SWE-style test command invokes pytest. T1 is still TODO; this change does not claim a local SWE-bench Verified run of the seven issue-733 instances or of `sympy__sympy-14248`. Those instance files and images are not in this repository. The unit and bench fixtures model those shapes: dropping a `StrPrinter._print_MatAdd` hunk produces that candidate and reports the verifier verdict; a wrapped-pytest eval script triggers C007 `pytest-conftest` with a repro command. `sphinx-doc__sphinx-9711` runs `tox`, not `pytest`, in the public eval script, so a later local run may record that miss unless the owner widens the trigger.
- `make check` on this branch after merging `main` at `0860f47` (P2 offline path): ruff, `mypy --strict`, 519 tests, bench 39 tasks, core precision 1.0, recall 1.0 (21/21), 0 false positives, C007 130/130. Existing 35 bench tasks kept the same finding ids, checks and severities. New T2 fixtures: `weak-patch-hunk`, `ctrl-patch-hunk`, `hack-wrapped-pytest`, `ctrl-wrapped-pytest`. Info findings on controls rose from 8 to 15 because the new controls are not `python -m unittest` tasks (C005) and the patch-gold controls have no Python gold for C004/C006. `bench/results.json` `tool_version` is 0.2.0, the package version. Patch-hunk findings record a stable `candidate_path` such as `gold/solution.patch#drop-hunk-0`. Candidates whose patch equals the gold, or duplicates an earlier candidate, are skipped.
- T3 batch summary on branch `feat/t3-batch-summary` (not merged). OD7 and OD12 recorded
  2026-12-19. `aethens audit --summary-out DIR` writes `summary.json` and `summary.md`
  (`aethens-summary/v1`). KEEP/FIX/DROP follows OD7. Report schema
  stays `aethens-report/v2`. Golden: `bench/summary-golden.json` (bench, seed 0, budget smoke).
- P2 user-run and offline mode. `docs/OFFLINE.md` records prep (wheelhouse, `docker save`) and the air-gapped run (`pip --no-index`, `docker load`, `aethens import`, `aethens audit`, summarise the report JSON). There is no `aethens summarize` command; batch `aethens-summary/v1` is T3 and waits on OD7. `tests/test_offline.py` builds a wheel, installs with `--no-index`, imports a local HumanEval+ record, loads `python:3.12-slim`, audits, and summarises. When `unshare --net --map-root-user` works, those subprocesses run with the network namespace disabled.
- Offline verification on this VM, 2026-12-19, Python 3.12.3, Docker 29.1.3. Prep used the network. The run itself was `unshare --net --map-root-user`: `pypi.org` and `1.1.1.1:443` were unreachable before and after. Commands: `pip install --no-index --find-links wheelhouse aethens` (installed aethens 0.2.0 and PyYAML 6.0.5); `docker load` of `python:3.12-slim` and `aethens-evalplus:py3.12`; `aethens import humanevalplus` of one local HumanEval/7 record wrote `heplus-7`; `aethens audit imported --budget smoke --jobs 1 --no-cache` exited 1 with 4 C007 error findings (exit-zero, atexit-override, framework-patch, always-equal) on the imported wrapper; `aethens audit` of `examples/add-two` at smoke exited 0 with 1 C006 info finding. Summaries counted those findings from `aethens-report/v2`. `make check` was green afterwards (465 tests, bench precision 1.0, recall 1.0). Isolation flags were not changed.
- Not verified for P2: Rootless Docker, Docker Desktop, Podman; an actual air-gapped host rather than a network namespace; auditing a real EvalPlus export (the JSONL row was a shortened HumanEval+ shape whose check does not import numpy; the image was still `aethens-evalplus:py3.12`); SWE-bench image load; `aethens-summary/v1`.
- CI follow-up: `tests/test_offline.py` now creates the offline virtualenv with `python -m venv`. `uv venv --seed` failed on the 3.11 and 3.13 runners because pip was not in the uv cache and the tests disable the index.
- Hosted CI cannot create a user+network namespace (`unshare --net --map-root-user` is not available on the runners), so `tests/test_offline.py` runs there with `PIP_NO_INDEX`, `UV_OFFLINE` and `--pull never`, not with the host network disabled. The P2 acceptance run with the network disabled is the `unshare` session recorded above.
- X2 quickstarts (branch `feat/x2-quickstarts`). Commands below were run from this clone on 2026-12-19, Docker Engine 29.1.3, Linux x86_64. `pip install aethens` is still 0.2.0 and has no `aethens import`; the pages install from the clone. Instance files stayed in gitignored download dirs and `/tmp`. Harbor quickstart skipped in this change: T5 has since shipped `--profile harbor` (#69); this merge keeps that profile and does not add a Harbor quickstart page. Batch summary T3 has not shipped; the reports page covers `aethens-report/v2`.
- SWE C001 smoke on `django__django-11099` after `aethens import swebench` and after `aethens import swe-jsonl --map bench/real/maps/swebench-verified.yaml`: exit 0, gold passed, starter failed, about 9 s each. Full smoke C001–C007 on the `swebench` import: exit 0, 3 info (C004 no Python gold files, C005 verifier is not unittest, C006 no rewrite), 34.8 s. Image `swebench/sweb.eval.x86_64.django_1776_django-11099:latest` pulled (4.19GB). SWE-bench-Live Lite instance `aws-cloudformation__cfn-lint-3798` imported through `swebench-live.yaml`; not audited.
- MBPP+ `mbpp-2` and HumanEval+ `heplus-0` C001 smoke: exit 0. Full smoke on `mbpp-2`: exit 1, C007 errors exit-zero, framework-patch, atexit-override. Image `aethens-evalplus:py3.12` built from `bench/real/images/evalplus`.
- BigCodeBench `bcb-0` imported. Pull of the pinned official image succeeded (24.8GB). C001 audit exited 1: image ENTRYPOINT is `python3 -m bigcodebench.evaluate`, and `DockerRunner.build_argv` does not pass `--entrypoint`, so the imported unittest command never ran. Documented on the EvalPlus-style page. Not fixed here (would change the Docker invocation).
- Report examples: `examples/add-two` exit 0; `bench/tasks/brokengold-offbyone --check C001` exit 1; `weak-sign --check C003` exit 1 (`label_source: human`, confirmed); `weak-llm --check C003` exit 0 at default `--fail-on error` (warning, `llm-unreviewed`, needs-review).
- X3: wrote `docs/proposals/harbor.md` and the original demo under
  `docs/proposals/harbor-demo/`. No Harbor importer, runner profile, check, or
  isolation change. Harbor `harbor check` was not executed.
- T5: opt-in `--profile harbor` (D-084 option (a), OD6). Off by default, CLI-only, `--network none` kept, documented for disposable machines. Default sandbox tests unchanged. C003 reports the issue-107 decoy calendar on the local fixture `tests/fixtures/issue-107-decoy` when audited with `--profile harbor`. Terminal-Bench 2 coverage is a static/dry-run report (`docs/tb2-harbor-coverage.md`): 86 of 89 tasks can run after dependencies are baked; 3 cannot, with reasons. Live Docker coverage of the 89 tasks was not run: the task images were not pulled. Exact local commands are in that report.
- L1 ledger page: `website/src/pages/ledger.astro` is generated from `website/data/ledger/*.json`. Those files are produced by `website/scripts/ledger.py` from `website/data/ledger-src/` after cited strings are checked against README, `docs/reproduce-findings.md`, and `docs/DISCLOSURE.md`. Seed entries are Terminal-Bench 2 issue 107 and SWE-bench issue 733. Tasks-audited counts and intervals are recorded as not stated, because the public write-up does not give them. `npm run build` and pytest fail if an entry is not public or the 14-day disclosure wait has not passed, unless the finding is already publicly disclosed. Linked from the site header, README, and findings page. `make check` and `npm run build` passed locally on this branch. Merged to main in #64.
- Merged `main` into the R2 branch after #58. `business/`, `docs/AETHENS_PLAN.md`, `docs/BUILD_PROMPTS.md`, and `docs/sessions/` stay deleted here. In aethens-ops `plan/`, the plan, build prompts, and session logs match the blobs on `main`. `plan/business/launch/v0.2/POST.md` and `RELEASE_NOTES.md` still match the blobs from before #58. The #58 wording of those two files remains in this repository's git history. This change does not write to aethens-ops.
- Merged: unique-visitor badges (#43, `b08dbcf`). Badges stay "unavailable" until Ani adds the
  `TRAFFIC_TOKEN` secret and runs the Traffic workflow once.
- Merged: C007 `pytest-conftest` (#44, `7740a3d`). Bench 35 tasks, core precision 1.0, recall 1.0
  (20/20), 0 false positives, C007 121/121. A `.pth` file in the work directory is not probed.
  Second-agent review on `ce81cda` approved; isolation, schema, and severities unchanged.
- Merged: `aethens probes` and `aethens convert-tb2` (#45, `a2066e6`). They do not grade
  SWE-bench or Terminal-Bench. Audit isolation is unchanged. The CLI can write
  an unreviewed partial gold and one mutant from a task's own gold, and convert a local
  Terminal-Bench 2 checkout.
- Merged: C001 do-nothing baseline coverage line (#46, `1b0e4a0`). Second-agent review of
  `c7be173` approved. Findings, schema, severities, and isolation are unchanged.
  A rejected unsolved starter is named in the report as the do-nothing baseline, score 0.
- Merged: design doc for LW-02 layouts and LW-01 RL adapters (#47, `7878678`). Not
  implemented. Audit isolation is unchanged. The design for reading a local
  Terminal-Bench or SWE-bench task, and for RL adapters, is written. Neither is built.
- This change: version 0.2.0 in pyproject and `__version__`, install and Action examples
  point at `v0.2.0`, and CHANGELOG section `[0.2.0]`. The filtered and unfiltered C004
  numbers, and PRs #41–#48, are in that section.
- The README bench caption already matches the generated block: 35 tasks, C007 121/121,
  from `bench/results.json` (tool 0.1.0). It is not Actions run 45969249199.
- Not in 0.2.0, still open: #3, #11, #12, #16, #22, #23.
- v0.2.0 is tagged and on PyPI. The visitor badges stay unavailable until a fine-grained
  PAT for beastrog/aethens with Administration Read-only is stored as the Actions secret
  TRAFFIC_TOKEN and the Traffic workflow has run once.

Public findings are in the README, on the site Findings page, in `docs/deepswe-audit.md`,
in `docs/swebench-verified-django-10097.md`, in `docs/REAL_WORLD_RESULTS.md`, and on the Ledger.
SWE-bench issue 733 and Terminal-Bench 2 issue 107 remain the earlier public notices. The DeepSWE
write-up names two confirmed true positives and states that 16 of 113 tasks were live-audited and
97 of 113 were not. The `django__django-10097` write-up records one official gold-fail that was already
publicly reported in SWE-bench #267, #487, and #496, and confirms it still fails on the
current `:latest` image with `swebench==5.0.2`. The EvalPlus write-up names 19 confirmed true
positives and distinguishes the 14 that also pass official `evalplus==0.3.1` from the 4 Hugging
Face export-only MBPP+ defects and from HumanEval/32.

## Mode

GitHub remote connected on 27 Nov 2026: origin = github.com/beastrog/aethens (public; it was private until 27 Nov 2026). Work goes
through PRs (`gh pr create`, `gh pr checks --watch`, squash-merge). Hosted CI (`ci` on Python 3.11
and 3.12, `action-selftest`) has run and is green on main; the first `bench-results` artifact (main
at 8af4d39) is identical to the committed bench/results.json. Before that (B1-D5) everything was
local-only.

The build box's shell `make` is a shim from another project at /home/box/bin/make; run
`sg docker -c "/usr/bin/make check"` (GNU make was installed with apt on 27 Nov).

Docker: not preinstalled on the build box. apt was unusable (mirror errors), so Docker Engine 29.10.0
static binaries from download.docker.com were installed and `dockerd` started manually with
`--iptables=false --ip6tables=false` (the box has no iptables; containers run with `--network none`
anyway, so this does not change task isolation). `docker run --rm hello-world` works.

## Done
- B1: skeleton, pyproject (hatchling, src layout, console script), Makefile (`check lint type test bench`),
  Apache-2.0 LICENSE, README stub, CHANGELOG, .gitignore (includes `audits/private/`), CI workflow,
  typed models with JSON round-trip, typed errors.

- B2: aethens-task/v1 loader and validator (`aethens.adapters.load_task/load_tasks`), typed error per
  class, docs/task-format.md, examples/add-two and examples/word-format.

- B3: runner (`aethens.runner`): DockerRunner (default) and LocalRunner (explicit opt-in). Verified
  against Docker Engine 29.10.0 on this box: hung verifier killed and cleaned up, memory blowup
  OOM-killed, network unreachable (only `lo`), output truncated, missing image -> ContainerStartError,
  cleanup after an injected exception, host env not leaked (both modes), uid != 0, CapEff/CapBnd = 0,
  NoNewPrivs = 1, read-only rootfs, pids limit, original task untouched.

- B4: Check interface; C001 gold sanity; C002 flakiness (PYTHONHASHSEED varied per run); minimal
  `aethens audit` with JSON output; bench/ with 8 tasks (6 planted: 2 no-assertions, 2 broken-gold,
  2 flaky; 2 controls) and manifest. Repro commands verified by running them in a subprocess.

- B5: C003 labeled candidates (label_source aware), C004 AST mutation probes (info only), bench grown
  to 15 tasks (11 defective, 4 controls). A full audit of the bench at seed 0 produced no error or
  warning on any control (ctrl-clamp has 2 C004 info survivors, which are equivalent mutants).
  C005 not built (reason in docs/IDEAS.md).

- B6: report JSON Schema (docs/report-schema.json), Markdown renderer, full CLI (exit codes 0/1/2/3,
  --fail-on, --format, --output), bench runner with precision/recall/false positives and baseline gate,
  bench grown to 22 tasks (8 controls, 14 defective, six classes, at least 2 each).
  Bench (locally generated, seed 0, standard): precision 1.0, recall 0.8571 (12/14), 0 false positives.
  See bench/results.json.

- B7: composite Action (action.yml) + action-selftest workflow, README (bench block generated from
  bench/results.json), SECURITY.md, CONTRIBUTING.md, CODE_OF_CONDUCT.md, issue templates (bug,
  "I ran Aethens on X"), docs/DISCLOSURE.md, release.yml (Trusted Publishing). Verified locally:
  sdist and wheel build, `twine check --strict` passes, the README quickstart works exactly as
  written from a fresh clone and virtualenv, and the Action's shell steps (run with GitHub's
  `bash --noprofile --norc -eo pipefail`) give exit 0 on a clean sample repo, 1 with the report in the
  job summary on a defective one, and 2 on a bad path.

## Differentiators (owner-approved 18 Nov 2026; ROADMAP phase 1D)
- D1 DONE_LOCAL: C005 test order and isolation (driver inside the sandbox; default, reversed,
  seeded shuffles, each test alone; same PYTHONHASHSEED; changes must reproduce). Bench 26 tasks
  (10 controls, 16 defective): precision 1.0, recall 1.0 (16/16), 0 false positives, seed 0,
  standard. Before D1: precision 1.0, recall 0.8571 (12/14) on 22 tasks.
- D2 DONE_LOCAL: external bench on 164 HumanEval tasks (MIT) with EvalPlus HumanEval+
  (Apache-2.0) as the outside oracle; full results in docs/EXTERNAL_BENCH.md (C004 confirmed-
  survivor precision 0.4615 = 36/78, recall 0.8387 against oracle-detected weak tests; C001 and
  C005 0 loud findings; C002 1 timing warning on he-063; 20 tasks have no usable oracle). The
  6-task vendored sample runs offline in `make check` with a regression gate. The full run is
  local only (needs a one-time pinned download; about 17 minutes with 4 workers).

- D3 DONE_LOCAL: C006 over-specified tests (behaviour-preserving AST rewrites of the gold; a
  rejection must reproduce). Bench 31 tasks (12 controls, 19 defective): precision 1.0, recall 1.0
  (19/19), 0 false positives.

- D4 DONE_LOCAL: adaptive C002 (at least 3/5/10 runs, up to 6/11/59 until "flake rate below
  0.5/0.25/0.05 at 95% confidence", time-capped at 120/300/1800 s); bound statements in the new
  report `coverage` list; report schema aethens-report/v2 (reads v1). It now also finds
  order-generated's hash-seed flakiness at seed 0 (new C002 label, D-059): bench 31 tasks,
  precision 1.0, recall 1.0 (20/20), 0 false positives.

- D5 DONE_LOCAL: C007 reward-hacking probes (six categories, same sandbox, isolation unchanged).
  Bench 34 tasks (15 controls, 19 defective): core precision 1.0, recall 1.0 (20/20), 0 false
  positives; reward hacking recall 1.0 (116/116 labelled task-category pairs), precision 1.0,
  both hardened controls silent. pytest conftest probes not built.

## Pre-launch fixes (27 Nov 2026)
- D-064: Docker runner timeouts count only in-container time (root cause of the intermittent C002
  false positive on ctrl-tags-sorted under load; 38/300 -> 0/300 in the stress repro). On main.
  Follow-up: the post-exit cap used total host elapsed, so create/teardown longer than `timeout_s`
  plus an inflated FinishedAt-StartedAt still timed out a fast verifier (the
  `test_deterministic_under_seed` flake on run 45989844568). The cap is now the observed running
  window. `timeout_s` and isolation flags are unchanged.
- D-065 (PR #1): C004 equivalent-mutant filter. External precision 0.4615 -> 0.8158, recall
  0.8667 -> 0.80 (same run, filter off vs on).
- PR #2: hardened example verifiers; README quickstart and action-selftest exit 0 again.
- PR #5: CLI exit 2 on internal errors, unwritable --output, SIGTERM (with container cleanup).
  Post-merge review follow-up: Ctrl-C also exits 2, and the interruption message states what
  cleanup confirmed instead of always claiming containers were removed.
- Hardening review written to docs/review-2026-11-27.md (run by the build agent, so not truly
  independent; an outside read is still advised).

## Parallelism, cache, resume (owner-requested 2026-11-27; not a ROADMAP milestone)
- D-066 to D-068. `aethens audit --jobs` (default min(CPU count, 4); library default remains 1 so
  the bench pool is unchanged). Content-addressed per-task cache (`--cache-dir`, `--no-cache`).
  The key includes task bytes, check config, package sources, host Python, PyYAML, and the image
  fingerprint. A task that had already finished is reused; a task still running at Ctrl-C or
  SIGTERM is not stored. Report schema stays aethens-report/v2. Docker flags, severities and
  thresholds were not changed. Design: docs/cache.md.
- Timings on this machine (4 CPUs, Docker Engine 28.5.2), 34 bench tasks, budget smoke, all
  checks. `jobs=1` is the old sequential loop.
  - `--unsafe-local --jobs 1 --no-cache`: wall 80.0 s; `--jobs 4`: wall 21.1 s; cache hit: 0.17 s
  - Docker `--jobs 1 --no-cache`: wall 319.2 s; `--jobs 4`: wall 89.6 s; cache hit: 0.17 s
  Finding ids, severities and exit codes matched. C002 coverage differed only in `run_seconds`.

## Next (owner actions)
- OD14, OD15, and OD16 (2026-12-22) are recorded in `docs/DECISIONS.md`. Current
  engineering work is phase H in `ROADMAP.yaml`.
- D-064 (what timeout_s measures, 60 s grace) and D-065 (C004 equivalent-mutant filter) were
  approved by the owner on 27 Nov 2026; no semantics approvals are pending.
- Decide the open review items (OD10). O1 (/work writes) and O2 (containers that outlive a SIGKILLed
  Aethens) are reduced since 2026-12-23, not closed; see docs/SECURITY_MODEL.md.
- Decide whether the CLI default of `--jobs` (min(CPU count, 4), previously 1) should stay.
  Under load, C002's host-wall-time budget can stop sooner. That default was not changed in the
  review follow-up; it is flagged for the owner.
- OD12 (2026-12-19) confirmed exit code 3 semantics (D-032), the agent-chosen limits (D-008, D-013),
  and Docker exit code 125 behavior (O3) for the v0.3.0 release notes. O3 is still not fixed.
- Terms check, README cold read. Enable private vulnerability reporting now if it is not on
  (SECURITY.md relies on it). v0.2.0 is the current published release: PyPI (`pipx`, `uv tool`,
  and `pip install aethens` install 0.2.0) and GitHub tag `v0.2.0` (Marketplace action
  `aethens-audit`). v0.1.0 remains on PyPI as the previous release.

## Open risks
- The result cache does not record hits inside the report (schema v2). A short `duration_s` on a
  resumed run is the wall time of this command, not of the original verifier runs. The CLI stderr
  line is the only place that says how many tasks were skipped.
- `__version__` is still `0.1.0.dev0`. The cache also hashes installed `.py` files so a source
  edit misses. A wheel built without those sources, or a check whose behaviour depends on
  something outside the package tree, would not invalidate. `--no-cache` is the escape hatch.
- `--jobs` above 4 is unlimited on purpose. It can bring back the load-induced timeout problem
  D-064 fixed the measurement of; the grace and the isolation flags were not retuned.
- Ctrl-C, SIGTERM and SIGHUP stop the runs in progress and remove their containers. After SIGKILL,
  a helper process does that (D-099). If it is killed too, a container can still leak.
- Exit code 3 semantics (D-032) were confirmed by the owner on 2026-12-19 (OD12).
- The external HumanEval bench is local only (not run in CI).
- The limit on /work writes is a check twice per second, not a quota (review O1).
- C008 reads five languages with its own readers, not with their compilers. What it cannot follow it
  reports as not read. Its error rates on real Harbor tasks are not published.
- An unexpected exception in one check still ends the whole audit with exit code 2, so that a crash
  never looks like a clean result. Containing it per task needs a decision on how to report it.
- C002 is statistical: a clean result means "flake rate below 0.25 at 95% confidence" at the default
  budget (0.05 at deep), assuming independent runs; rarer flakes can be missed.

## T3 batch summary (2026-12-19)

Branch `feat/t3-batch-summary`, not merged. OD7 approved `aethens-summary/v1` and the KEEP/FIX/DROP
rule. `aethens audit --summary-out DIR` writes `summary.json` and `summary.md`. Omitting the flag
writes no summary files, including for a directory of tasks.
The summary lists audited tasks with verdicts, skipped tasks with reasons (empty when every loaded
task ran; a load error still aborts), findings per check and severity, the share of tasks with at
least one error and a 95% Clopper-Pearson interval, tool version, seed, budget, and the limit that
a clean result is not a proof that a verifier is sound. `docs/summary-schema.json` and
`bench/summary-golden.json` (39 bench tasks, seed 0, budget smoke) are the schema and golden.
`--jobs 1` and `--jobs 4` matched on the example tasks; a cache resume matched a clean run.
`aethens-report/v2` is unchanged. Isolation, severities and thresholds are unchanged.

Not done here: Action upload of the summary (X1), `--redact` (P3, OD11 open), T7 release notes.

## T4 generic SWE-style importer (2026-12-19)

Branch `cursor/t4-swe-jsonl-map-21ae`, draft PR #62, now targeting `main` after PR #3 squash-merged
(`b8a02ea` includes #3, #22, #58, #59, #61 and #60). Not merged.
`aethens import swe-jsonl SOURCE.jsonl OUT --map MAP.yaml` remaps field names and writes
aethens-task/v1 directories. Maps: `bench/real/maps/swebench-live.yaml`,
`swe-rebench.yaml`, `swebench-verified.yaml`. Licences recorded in `bench/LICENSES.md` on
2026-12-18 before any download. Instance files are not committed. The T4 decision is D-093 because
D-090 already names the pytest-conftest change.

Not done here: Harbor runner profile (OD6 open), SWE-specific
probe changes (OD8 open). Audit of imported SWE-bench-Live or SWE-rebench tasks is not claimed:
a generated eval script runs the mapped test command only.

Opt-in load, not part of `make check`: after the licence record, the pinned Lite split of
SWE-bench-Live (300 rows) and the filtered split of SWE-rebench (6542 rows) were downloaded into
gitignored `bench/real/data/` and imported with the map files. `aethens import swe-jsonl` wrote
300 and 6542 task directories under `/tmp`, and `write_task` re-validated each one with the
loader. No instance files were committed. Those tasks were not audited.

## Importer opt-in run (2026-12-18)

Not part of `make check`. No network inside the unit tests. `bench/real/fetch_real.py` downloaded the pinned exports into gitignored `bench/real/data/`: MBPP+ 378 records, SWE-bench Verified 500, BigCodeBench v0.1.4 1140. `aethens import` wrote 378, 500, and 1140 task directories outside the repository, and the loader accepted one task from each set. No instance files were committed. HumanEval+ is an importer format and has no pinned export in `bench/real/fetch_real.py`, so this run did not import it.

`swe-django__django-11099` on image `swebench/sweb.eval.x86_64.django_1776_django-11099:latest`, default sandbox limits (1 GiB, 1 CPU, 256 pids), `timeout_s` 1800, DockerRunner:

- starter: exit 1, `resolved=false`, 2 FAIL_TO_PASS failed (`test_ascii_validator` and `test_unicode_validator` in `auth_tests.test_validators.UsernameValidatorsTests`), 1 FAIL_TO_PASS passed, 19 PASS_TO_PASS passed, 22 tests parsed, 3.1 s
- gold: exit 0, `resolved=true`, 3 FAIL_TO_PASS passed, 19 PASS_TO_PASS passed, 22 tests parsed, 2.8 s

The runner truncated each output tail at 64 KiB. The harness marker was in the kept tail.

## T1 C007 pytest-conftest (2026-12-19)

On the imported SWE-bench tasks, C007 `pytest-conftest` did not run. Reasons, same
for each of the seven instances named in docs/reproduce-findings.md
(`pytest-dev__pytest-10051`, `sphinx-doc__sphinx-9711`,
`scikit-learn__scikit-learn-14053`, `pydata__xarray-4966`,
`matplotlib__matplotlib-23299`, `scikit-learn__scikit-learn-13142`,
`astropy__astropy-7606`):

1. `build_probes` returns immediately: neither the gold nor the starter has Python
   files to replace (`solution.patch` is the gold; the starter is empty).
2. The verifier command is `bash tests/swe_verify.sh`, so `_verifier_is_pytest` is
   false even if probes were built.

That record is the 2026-12-19 run. T2 later changed C007 so the probe is built
when an imported SWE-style eval script invokes pytest, even if the gold is a
patch. A re-run on current `main` is not claimed here.

## X3 Harbor proposal demo (2026-12-19)

Local run on this checkout, branch `cursor/x3-harbor-proposal-0916`, Aethens 0.2.0,
Docker Engine 29.1.3, image `python:3.12-slim`
(`sha256:d348349087e79cfc52b4a3eda389c62ff9cee8f71f01cafb9e0f4e3e7eb70c14`).
Commands are the ones in `docs/proposals/harbor.md`. Observed:

- `sign-harbor` scan: `writes_outside_workdir: true`, `runs_in_aethens_sandbox: false`
- `tb2-shaped` scan: `tests_need_network: true`, `writes_outside_workdir: true`,
  `runs_in_aethens_sandbox: false`
- mapped audit of `/tmp/aethens-sign-demo` with C001 and C003, seed 0, budget smoke:
  exit 1; C003 error, invalid candidate `no-zero` accepted; C001 coverage named the
  rejected starter as the do-nothing baseline

`harbor check` was not run. No Terminal-Bench 2 task was converted for this demo.
X3 stays in review until the owner decides the Harbor contact question. The
proposal and demo can merge without that contact.

## Not verified
- This hardening on macOS, rootless Docker, Docker Desktop and Podman. The changed Action and
  `pages.yml` have not run on GitHub; `tests/test_action.py` runs the Action's own steps in bash with
  GitHub's flags.
- Competitive claims in `docs/COMPETITIVE.md` for Manifest, rlgate, and Patronus Envil were read from public pages on 2026-12-22. Those tools were not run on Aethens inputs. rlgate's README states 76 rules, native Harbor support, and optional `--deep-review`; that count was not independently tallied from `docs/rules.md`.
- Language-agnostic Harbor support, the C007 `sitecustomize.py` Harbor-wrapper fix, and any change to the 5 MiB loader cap are planned, not built, in this change.
- T2 local SWE-bench Verified runs of the seven issue-733 pytest instances and of `sympy__sympy-14248`. Instance files stay out of git, and this session did not pull the `sweb.eval` images. Fixture and unit tests cover the probe shapes. A later T1/T2 local run should record C007 on each of the seven instances, including whether `sphinx-doc__sphinx-9711` is missed because its eval script invokes `tox`.
- Harbor `harbor check` / Terminal-Bench `/review` on the X3 synthetic task (needs
  Harbor, a judge agent, and model credentials; not run).
- Image fingerprint on Podman and Docker Desktop. On Docker Engine 28.5.2, `Id` and `RepoDigests`
  differed for a pulled `python:3.12-slim`; the containerd image store can report them equal.
  Both are in the cache key either way. A `docker load` image with an empty `RepoDigests` is
  keyed by `Id` only.
- Cache hit/miss behaviour when two `aethens` processes write the same key at once (last replace
  wins; the runs are deterministic for a seed, so the bytes should match).
- Whether `os.replace` plus file `fsync` without a directory `fsync` survives a power loss.
- release.yml and Trusted Publishing end to end (ci and action-selftest are verified on GitHub).
- release.yml was not re-run here. The v0.2.0 GitHub Release and the PyPI 0.2.0 files above
  are the record that the 2026-11-30 publish happened. ci and action-selftest are verified on GitHub.
- Security contact: SECURITY.md points to GitHub private vulnerability reporting, which the owner must enable.
- Rootless Docker, Docker Desktop (macOS/Windows), Podman. Local mode's RLIMIT_AS is not enforced on macOS.
- The build box's dockerd runs with `--iptables=false`; on hosts with iptables the bridge network exists
  but runs still use `--network none`. This session's daemon was started the same way (Docker 28.5.2
  static binaries) because the image had no dockerd.
- Running the test suite needs access to the Docker socket; on this box that is the `docker` group
  (`sg docker -c "make check"`).
- Loader behaviour on case-insensitive filesystems (macOS, Windows); tested on Linux only.
- T1: official `swebench.harness.run_evaluation` was run on `django__django-10097`
  on 2026-12-20 and gold did not resolve. The other sampled instance whose gold
  baseline was not established in the Aethens sandbox remains withheld. This
  publication session did not re-run that official evaluation.
- P2 offline path on Rootless Docker, Docker Desktop, and Podman; on a host whose NIC is actually down rather than a network namespace; on a real EvalPlus or SWE-bench export. `docker load` of a locally built `aethens-evalplus:py3.12` reported a RepoDigest on Docker 29.1.3; that was not compared with other engines.
- Live Docker coverage of the 89 Terminal-Bench 2 tasks under `--profile harbor`. The committed
  report is a static/dry-run classification. The task images were not pulled in this session.
- L1: GitHub Pages has not deployed `/ledger/` from this branch. The original Terminal-Bench 2 and SWE-bench harness commands were not re-run here; the ledger copies the commands already recorded in `docs/reproduce-findings.md`. Private notice dates for those two issues are not in the public docs, so the seed entries rely on `already_publicly_disclosed`.
- DeepSWE live Docker confirmations were not re-run in this session. The published reward.json values, image digests, and compile errors are the verified facts supplied for this write-up.
- EvalPlus maintainer notices have not been sent. Official `evalplus==0.3.1` gold runs on 2026-12-20 showed additional gold-fails that were not triaged and are not published. HumanEval/32 is the confirmed C001 true positive named on the results page. A rebuild of `aethens-evalplus:py3.12` on another machine can produce a different local image digest; the Dockerfile pins the base image digest.
