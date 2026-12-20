# Real-world results: Aethens on public benchmarks

This page reports how Aethens behaves on public benchmarks it did not write: what was run, how
long it took, how accurate each check was after **every finding was checked by hand**, and the
confirmed EvalPlus true positives that meet the quality bar in [DISCLOSURE.md](DISCLOSURE.md).

**Disclosure.** Per [DISCLOSURE.md](DISCLOSURE.md) and D-097, confirmed, manually and
live-verified true positives are published here and on the public Ledger, then maintainers are
notified. Each public finding names the dataset commit SHA, the Docker image digest, and
reproduction steps. Unverified findings stay in the gitignored `audits/private/` directory.
The owner approved naming MBPP+ and HumanEval+ on this page. Notices for these two audits have
not been sent. Tools and agents do not open issues or contact maintainers.

Public write-up date: 2026-12-20.
Verification recorded for publication: 2026-12-20.
Public record: <https://github.com/beastrog/aethens/blob/main/docs/REAL_WORLD_RESULTS.md>.
The generated Ledger is <https://beastrog.github.io/aethens/ledger/>.

## What was run

The first audits ran on 27 Nov 2026. Finding counts below were regenerated on 19 Dec 2026 on
current `main` (seed 0, budget `standard`, checks C001 C002 C004 C006) with
`bench/real/run_real.py` and `bench/real/tally_results.py`. Wall times are from that re-run.

Pinned datasets audited (Hugging Face head on 2026-12-19, still current on 2026-12-20):

| dataset | revision | file | sha256 | tasks | licence |
|---|---|---|---|---|---|
| `huggingface.co/datasets/evalplus/mbppplus` | `b2d74c91837c3f2a20c1299ae98133cbe7cfa077` | parquet | `dc20030b3788fccf617444edcb34138ef13d7e4fafd17bfcb8c1279dbb12399b` | 378 | Apache-2.0 (MBPP: CC-BY-4.0) |
| `huggingface.co/datasets/evalplus/humanevalplus` | `d32357cf319e50e9c8d8dab5ea876c72b0fd321b` | `test.jsonl` | `908377f1daf28dcb36846db73a5662b2e05a9907407c2696c89ad9d3b0b04492` | 164 | Apache-2.0 (HumanEval: MIT) |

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

Audit image: `aethens-evalplus:py3.12`, built from `bench/real/images/evalplus/Dockerfile`.
Base image digest: `sha256:191083cdf6c7bda8c76158983163ead5d5cf7b77cf3033e805bb0f5296f51b4b`
(`python:3.12-slim`). Locally built image digest on the 2026-12-20 verification host:
`sha256:c6c485c592f8dbfe1bb7a97530dde236d9df9be92866a51391ffc5a3655fa295`. A rebuild on another
machine can produce a different local digest; pin the Dockerfile base digest.

Official harness cross-check: `evalplus==0.3.1` (`python -m evalplus.evaluate`), MbppPlus v0.2.0
and HumanEvalPlus v0.1.10. Aethens runs the Hugging Face export test code. The official harness
uses its own inputs and oracle, so a defect in an export does not always change EvalPlus scores.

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

The TP / FP / uncertain columns are the 27 Nov 2026 hand review. Unverified per-finding verdicts
that do not meet the quality bar stay in `audits/private/`. This checkout does not contain those
files, so `tally_results.py --verdicts` was not rerun here. The finding counts those verdicts
attach to match the regenerated table above, except the HumanEval+ filtered-survivor count (see
the last row). The 19 confirmed true positives that meet D-097 are named in the next section.

Verdict scale: **TP** = a valid input (allowed by the statement and inside the task's own test
domain) on which the accepted candidate is wrong, reproduced in the sandbox; **FP-equivalent** =
the mutant behaves like the gold on every valid input; **FP-out-of-domain** = it differs only on
inputs the statement excludes; **uncertain** = the statement or the gold is ambiguous there.

