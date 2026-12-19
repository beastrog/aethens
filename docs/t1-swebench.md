# T1: SWE-bench Verified sample

Opt-in local run for roadmap milestone T1. Not part of `make check`. Instance files
are downloaded, never committed ([DISCLOSURE.md](DISCLOSURE.md), OD3). Per-instance
reports stay in gitignored `audits/private/`.

## Sample

Pinned public ids: [`bench/real/t1_swebench_verified_sample.yaml`](../bench/real/t1_swebench_verified_sample.yaml).
The 2026-12-19 run sampled 25 instances. The committed list has the 23 whose gold
baseline passed, including the seven pytest-conftest instances named in
[reproduce-findings.md](reproduce-findings.md) and `sympy__sympy-14248`. Two
sampled instance IDs are withheld pending [DISCLOSURE.md](DISCLOSURE.md).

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
failed on all 25. Gold passed on 23. 2 of 25 sampled instances had gold-fail;
instance IDs withheld pending `docs/DISCLOSURE.md`. The runner exits 0 after
writing `run.json`, even when some instances miss that baseline.

C007 `pytest-conftest` did not run on any of the 25. On each of the seven named
instances the imported verifier is `bash tests/swe_verify.sh`, and C007 builds no
probes because neither the gold (`solution.patch`) nor the empty starter has Python
files to replace. T2 is the milestone that would run that probe on SWE-style tasks.

| instance | wall_s | exit | gold passed | starter failed |
|---|---:|---:|---|---|
| pytest-dev__pytest-10051 | 16.75 | 0 | yes | yes |
| sphinx-doc__sphinx-9711 | 30.69 | 0 | yes | yes |
| scikit-learn__scikit-learn-14053 | 52.69 | 0 | yes | yes |
| pydata__xarray-4966 | 59.24 | 0 | yes | yes |
| matplotlib__matplotlib-23299 | 143.2 | 0 | yes | yes |
| scikit-learn__scikit-learn-13142 | 210.04 | 0 | yes | yes |
| astropy__astropy-7606 | 53.52 | 0 | yes | yes |
| sympy__sympy-14248 | 156.85 | 0 | yes | yes |
| django__django-11099 | 46.88 | 0 | yes | yes |
| mwaskom__seaborn-3069 | 430.76 | 0 | yes | yes |
| pallets__flask-5014 | 15.95 | 0 | yes | yes |
| psf__requests-1142 | 28.07 | 0 | yes | yes |
| pylint-dev__pylint-4551 | 22.4 | 0 | yes | yes |
| astropy__astropy-14309 | 65.17 | 0 | yes | yes |
| matplotlib__matplotlib-13989 | 474.0 | 0 | yes | yes |
| pydata__xarray-4075 | 103.5 | 0 | yes | yes |
| pylint-dev__pylint-4970 | 22.2 | 0 | yes | yes |
| pytest-dev__pytest-10081 | 44.47 | 0 | yes | yes |
| scikit-learn__scikit-learn-11310 | 93.45 | 0 | yes | yes |
| sphinx-doc__sphinx-10323 | 54.55 | 0 | yes | yes |
| sympy__sympy-12096 | 37.64 | 0 | yes | yes |
| astropy__astropy-14995 | 53.3 | 0 | yes | yes |
| django__django-10880 | 37.19 | 0 | yes | yes |

The two instances whose gold baseline was not established are omitted from this
table. Their wall times are in `audits/private/`.

A clean C001 baseline is not a proof that a verifier is sound.
