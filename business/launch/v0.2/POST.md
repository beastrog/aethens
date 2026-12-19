# v0.2.0 draft posts

Drafts only. Do not post these. v0.2.0 was tagged and published on 2026-11-30. The unique-visitor badges stay
unavailable until the `TRAFFIC_TOKEN` secret exists and the Traffic workflow has run once.

Numbers below are the local bench in `bench/results.json` (tool recorded as 0.1.0,
seed 0, budget standard, 35 tasks): precision 1.0, recall 1.0 (20/20), 0 false
positives, C007 121/121. They are not Actions run 45969249199 (34 tasks, C007 116/116).
External C004 on HumanEval was not re-run: with the D-065 filter, precision 0.8158 and
recall 0.8; without it, on the same run, precision 0.4615 and recall 0.8667. A clean
report is not a proof that a verifier is sound.

Pull requests: [#41](https://github.com/beastrog/aethens/pull/41)
[#42](https://github.com/beastrog/aethens/pull/42)
[#43](https://github.com/beastrog/aethens/pull/43)
[#44](https://github.com/beastrog/aethens/pull/44)
[#45](https://github.com/beastrog/aethens/pull/45)
[#46](https://github.com/beastrog/aethens/pull/46)
[#47](https://github.com/beastrog/aethens/pull/47)
[#48](https://github.com/beastrog/aethens/pull/48).
#3, #11, #12, #16, #22, and #23 are still open and are not in 0.2.0.

## Hacker News

Aethens 0.2.0 is on PyPI: a local CLI that runs a task's verifier in a locked-down Docker
sandbox and reports what it actually checked.

Since 0.1.0: a pytest `conftest.py` hook that can mark every test passed is now a C007
finding (the same class of bug as SWE-bench #733). A rejected unsolved starter is named
in the report as the do-nothing baseline, score 0. `aethens probes` writes an unreviewed
partial gold and one mutant from your own task. `aethens convert-tb2` converts a local
Terminal-Bench 2 checkout. Layouts and RL adapters are designed and not built.

Self-authored bench: 35 tasks, precision 1.0, recall 1.0 (20/20), 0 false positives.
https://github.com/beastrog/aethens

## X

Aethens 0.2.0 is on PyPI. `pip install aethens` installs 0.2.0.

C007 now flags a pytest conftest hook that marks every test passed. A rejected starter
shows up as the do-nothing baseline, score 0. `aethens probes` and `aethens convert-tb2`
are in the CLI. They do not grade SWE-bench or Terminal-Bench.

35-task bench: precision 1.0, recall 20/20, 0 false positives. C007 121/121.
https://github.com/beastrog/aethens

## LinkedIn

Aethens 0.2.0 is released. It is a local CLI and a GitHub Action: it runs the
verifier in Docker and writes a report of what was checked.

Three things that came up after the first release are in the tree. A pytest conftest
hook that forces every test to pass is now reported. The unsolved starter, when the
verifier rejects it, is named as a do-nothing baseline with score 0. The CLI can write
an unreviewed partial-gold overlay and one mutant, and it can convert a local
Terminal-Bench 2 checkout. Reading those benchmarks directly, and RL adapters, are
written up as a design and are not implemented.

The planted-defect bench is 35 tasks, precision 1.0, recall 1.0 (20/20), 0 false
positives. A clean report still does not mean the verifier is sound.

https://github.com/beastrog/aethens

## Reddit

Aethens 0.2.0 is on PyPI (Apache-2.0). `pip install aethens` installs 0.2.0. It audits the verifier of a code task by
running it in Docker: no network, non-root, capabilities dropped.

New since 0.1.0:

- C007 reports a pytest `conftest.py` that marks every test passed (SWE-bench #733).
  A `.pth` file in the work directory is not probed.
- The report names a rejected unsolved starter as the do-nothing baseline, score 0.
- `aethens probes` writes an unreviewed partial gold and one mutant.
- `aethens convert-tb2` converts a local Terminal-Bench 2 checkout. It does not grade
  that benchmark. The audit sandbox flags are unchanged.

Bench: 35 self-authored tasks, precision 1.0, recall 1.0 (20/20), 0 false positives,
C007 121/121. HumanEval C004 with the equivalent-mutant filter: precision 0.8158 and
recall 0.8. Without the filter, same run: precision 0.4615 and recall 0.8667.

https://github.com/beastrog/aethens