| check | benchmark | findings | TP | FP | uncertain | notes |
|---|---|---|---|---|---|---|
| C001 gold sanity | MBPP+ | 1 | 0 | 1 | 0 | FP from Aethens' 1 GiB limit: the gold passes with 4 GiB |
| C001 gold sanity | HumanEval+ | 1 | 1 | 0 | 0 | gold still fails at 4 GiB; named below as HumanEval/32 |
| C002 flakiness | both | 0 | - | - | - | 542 golds, each 11/11 passes: flake rate < 0.25 at 95% |
| C006 over-specification | both | 0 | - | - | - | |
| C004 surviving mutants, no filter | MBPP+ | 74 | 16 | 52 (41 equiv., 11 out-of-domain) | 6 | precision 23.5% of decided |
| C004 with D-065 filter | MBPP+ | 14 | 5 | 4 | 5 | 55.6%; keeps 5 of the 16 TPs; 27 Nov, before D-087 |
| C004 with D-065 + D-087 (PR #22, approved OD4, merged) | MBPP+ | 17 | 8 | 4 | 5 | 66.7%; keeps 8 of the 16 TPs |
| C004 with D-065 + D-087 | HumanEval+ | 5 | 2 | 3 (out-of-domain) | 0 | 54 survivors filtered as equivalent (30 tasks) |

The 27 Nov 2026 hand review reproduced each TP in the sandbox: the task's full verifier accepts
the mutant, and gold and mutant return different results on the stated input.
`bench/real/reproduce_verdicts.py` reruns only the findings present in an audit's
`reports/*.json`. On the current default that is the post-filter set: 17 MBPP+ C004 survivors,
of which 8 of the 16 hand-checked TPs remain, and 5 HumanEval+ C004 survivors. Covering the TPs
that D-065 and D-087 filter out needs an unfiltered audit. The verdict files stay in gitignored
`audits/private/`, so this checkout cannot rerun that script as written. The 19 named findings
below were live-verified separately on 2026-12-20.

## Confirmed EvalPlus findings

Live verification on 2026-12-20 used the pinned exports above, image
`aethens-evalplus:py3.12` (`sha256:c6c485c592f8dbfe1bb7a97530dde236d9df9be92866a51391ffc5a3655fa295`),
and `evalplus==0.3.1`. Gold solutions passed the Hugging Face export tests on every named task
except HumanEval/32. Each C004 mutant below was accepted by the export verifier and differed
from the gold on the stated input.

Of these 19 confirmed findings, **14 surviving mutants also pass official `evalplus==0.3.1`
base and plus**. **4 MBPP+ defects are Hugging Face export-only**: official `evalplus==0.3.1`
rejects those mutants. HumanEval/32 is a C001 gold-fail on the export; on this 2026-12-20 run,
official `evalplus==0.3.1` also graded the HumanEval/32 reference fail on base and plus. That
HumanEval/32 defect was already public upstream.

### 14 findings that also pass official evalplus==0.3.1

These C004 mutants were accepted by the Hugging Face export tests and by official
`python -m evalplus.evaluate` base and plus on MbppPlus v0.2.0 / HumanEvalPlus v0.1.10.

12 MBPP+ input-coverage gaps (C004):

1. `Mbpp/9` (`find_Rotations`, `binop-swap`, input `('aa',)`, gold `1`, mutant `2`: empty loop on 2-char string)
2. `Mbpp/20` (`is_woodall`, `boolop-swap`, input `(-1,)`, gold `False`, mutant loops forever / TimeoutError)
3. `Mbpp/100` (`next_smallest_palindrome`, `constant-plus-one`, input `(196,)`, gold `202`, mutant `101`: carry bug)
4. `Mbpp/123` (`amicable_numbers_sum`, `constant-plus-one`, input `(219,)`, gold `0`, mutant `220`: scans `limit+1=220`)
5. `Mbpp/129` (`magic_square_test`, `return-none`, input `([[2, 7, 6], [4, 3, 8], [9, 5, 1]],)`, gold `False`, mutant `None`: diagonal branch never reached by non-magic test)
6. `Mbpp/133` (`sum_negativenum`, `constant-plus-one`, input `([0.5, -1],)`, gold `-1`, mutant `-0.5`: `x < 1` sums positive fractions in `(0, 1)`)
7. `Mbpp/166` (`find_even_pair`, `compare-boundary`, input `([2, 4],)`, gold `1`, mutant `0`: misses 2-element list)
8. `Mbpp/286` (`max_sub_array_sum_repeated`, `constant-plus-one`, input `([5], 1, 1)`, gold `5`, mutant `IndexError`)
9. `Mbpp/577` (`last_Digit_Factorial`, `constant-plus-one`, input `(3,)`, gold `6`, mutant `7`: no test input is `3`)
10. `Mbpp/751` (`check_min_heap`, `constant-plus-one`, input `([1, 2, 3, 4, 5, 6, 7, 8, 9, -80],)`, gold `False`, mutant `True`: recurses into wrong index)
11. `Mbpp/760` (`unique_Element`, `constant-plus-one`, input `([7],)`, gold `True`, mutant `IndexError` on 1-element list). Overlap with upstream [evalplus/evalplus#336](https://github.com/evalplus/evalplus/issues/336), which reports that the Mbpp/760 plus suite is passed by a constant function. The finding named here is a different defect: the tests accept a mutant that raises `IndexError` on a 1-element list.
12. `Mbpp/763` (`find_min_diff`, `binop-swap`, input `((0, 1000), 2)`, gold `1000`, mutant `200`: sentinel `10*20=200` caps result)

2 HumanEval+ input-coverage gaps (C004):

13. `HumanEval/90` (`next_smallest`, input `([10, 4],)`, `len <= 1` changed to `len <= 2`; gold `10`, mutant `None`)
14. `HumanEval/129` (`minPath`, input `([[1, 3], [2, 4]], 2)`, constant `1 -> 2` on `if y < N - 1` down-neighbour guard; gold `[1, 2]`, mutant `[1, 3]`)

These 14 results mean the official harness, on this run, also accepted a wrong candidate. They
do not mean every EvalPlus score is wrong, and they do not measure model pass@1.

### 4 MBPP+ Hugging Face export-only defects

Official `evalplus==0.3.1` rejects these mutants. The Hugging Face export tests accept them.

15. `Mbpp/737` (`check_str`, `return-none`, input `('annie',)`: generated assertion helper computes `exact_match` but never asserts it; any output passes). Official harness: base fail on `['annie']`, plus fail.
16. `Mbpp/787` (`text_match_three`, `return-none`, input `('abbb',)`: assertion helper never asserts; any output passes). Overlap with upstream [evalplus/evalplus#336](https://github.com/evalplus/evalplus/issues/336), which reports that the Mbpp/787 plus suite is passed by a constant function. The finding named here is a different defect: the export assertion helper never asserts. Official harness on this run: base fail on `['abbbba']`, plus pass.
17. `Mbpp/794` (`text_starta_endb`, `return-none`, input `('aabbbb',)`: assertion helper never asserts; any output passes). Official harness: base fail on `['aabbbb']`, plus fail.
18. `Mbpp/589` (`perfect_squares`, `return-none`, input `(-5, -1)`, gold `[]`, mutant `None`). The export helper treats an empty expected list as floats (`all([])` is true), raises `atol` from 0 to `1e-6`, then calls `np.allclose(None, [])`, which returns true. Official harness rejects the mutant on plus input `[-10, -1]`.

### 1 HumanEval+ C001 finding, already public upstream

19. `HumanEval/32` (`find_zero`): the Hugging Face export's check rejects every solution, including the reference, with `TypeError: Value after * must be an iterable, not float` from `assert _poly(*candidate(*inp), inp) <= 0.0001`. Already public in [evalplus/evalplus#125](https://github.com/evalplus/evalplus/issues/125), [#253](https://github.com/evalplus/evalplus/issues/253), and [#334](https://github.com/evalplus/evalplus/issues/334). On 2026-12-20, official `evalplus==0.3.1` also graded the HumanEval/32 reference `fail` on base and plus. Issue #334 reports a 0.3.1 bookkeeping bug that fails every HumanEval/32 solution. This page does not claim that a later EvalPlus git revision still fails the reference.

HumanEval/32 was already public upstream. Mbpp/760 and Mbpp/787 were already named in
evalplus/evalplus#336 for a different plus-suite defect. The Ledger entries keep
`already_publicly_disclosed: false` because each entry covers a whole audit, not only those
previously discussed tasks.

This page does not claim that MBPP+ or HumanEval+ have no other defects. A clean Aethens report
is not a proof that a verifier is sound.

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
uv run --no-project --with pyarrow python bench/real/fetch_real.py mbppplus
uv run python bench/external/fetch.py
docker build -t aethens-evalplus:py3.12 bench/real/images/evalplus
uv run aethens import mbppplus bench/real/data/mbppplus.jsonl bench/real/tasks/mbppplus
uv run aethens import humanevalplus bench/external/data/HumanEvalPlus.jsonl bench/real/tasks/heplus
uv run python bench/real/run_real.py bench/real/tasks/mbppplus OUT --check C001 --check C002 --check C004 --check C006 --workers 4 --seed 0 --budget standard
uv run python bench/real/tally_results.py OUT
uv run python bench/real/tally_results.py OUT --verdicts VERDICTS.json
uv run python bench/real/reproduce_verdicts.py OUT bench/real/tasks/mbppplus VERDICTS.json
uv run aethens import mbppplus bench/real/data/mbppplus.jsonl /tmp/aethens-mbpp --only 9
uv run aethens audit /tmp/aethens-mbpp/mbpp-9 --check C001 --check C004 --seed 0 --budget standard
uv run aethens import humanevalplus bench/external/data/HumanEvalPlus.jsonl /tmp/aethens-he --only HumanEval/32
uv run aethens audit /tmp/aethens-he/heplus-32 --check C001 --seed 0 --budget standard
python -m pip install evalplus==0.3.1
python -m evalplus.evaluate --dataset mbpp --samples samples.jsonl
python -m evalplus.evaluate --dataset humaneval --samples samples.jsonl
```

`bench/real/fetch_real.py mbppplus` checks parquet sha256
`dc20030b3788fccf617444edcb34138ef13d7e4fafd17bfcb8c1279dbb12399b` at revision
`b2d74c91837c3f2a20c1299ae98133cbe7cfa077`. `bench/external/fetch.py` checks HumanEval+
`test.jsonl` sha256 `908377f1daf28dcb36846db73a5662b2e05a9907407c2696c89ad9d3b0b04492` at
revision `d32357cf319e50e9c8d8dab5ea876c72b0fd321b`.

`bench/real/tally_results.py` regenerates the aggregate counts on this page from `run.json` and
the per-task reports. `bench/real/reproduce_verdicts.py` reruns the true positives that are still
present in `reports/*.json`, and reruns each C001 gold at 4 GiB. It does not see TPs that the
current C004 filter removed from those reports.

To cross-check one candidate with the official harness, write a `samples.jsonl` that contains
every task in that dataset (`evalplus.evaluate` requires a complete set). Put the candidate
solution on the named task and a passing solution on the others, then run
`python -m evalplus.evaluate`. These commands are not part of `make check`. Dataset files stay
out of git.

The 2026-12-20 verification fetched the pinned exports, rebuilt the image, imported the 19
named tasks, reran the export verifier on each gold and mutant, compared gold and mutant on the
stated input, and ran `evalplus==0.3.1` on gold and mutant sample files.
