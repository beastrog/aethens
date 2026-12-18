# Aethens 0.2.0

A local CLI and GitHub Action that runs a task's verifier in Docker and reports what was checked. This release is ready to tag. Publishing the GitHub Release runs the PyPI workflow. Do not also upload the same files with twine.

A clean report is not a proof that a verifier is sound.

## Highlights

- C007 reports a pytest `conftest.py` whose `pytest_runtest_makereport` hook marks every test passed, when the verifier command is pytest ([#44](https://github.com/beastrog/aethens/pull/44)). A `.pth` file in the work directory is not probed. Isolation flags are unchanged. Bench: 35 tasks, precision 1.0, recall 1.0 (20/20), 0 false positives, C007 121/121.
- `aethens probes` writes an unreviewed partial-gold overlay and one mutant from a task's own gold. `aethens convert-tb2` converts a local Terminal-Bench 2 checkout. Neither grades SWE-bench or Terminal-Bench ([#45](https://github.com/beastrog/aethens/pull/45)).
- When C001's unsolved starter is rejected, that same run is named in the report coverage as the do-nothing baseline, score 0 ([#46](https://github.com/beastrog/aethens/pull/46)). An accepted starter is still an error. A timed-out starter is not given a score.
- The seven C004 survivors that HumanEval+ did not reject are labelled: 0 equivalent, 5 out of precondition, 2 real gaps ([#41](https://github.com/beastrog/aethens/pull/41)). With the D-065 filter, external C004 precision is 0.8158 and recall is 0.8. Without the filter, on the same run: precision 0.4615, recall 0.8667. Those figures were not recomputed for this tag.
- README badges for all-time views ([#42](https://github.com/beastrog/aethens/pull/42)) and for all-time and 14-day unique visitors ([#43](https://github.com/beastrog/aethens/pull/43)). The visitor workflow is named `Traffic stats` (`.github/workflows/traffic.yml`) and can be run with `workflow_dispatch`. The badges stay unavailable until that workflow has run once with `TRAFFIC_TOKEN` set.
- Design only, not implemented: reading a local Terminal-Bench 2 or SWE-bench task, and RL adapters ([#47](https://github.com/beastrog/aethens/pull/47)). `docs/design-layouts-and-adapters.md`.
- Known gaps on the site and in the README match the list above ([#48](https://github.com/beastrog/aethens/pull/48)).

Also in this tree since 0.1.0, and not in the 0.1.0 changelog section: `aethens init`, clearer `--help`, tool-error hints, the public findings notes, and `docs/reproduce-findings.md`.

## Upgrade notes

- Install from the `v0.2.0` tag or, after this release is published, from PyPI. Until the tag exists, PyPI still serves 0.1.0.
- Action example: `beastrog/aethens@v0.2.0`. The Action installs Aethens from the pinned checkout.
- Report schema stays `aethens-report/v2`. The new do-nothing line is a coverage entry, not a new finding and not a schema change.
- `aethens audit` isolation is unchanged: no network, capabilities dropped, no new privileges, non-root, read-only root filesystem.
- `aethens convert-tb2` still runs the task's own `solve.sh` as root with network in a throwaway container. That is preparation, not the audit sandbox.

## Breaking changes

None. Existing `aethens audit` flags, exit codes (0, 1, 2, 3), and task format `aethens-task/v1` are unchanged. C007 can now report `pytest-conftest` on pytest verifiers that 0.1.0 did not probe. That is a new finding on those tasks, not a change to severities of the older categories.

## Not in 0.2.0

These pull requests are still open: [#3](https://github.com/beastrog/aethens/pull/3), [#11](https://github.com/beastrog/aethens/pull/11), [#12](https://github.com/beastrog/aethens/pull/12), [#16](https://github.com/beastrog/aethens/pull/16), [#22](https://github.com/beastrog/aethens/pull/22), [#23](https://github.com/beastrog/aethens/pull/23).

## Known gaps

- C007 does not probe a `.pth` file in the work directory.
- `aethens probes` does not write a C003 label and does not run the verifier.
- `aethens convert-tb2` does not grade Terminal-Bench 2. Converted tasks are not committed. The command is not part of `make check`.
- Harbor, SWE-bench, and RL adapters are not implemented.
- The 35-task bench tables are from `bench/results.json` (tool 0.1.0, seed 0, budget standard, 29 Nov 2026). They are not Actions run 45969249199 (34 tasks, C007 116/116). Core precision and recall were 1.0 on both.
- The 164-task HumanEval figures were not re-run for this tag. They remain the 0.1.0.dev0 external bench.

## Pull requests

- [#41](https://github.com/beastrog/aethens/pull/41) C004 survivor labels
- [#42](https://github.com/beastrog/aethens/pull/42) view badge
- [#43](https://github.com/beastrog/aethens/pull/43) unique-visitor badges
- [#44](https://github.com/beastrog/aethens/pull/44) C007 pytest conftest probe
- [#45](https://github.com/beastrog/aethens/pull/45) CLI probes and Terminal-Bench 2 converter
- [#46](https://github.com/beastrog/aethens/pull/46) do-nothing baseline
- [#47](https://github.com/beastrog/aethens/pull/47) layouts and RL adapter design
- [#48](https://github.com/beastrog/aethens/pull/48) known gaps and draft posts
