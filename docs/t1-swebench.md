# T1: SWE-bench Verified sample

Opt-in local run for roadmap milestone T1. Not part of `make check`. Instance files
are downloaded, never committed ([DISCLOSURE.md](DISCLOSURE.md), OD3). Per-instance
reports stay in gitignored `audits/private/`.

## Sample

Pinned ids: [`bench/real/t1_swebench_verified_sample.yaml`](../bench/real/t1_swebench_verified_sample.yaml).
The list has all 25 sampled instance IDs in the deterministic `selection:` order.
It includes the seven pytest-conftest instances named in
[reproduce-findings.md](reproduce-findings.md) and `sympy__sympy-14248`. The YAML
records ids only. It does not record per-instance pass or fail outcomes.

## Reproduce

```sh
uv run --with pyarrow python bench/real/fetch_real.py swebench-verified
python bench/real/t1_swebench.py \
  --jsonl bench/real/data/swebench-verified.jsonl \
  --out audits/private/t1-swebench-verified
```

`--dry-run` imports and records C007 skip reasons without Docker. The runner pulls a
missing instance image unless `--skip-pull` is set. Audits use C001, C002 and C007,
seed 0, budget standard, `--jobs 1`, `--no-cache`. `--out` must be under
`audits/private/` or outside the repository.

## Run on 2026-12-19

Machine: Linux x86_64, 4 CPUs, Docker Engine 29.1.3, Aethens 0.2.0. Dataset
`SWE-bench/SWE-bench_Verified` at `78f471bf655a3137b2e8a75af1501690ec009ec3`.
Default sandbox limits (1 GiB, 1 CPU, 256 pids, `--network none`).

25 instances imported and audited. Total audit wall time 4649.9 s. Unsolved starter
failed on all 25. 2 of 25 sampled instances had gold-fail. The 2026-12-19 T1 record
withheld per-instance outcomes pending `docs/DISCLOSURE.md`. The runner exits 0 after
writing `run.json`, even when some instances miss that baseline.

C007 `pytest-conftest` did not run on any of the 25. On each of the seven named
instances the imported verifier is `bash tests/swe_verify.sh`, and C007 then built
no probes because neither the gold (`solution.patch`) nor the empty starter has
Python files to replace. T2 later changed that trigger: on current `main`, C007
builds `pytest-conftest` when the imported eval script invokes pytest, even if the
gold is a patch. This page records the 2026-12-19 run, which used the pre-T2 check.

## Confirmed official gold-fail: `django__django-10097`

On 2026-12-20, official `swebench==5.0.2` with `--predictions_path gold` did not resolve
`django__django-10097` on image
`swebench/sweb.eval.x86_64.django_1776_django-10097:latest`, digest
`sha256:faf07f1d70370e9a4f76dac2cab0758300018f0eb4346b28aa55ac13630b873a`.
`FAIL_TO_PASS`: 431 success, 7 failure. `PASS_TO_PASS`: 1427 success, 0 failure.
The 7 failures are `auth_tests.test_templates.AuthTemplateTests`. The instance was already
publicly reported in SWE-bench #267, #487, and #496. The write-up, prior-report credit,
SQLite 3.45.3 versus Django 2.2-dev `legacy_alter_table` root cause, and minimal repro are
in [swebench-verified-django-10097.md](swebench-verified-django-10097.md).
The other sampled gold-fail remains withheld pending `docs/DISCLOSURE.md`.

A clean C001 baseline is not a proof that a verifier is sound.
