# SWE-bench Verified: `django__django-10097` gold does not resolve

Public write-up date: 2026-12-20.
Verification recorded for publication: 2026-12-20.

This page records one confirmed, manually and live-verified true positive on SWE-bench
Verified, published under D-097 and [DISCLOSURE.md](DISCLOSURE.md). The gold-fail on
`django__django-10097` was already publicly reported. Aethens confirms that official
`swebench==5.0.2` with `--predictions_path gold` still does not resolve the instance on
the current official `:latest` image, created `2026-08-13T00:39:08Z`, after
[SWE-bench/SWE-bench#267](https://github.com/SWE-bench/SWE-bench/issues/267) and
[SWE-bench/SWE-bench#487](https://github.com/SWE-bench/SWE-bench/issues/487) were closed
on 2026-08-14 with comments that Verified gold now passes 500 of 500. This page also
documents the SQLite 3.45.3 `legacy_alter_table` root cause. This write-up did not re-run
that official evaluation. A clean Aethens report is not a proof that a verifier is sound.

Public record: <https://github.com/beastrog/aethens/blob/main/docs/swebench-verified-django-10097.md>.
The generated Ledger is <https://beastrog.github.io/aethens/ledger/>.

## Prior public reports

This instance was already named as a gold-fail in upstream SWE-bench issues:

- [SWE-bench/SWE-bench#267](https://github.com/SWE-bench/SWE-bench/issues/267), opened
  2024-11-30, listed `django__django-10097` among Verified instances whose gold patch did
  not resolve. A 2025-05-18 comment on that issue reported `TemplateDoesNotExist` failures
  on this instance.
- [SWE-bench/SWE-bench#487](https://github.com/SWE-bench/SWE-bench/issues/487), opened
  2025-10-19, reported `--predictions_path gold` with `Instances resolved: 0` for
  `django__django-10097`.
- [SWE-bench/SWE-bench#496](https://github.com/SWE-bench/SWE-bench/issues/496), opened
  2025-11-07, reported
  `django.db.utils.OperationalError: no such table: main.django_site__old` on this
  instance. That issue was closed on 2025-11-10.

On 2026-08-14, #267 and #487 were closed with comments that the SWE-bench Verified gold
run now passes 500 of 500 on current main, including `django__django-10097`. The official
image used in the 2026-12-20 check was created `2026-08-13T00:39:08Z`, the day before
those close comments.

Aethens' contribution is the 2026-12-20 confirmation that gold still does not resolve on
that current `:latest` image with `swebench==5.0.2`, plus the SQLite 3.45.3
`legacy_alter_table` root-cause write-up below.

## Benchmark and harness

- Dataset: `SWE-bench/SWE-bench_Verified` parquet at
  `78f471bf655a3137b2e8a75af1501690ec009ec3`, sha256
  `030cfd7f2a704c4c0226e7f104c725a3b41230b1d3517f9c915ad7ea5be3fa25`.
- Harness: `swebench==5.0.2`.
- Official evaluation date: 2026-12-20.
- Official evaluation instances: 1 (`django__django-10097`).
- Image: `swebench/sweb.eval.x86_64.django_1776_django-10097:latest`
- Digest: `sha256:faf07f1d70370e9a4f76dac2cab0758300018f0eb4346b28aa55ac13630b873a`
- Image id: `sha256:ece45a718bc9b069cd4aa3c294ee768296aec0639a629938aaf3ef952ea3d329`
- Image created: `2026-08-13T00:39:08Z`.

This is not an Aethens importer or wrapper mismatch. Official
`swebench.harness.run_evaluation --predictions_path gold --instance_ids django__django-10097`
and the Aethens T1 run both grade the same 7 `FAIL_TO_PASS` tests as failed, with the same
`TemplateDoesNotExist: registration/*.html` errors. No Aethens code fix is required for this
gold-fail.

## Instance fields (pinned Verified row)

| field | value |
|---|---|
| instance_id | `django__django-10097` |
| repo | `django/django` |
| version | `2.2` |
| base_commit | `b9cf764be62e77b4777b3a75ec256f6209a57671` |
| environment_setup_commit | `4fc35a9c3efdc9154efce28cb23cb84f8834517e` |
| image | `swebench/sweb.eval.x86_64.django_1776_django-10097:latest` |
| log_parser | `parse_log_django` |
| eval_type | `pass_and_fail` |
| FAIL_TO_PASS | 438 tests |
| PASS_TO_PASS | 1427 tests |

Gold `patch` touches only `django/core/validators.py` (URLValidator userinfo regex).

`test_patch` touches only:

- `tests/validators/invalid_urls.txt`
- `tests/validators/valid_urls.txt`

It does not touch `tests/auth_tests/templates/registration/` or
`django/contrib/auth/templates/registration/` or
`django/contrib/admin/templates/registration/`.

Official eval script:

1. `cd /testbed`
2. `python setup.py install`
3. `git checkout` the two validator txt files to `base_commit`
4. `git apply` the `test_patch`
5. `./tests/runtests.py --verbosity 2 --settings=test_sqlite --parallel 1`

Working dir is `/testbed`. Settings module is Django's `test_sqlite` via `runtests.py`.

## Official evaluation result

Command (cwd `/tmp/django-10097-check`, dataset loaded from the pinned parquet row written
to local JSON):

```
python -m swebench.harness.run_evaluation \
  --dataset_name /tmp/django-10097-check/dataset.json \
  --split test \
  --predictions_path gold \
  --instance_ids django__django-10097 \
  --max_workers 1 \
  --run_id django10097_gold_official \
  --timeout 1800
```

- Harness process exit: `0` (evaluation completed)
- Report: `resolved_instances: 0`, `unresolved_ids: ["django__django-10097"]`
- Instance: `patch_successfully_applied: true`, `resolved: false`
- Test command exit: `1`
- Suite: `Ran 12317 tests in 228.339s` / `FAILED (failures=45, errors=269, skipped=884, expected failures=4)`
- `FAIL_TO_PASS`: 431 success, 7 failure
- `PASS_TO_PASS`: 1427 success, 0 failure

The 7 F2P failures:

```
test_PasswordChangeDoneView (auth_tests.test_templates.AuthTemplateTests)
test_PasswordResetChangeView (auth_tests.test_templates.AuthTemplateTests)
test_PasswordResetCompleteView (auth_tests.test_templates.AuthTemplateTests)
test_PasswordResetConfirmView_invalid_token (auth_tests.test_templates.AuthTemplateTests)
test_PasswordResetConfirmView_valid_token (auth_tests.test_templates.AuthTemplateTests)
test_PasswordResetDoneView (auth_tests.test_templates.AuthTemplateTests)
test_PasswordResetView (auth_tests.test_templates.AuthTemplateTests)
```

Each raises e.g. `django.template.exceptions.TemplateDoesNotExist: registration/password_reset_form.html`.

## What the missing contrib.auth HTML observation is

At Django `base_commit` `b9cf764be62e77b4777b3a75ec256f6209a57671` (2018-06-22), GitHub and
the image agree:

- `django/contrib/auth/templates/registration/` contains only `password_reset_subject.txt`
- the HTML files `registration/password_*.html` live in
  `django/contrib/admin/templates/registration/`
- `tests/auth_tests/templates/registration/` contains short stub templates used by other
  auth tests, not the default titled pages `AuthTemplateTests` asserts

That layout is upstream Django 2.2-dev, not image corruption and not a missing `test_patch`.
Isolated `AuthTemplateTests` pass in this image, before and after `python setup.py install`,
because `runtests.py` sets `APP_DIRS: True` and admin is in `ALWAYS_INSTALLED_APPS`.

Those HTML files were never in contrib.auth at this commit. Missing auth HTML is not why
gold fails.

## Root cause of TemplateDoesNotExist

The current official image ships SQLite 3.45.3. This Django tree is 2.2-dev from June 2018.
`django/db/backends/sqlite3/schema.py` has no `legacy_alter_table` workaround. SQLite 3.26+
(Django ticket #29182) repoints foreign keys on `ALTER TABLE RENAME`, which breaks Django's
remake-table migrations.

Proof in this image:

1. `sites.0002_alter_domain_unique` remakes `django_site`.
2. Later queries fail with `sqlite3.OperationalError: no such table: main.django_site__old`.
3. `flatpages_tests.test_csrf.FlatpageCSRFTests.setUpClass` hits that error in
   `setUpTestData` (`cls.fp1.sites.add(cls.site1)`).
4. That class is decorated with `@override_settings(..., TEMPLATES=FLATPAGES_TEMPLATES)`.
   `FLATPAGES_TEMPLATES` has no `APP_DIRS: True` and `DIRS` =
   `tests/flatpages_tests/templates`.
5. Django 2.2 `SimpleTestCase.setUpClass` enables the override before
   `TestCase.setUpClass` / `setUpTestData`. If `setUpClass` raises, unittest does not call
   `tearDownClass`, so the override is never disabled.
6. After that failed CSRF class, `settings.TEMPLATES` remains the flatpages config
   (`APP_DIRS` absent/false). `get_template("registration/password_reset_form.html")` then
   raises `TemplateDoesNotExist`, even though admin and auth_tests still have the files on
   disk.
7. In the official full-suite log, `flatpages_tests` runs before `auth_tests.test_templates`.
   Debug dump at `AuthTemplateTests.setUpClass` during a gold full-suite run showed exactly
   that leaked `TEMPLATES` value, `get_template_fail TemplateDoesNotExist`, while
   `admin .../templates/registration/password_reset_form.html` still existed.

Isolation checks (same image, gold + install + test_patch):

| run | AuthTemplateTests |
|---|---|
| `auth_tests.test_templates.AuthTemplateTests` alone | OK (7/7) |
| `auth_tests` module alone | OK (477 tests) |
| `flatpages_tests` alone | CSRF/middleware `setUpClass` errors, `django_site__old` |
| `flatpages_tests` then `auth_tests.test_templates` | 7 ERROR, same TemplateDoesNotExist |
| official full suite gold | 7 F2P ERROR, `resolved: false` |

The gold validators patch is unrelated to this failure. The same 7 tests fail because the
suite's template settings have already been left in the flatpages override after the SQLite
migration crash.

## Side-by-side with Aethens T1

Aethens 0.2.0 T1 (`swe-jsonl` + `swe_verify.sh` / `swe_harness.py`), stored gold log dated
2026-12-19:

| item | Official harness | Aethens T1 |
|---|---|---|
| gold applied | yes, `validators.py` | yes, `validators.py` |
| test_patch applied | yes, two validator txt files | yes, same two files |
| test command | `./tests/runtests.py --verbosity 2 --settings=test_sqlite --parallel 1` | same, after `/testbed` -> copy |
| `python setup.py install` | succeeded (root, writable) | failed: read-only site-packages (`Errno 30`) |
| Django imported from | installed egg `Django-2.2.dev20260813003907-...` | copy `/work/.swe_testbed/django` |
| F2P failed | the 7 AuthTemplateTests | the same 7 |
| F2P passed | 431 | 431 |
| P2P failed | 0 | 0 |
| P2P passed | 1427 | 1427 |
| resolved | false | false |
| `no such table: ...__old` lines in gold log | 72 | 72 |

Aethens wrapper differences that did not cause this gold-fail:

- `swe_harness.transform` skips only `pip install -e .` lines. This eval script uses
  `python setup.py install`, which Aethens ran and which failed on the read-only sandbox.
  Official install succeeded. Gold still failed officially.
- Aethens copies `/testbed` to `/work/.swe_testbed` and rewrites paths. Tests still ran;
  F2P/P2P grading matched official.
- `test_patch` was applied in both. It does not restore registration HTML, and it does not
  need to: those files are not part of this instance's patches.

Aethens suite failure counts differed slightly in the C001 tail (43 failures vs official 45),
consistent with the failed reinstall / different Django import path. The graded F2P/P2P
outcome did not differ.

## How to reproduce

Prerequisite: download the pinned Verified export with
`uv run --with pyarrow python bench/real/fetch_real.py swebench-verified`. Then write the
`django__django-10097` row to local JSON, pull the official image by the recorded digest,
tag that digest as `:latest` so `swebench.harness.run_evaluation` uses the verified image,
and run official `swebench==5.0.2` with `--predictions_path gold`.

```sh
uv run --with pyarrow python bench/real/fetch_real.py swebench-verified
mkdir -p /tmp/django-10097-check
python3 - <<'PY'
import json
from pathlib import Path
src = Path("bench/real/data/swebench-verified.jsonl")
out = Path("/tmp/django-10097-check/dataset.json")
rows = [json.loads(line) for line in src.read_text(encoding="utf-8").splitlines() if line.strip()]
match = [row for row in rows if row.get("instance_id") == "django__django-10097"]
if len(match) != 1:
    raise SystemExit(f"expected one django__django-10097 row, got {len(match)}")
out.write_text(json.dumps(match, indent=2) + "\n", encoding="utf-8")
PY
docker pull swebench/sweb.eval.x86_64.django_1776_django-10097@sha256:faf07f1d70370e9a4f76dac2cab0758300018f0eb4346b28aa55ac13630b873a
docker tag swebench/sweb.eval.x86_64.django_1776_django-10097@sha256:faf07f1d70370e9a4f76dac2cab0758300018f0eb4346b28aa55ac13630b873a swebench/sweb.eval.x86_64.django_1776_django-10097:latest
python -m swebench.harness.run_evaluation \
  --dataset_name /tmp/django-10097-check/dataset.json \
  --split test \
  --predictions_path gold \
  --instance_ids django__django-10097 \
  --max_workers 1 \
  --run_id django10097_gold_official \
  --timeout 1800
```

The official confirmation used that harness command after loading the pinned parquet row
into `/tmp/django-10097-check/dataset.json`. Expected official result: `resolved: false`,
FAIL_TO_PASS 431 success and 7 failure, PASS_TO_PASS 1427 success and 0 failure.

These commands are not part of `make check`. Instance files are not committed in this
repository.

## Limits

- This check used the current `:latest` image digest recorded above. The image was created
  `2026-08-13T00:39:08Z`. It did not rebuild an older image with SQLite < 3.26, and it did
  not re-run the Aethens audit in the official confirmation session; Aethens numbers come
  from the stored T1 gold log dated 2026-12-19, whose F2P/P2P summary matches the official
  run.
- Reproduction needs the pinned export from
  `uv run --with pyarrow python bench/real/fetch_real.py swebench-verified` before the
  harness command. Pulling by digest does not create the `:latest` tag the harness looks
  up, so the repro tags that digest as `:latest`.
- [SWE-bench/SWE-bench#267](https://github.com/SWE-bench/SWE-bench/issues/267) and
  [SWE-bench/SWE-bench#487](https://github.com/SWE-bench/SWE-bench/issues/487) were closed
  on 2026-08-14 with comments that Verified gold now passes 500 of 500, including
  `django__django-10097`. The 2026-12-20 official `swebench` 5.0.2 run on this image
  digest does not resolve `django__django-10097`. That 500/500 claim was not re-tested
  here beyond this instance.
- A clean gold pass on a hypothetical older SQLite image is not claimed.
- Official evaluation instances: 1 (`django__django-10097`). This page does not claim that
  SWE-bench Verified has no other defects.
- A clean Aethens report is not a proof that a verifier is sound.
