# Real-world results: Aethens on public benchmarks

This page reports how Aethens behaves on public benchmarks it did not write: what was run, how
long it took, and how accurate each check was after **every finding was checked by hand**. It is
about Aethens' accuracy, not a list of other people's bugs.

**Disclosure.** Per [DISCLOSURE.md](DISCLOSURE.md), only confirmed, manually and live-verified
true positives may be published, and each public finding names the commit SHA, image digest, and
reproduction steps. Unverified findings stay in the gitignored `audits/private/` directory. This
page therefore gives per-check tallies and finding *classes*, never task ids, per-finding
verdicts, or the disclosure draft. The owner approved naming MBPP+ and HumanEval+ on this page.
Notices for these two audits have not been sent; drafts stay in `audits/private/`.

## What was run

The first audits ran on 27 Nov 2026. Finding counts below were regenerated on 19 Dec 2026 on
current `main` (seed 0, budget `standard`, checks C001 C002 C004 C006) with
`bench/real/run_real.py` and `bench/real/tally_results.py`. Wall times are from that re-run.

| benchmark (export) | licence | tasks | checks | wall time | tool errors |
|---|---|---|---|---|---|
| MBPP+ (HF `evalplus/mbppplus`) | Apache-2.0 (MBPP: CC-BY-4.0) | 378 | C001 C002 C004 C006 | 1232.8 s (4 workers) | 0 |
| HumanEval+ (HF `evalplus/humanevalplus`) | Apache-2.0 (HumanEval: MIT) | 164 | C001 C002 C004 C006 | 769.1 s (4 workers) | 0 |

Seed 0, budget `standard`, default sandbox (no network, read-only rootfs, non-root, 1 GiB, 1 CPU,
256 pids). Re-run host: 4 vCPUs. Per task: median 8.6 s (MBPP+) and 11.8 s (HumanEval+); slowest
360.3 s and 212.0 s. The 27 Nov 2026 run on an 8-vCPU host recorded 1144.8 s (6 workers) and
704.9 s (5 workers); those times are historical. BigCodeBench and SWE-bench Verified import and
run (see [importers.md](importers.md)); full audits of those are not done yet. Terminal-Bench 2:
0 of 89 tasks can run in the default sandbox (D-084). The opt-in `--profile harbor` is documented
in [importers.md](importers.md) and [tb2-harbor-coverage.md](tb2-harbor-coverage.md).

Regenerated finding counts (`tally_results.py`):

| check | MBPP+ | HumanEval+ |
|---|---|---|
| C001 gold sanity | 1 | 1 |
| C002 flakiness | 0 | 0 |
| C006 over-specification | 0 | 0 |
| C004 reported (D-065 + D-087, current default) | 17 | 5 |
| C004 filtered as equivalent | 57 | 54 |
| C004 unfiltered survivors (reported + filtered) | 74 | 59 |
| C002 coverage | 378 golds, each 11/11 passes | 164 golds, each 11/11 passes |

C002 standard budget needs 11 agreeing runs to state flake rate below 0.25 at 95% confidence.
The MBPP+ C001 finding is exit 137 (out of memory) at 1 GiB; `reproduce_verdicts.py` reran that
gold at 4 GiB and it passed (exit 0, not OOM). The HumanEval+ C001 finding is exit 1 at 1 GiB
and still exit 1 at 4 GiB.

## Accuracy, every finding checked by hand

The TP / FP / uncertain columns are the 27 Nov 2026 hand review. Per-finding verdicts stay in
`audits/private/`. This checkout does not contain those files, so `tally_results.py --verdicts`
was not rerun here. The finding counts those verdicts attach to match the regenerated table
above, except the HumanEval+ filtered-survivor count (see the last row).

Verdict scale: **TP** = a valid input (allowed by the statement and inside the task's own test
domain) on which the accepted candidate is wrong, reproduced in the sandbox; **FP-equivalent** =
the mutant behaves like the gold on every valid input; **FP-out-of-domain** = it differs only on
inputs the statement excludes; **uncertain** = the statement or the gold is ambiguous there.

