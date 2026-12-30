# Audit SWE-style tasks

Import one SWE-bench-shaped instance, pull its image, and run C001. After the
clone, the download, and the image pull, the audit of `django__django-11099`
finished in under a minute on the machine recorded in [STATUS.md](../STATUS.md).
A full C001–C007 smoke audit of that same instance finished in about 35 seconds
there. Image pulls dominate the clock on a slow network.

Needs Python 3.11+, Docker, and a clone of this repository. Starting with `v0.4.0`, `pip install aethens` installs a release
that includes `aethens import`. Releases up to 0.3.0 do not include `aethens import`. Install from the clone.

Importers never run task code and never use the network. Downloading an export
and pulling an image do use the network. The audit itself does not: see
[faq-data-privacy.md](faq-data-privacy.md).

## Install

```sh
git clone https://github.com/beastrog/aethens.git
cd aethens
python -m pip install .
```

## SWE-bench Verified (`aethens import swebench`)

The `swebench` importer expects the SWE-bench org export, with `image`,
`eval_script`, and `log_parser`. `bench/real/fetch_real.py` downloads the pinned
Verified export into gitignored `bench/real/data/`. The dataset card states no
licence; do not commit instance files ([bench/LICENSES.md](../../bench/LICENSES.md)).

```sh
uv run --with pyarrow python bench/real/fetch_real.py swebench-verified
aethens import swebench bench/real/data/swebench-verified.jsonl /tmp/aethens-swe --only django__django-11099
```

`--only` takes upstream ids (`instance_id` for SWE-bench). The imported task id
is `swe-django__django-11099`. The image name is in that task's `task.yaml`.
`--pull never` is set on every audit run, so pull the image first:

```sh
docker pull swebench/sweb.eval.x86_64.django_1776_django-11099:latest
aethens audit /tmp/aethens-swe/swe-django__django-11099 --budget smoke --check C001 --format markdown
```

C001 runs the unsolved starter (must fail) and the gold patch (must pass). Exit
0 means those two runs agreed with that expectation at this seed. Read the
report with [reading-reports.md](reading-reports.md).

A full smoke audit of the same task:

```sh
aethens audit /tmp/aethens-swe/swe-django__django-11099 --budget smoke --format markdown
```

On this checkout that run exits 0 and reports three info findings: C004 found no
Python files in the gold overlay (`gold/solution.patch`), C005 checked nothing
because the verifier is `bash tests/swe_verify.sh`, and C006 found no rewrite
site. C007's `pytest-conftest` probe runs only when the verifier command itself
is pytest. Details of the SWE harness bridge: [importers.md](../importers.md).

To import every Verified instance, omit `--only`. Each instance names its own
image. Auditing hundreds of instances needs the matching images already pulled
and a large disk.

## Field names that differ (`aethens import swe-jsonl`)

`aethens import swe-jsonl SOURCE.jsonl OUT --map MAP.yaml` remaps a
SWE-bench-shaped export onto the same task layout. `--map` is required for
`swe-jsonl` and rejected for every other format. A missing `--map` exits 2 with
`FieldMapError: swe-jsonl requires --map MAP.yaml`.

The map schema is `aethens-swe-map/v1`. Required canonical fields:
`instance_id`, `image`, `repo`, `patch`, `test_patch`, `FAIL_TO_PASS`,
`PASS_TO_PASS`, `test_command`, `log_parser`. Nested paths such as
`install_config.test_cmd` are allowed. Example maps:

- `bench/real/maps/swebench-verified.yaml` (identity-style map of the Verified export)
- `bench/real/maps/swebench-live.yaml` (`docker_image`, `test_cmds`, `log_parser`)
- `bench/real/maps/swe-rebench.yaml` (`docker_image`, nested `install_config.test_cmd`)

Same Verified instance, through the map:

```sh
aethens import swe-jsonl bench/real/data/swebench-verified.jsonl /tmp/aethens-swe-map --map bench/real/maps/swebench-verified.yaml --only django__django-11099
docker pull swebench/sweb.eval.x86_64.django_1776_django-11099:latest
aethens audit /tmp/aethens-swe-map/swe-django__django-11099 --budget smoke --check C001 --format markdown
```

SWE-bench-Live Lite, import only:

```sh
uv run --with pyarrow python bench/real/fetch_real.py swebench-live-lite
aethens import swe-jsonl bench/real/data/swebench-live-lite.jsonl /tmp/aethens-swe-live --map bench/real/maps/swebench-live.yaml --only aws-cloudformation__cfn-lint-3798
```

A generated eval script around a mapped test command is a load path. It does
not claim to reproduce SWE-bench-Live or SWE-rebench evaluation. Those imported
tasks were not audited for this page.

A team's own export uses the same command with a map that names that export's
fields. Check the dataset licence and record it before downloading. Keep
instance files out of git.

## Harbor

This page has no Harbor quickstart. T5 shipped the opt-in runner profile
`aethens audit --profile harbor` (OD6, 2026-12-19). Use that profile only on
a disposable machine. Coverage and the convert-then-audit commands are in
[tb2-harbor-coverage.md](../tb2-harbor-coverage.md). Isolation for the profile
is in [SECURITY_MODEL.md](../SECURITY_MODEL.md).

Harbor static scan exists: `aethens.importers.harbor.scan_harbor_task` reads
`task.toml`, `tests/test.sh`, and `solution/solve.sh`. There is no
`aethens import harbor` command. On Terminal-Bench 2 @ 2fd12b88, 0 of 89 tasks
can run in the default sandbox ([importers.md](../importers.md)).