| check | benchmark | findings | TP | FP | uncertain | notes |
|---|---|---|---|---|---|---|
| C001 gold sanity | MBPP+ | 1 | 0 | 1 | 0 | FP from Aethens' 1 GiB limit: the gold passes with 4 GiB |
| C001 gold sanity | HumanEval+ | 1 | 1 | 0 | 0 | gold still fails at 4 GiB; class already described below |
| C002 flakiness | both | 0 | - | - | - | 542 golds, each 11/11 passes: flake rate < 0.25 at 95% |
| C006 over-specification | both | 0 | - | - | - | |
| C004 surviving mutants, no filter | MBPP+ | 74 | 16 | 52 (41 equiv., 11 out-of-domain) | 6 | precision 23.5% of decided |
| C004 with D-065 filter | MBPP+ | 14 | 5 | 4 | 5 | 55.6%; keeps 5 of the 16 TPs; 27 Nov, before D-087 |
| C004 with D-065 + D-087 (PR #22, approved OD4, merged) | MBPP+ | 17 | 8 | 4 | 5 | 66.7%; keeps 8 of the 16 TPs |
| C004 with D-065 + D-087 | HumanEval+ | 5 | 2 | 3 (out-of-domain) | 0 | 54 survivors filtered as equivalent (30 tasks) |

Every TP was reproduced in the sandbox with `bench/real/reproduce_verdicts.py`: the task's full
verifier accepts the mutant, and gold and mutant return different results on the stated input.

Classes of confirmed weaknesses (no task ids on this page):
- a generated test helper that computes a comparison but never asserts it, so any output passes;
- missing edge inputs: one-element and two-element lists, a single small number, negative inputs
  that the task's own inputs already include elsewhere, values in (0, 1) for float lists;
- a reference test that rejects every solution, the reference included.

## What this taught us about Aethens

1. **C004's equivalent-mutant filter trades recall for precision, and real data shows how much.**
   On MBPP+ the D-065 filter cut reported survivors from 74 to 14 and raised precision from 23.5%
   to 55.6%, but hid 11 of 16 confirmed TPs. Most hidden TPs differ from the gold on a single
   specific input that the input derivation does not produce.
2. **A real bug in the filter (fixed as D-087, PR #22, approved OD4).** Golds that return objects without value equality
   (`re.Match`) looked nondeterministic to the probe, so it kept only the inputs where they returned
   None and declared "return None" mutants equivalent. Comparing such objects by `repr`, and making
   the verdict inconclusive when the gold disagrees with itself, recovers 3 TPs and adds no FP.
3. **Out-of-domain counterexamples are the main remaining FP class** (duplicates in a
   duplicate-free array, a prime where the statement excludes primes). The probe has no spec;
   precondition inference is in IDEAS.
4. **C001 needs to say when the cause may be a resource limit.** The MBPP+ C001 finding was an
   out-of-memory kill at 1 GiB; the wording "gold or tests are wrong" overstates it. Proposed
   change (needs owner approval): name the limit when the gold was OOM-killed or timed out.
5. **Fidelity caveat.** Aethens runs the HF exports' test code verbatim. The official EvalPlus
   harness uses its own oracle, so a defect in an export does not always affect EvalPlus scores
   (and vice versa). Every finding records which harness it applies to.

## Reproduce

```bash
uv run --no-project --with pyarrow python bench/real/fetch_real.py mbppplus   # pinned sha256
uv run python bench/external/fetch.py        # HumanEval+ (HF revision d32357cf, pinned sha256)
docker build -t aethens-evalplus:py3.12 bench/real/images/evalplus
uv run aethens import mbppplus bench/real/data/mbppplus.jsonl bench/real/tasks/mbppplus
uv run aethens import humanevalplus bench/external/data/HumanEvalPlus.jsonl bench/real/tasks/heplus
uv run python bench/real/run_real.py bench/real/tasks/mbppplus OUT \
    --check C001 --check C002 --check C004 --check C006 --workers 4 --seed 0 --budget standard
uv run python bench/real/tally_results.py OUT
uv run python bench/real/tally_results.py OUT --verdicts VERDICTS.json
uv run python bench/real/reproduce_verdicts.py OUT bench/real/tasks/mbppplus VERDICTS.json
```

`bench/real/tally_results.py` regenerates the aggregate counts on this page from `run.json` and
the per-task reports. `bench/real/reproduce_verdicts.py` reruns each manual true positive in the
sandbox, and reruns each C001 gold at 4 GiB. The manual verdict files (`verdicts.json`, one entry
and reason per finding) stay in `audits/private/` until a finding meets the quality bar in
[DISCLOSURE.md](DISCLOSURE.md).
