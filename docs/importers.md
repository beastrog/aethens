# Importers: public benchmarks into aethens-task/v1

`aethens import FORMAT SOURCE.jsonl OUT_DIR [--only id,id] [--overwrite]` converts a benchmark
export into task directories that `aethens audit` can run. Importers never run task code and never
use the network. `bench/real/fetch_real.py` downloads the pinned exports (licences:
[bench/LICENSES.md](../bench/LICENSES.md)).

`aethens import swe-jsonl SOURCE.jsonl OUT_DIR --map MAP.yaml` reads a SWE-bench-shaped JSONL
export whose field names differ. The map (`schema: aethens-swe-map/v1`) names the source path of
each canonical field: `instance_id`, `image`, `repo`, `patch`, `test_patch`, `FAIL_TO_PASS`,
`PASS_TO_PASS`, `test_command`, `log_parser`. Nested paths such as `install_config.test_cmd` are
allowed. A missing or wrong field raises `FieldMapError` that names the field. Example maps:
`bench/real/maps/swebench-live.yaml`, `bench/real/maps/swe-rebench.yaml`,
`bench/real/maps/swebench-verified.yaml`. `--map` is required for `swe-jsonl` and rejected for
every other format.

| format | source | gold | verifier | image | status |
|---|---|---|---|---|---|
| `mbppplus` | evalplus/mbppplus | reference `code` | EvalPlus `test` code, verbatim, run in one namespace with the solution | `aethens-evalplus:py3.12` (build: `docker build -t aethens-evalplus:py3.12 bench/real/images/evalplus`) | audited, all 378 tasks |
| `humanevalplus` | evalplus/humanevalplus | prompt + canonical solution | EvalPlus `check(candidate)`, verbatim | same | audited, all 164 tasks |
| `bigcodebench` | bigcode/bigcodebench v0.1.4 | complete prompt + canonical solution | the `TestCases` unittest code, verbatim, in a `__test__` module as BigCodeBench's harness does | official evaluation image, pinned by digest | importer done; audit next |
| `swebench` | SWE-bench/SWE-bench_Verified (the export with `image`, `eval_script`, `log_parser`) | `solution.patch` = gold patch | the official eval script and swebench 5.0.2's own log parser and grading rules, inside the sandbox (see below) | the official per-instance image | importer done; T1 25-instance sample run recorded in [t1-swebench.md](t1-swebench.md) |
| `swe-jsonl` | any SWE-bench-shaped JSONL whose field names differ, plus `--map MAP.yaml` | `solution.patch` = mapped gold patch | mapped `eval_script`, or a generated script around the mapped test command, graded by the same SWE harness | mapped image field | loads SWE-bench-Live and SWE-rebench through map files; audit of those harnesses is not claimed |
| Harbor / Terminal-Bench 2 | task directories | - | - | - | `aethens audit` loads a Harbor directory and runs C008, a static scan of Python, Go, TypeScript, JavaScript and Rust verifier files. Live execution still uses `--profile harbor` after conversion or a baked image (below) |
| Prime Intellect `verifiers` environments | - | - | - | - | not built (below) |

## SWE-bench under the Aethens sandbox

The sandbox is read-only, non-root and offline, while the official harness runs as root in a
writable container. `aethens.sandbox.swe_harness` bridges that without loosening isolation:

1. it copies the image's `/testbed` (with `.git`) into the disposable work directory;
2. applies `tests/swe_test.patch` when that file is present and the eval script does not already
   contain the same patch (SWE-bench-Live keeps `test_patch` separate from `test_cmds`; official
   SWE-bench eval scripts already apply it), then commits that tree in the disposable copy so a
   later reset during solution-patch fallbacks cannot drop the test patch;
3. applies `solution.patch` with the official fallbacks (git apply, `--3way`, `--reject`,
   `patch --fuzz=5`); no patch (the starter) means the unsolved repository;
4. runs the official eval script with three mechanical changes, all printed in the log:
   `/testbed` -> the copy (heredoc bodies untouched), `pip install -e .` lines skipped (the copy
   and `copy/src` go first on `PYTHONPATH`, then paths mapped from the env's editable-install
   files), and the `locale-gen` line skipped (needs root; the images already contain en_US.UTF-8);
5. grades the log with swebench 5.0.2's parsers and rules (vendored verbatim): every
   FAIL_TO_PASS test passes (XFAIL counts), every PASS_TO_PASS test passes or is skipped, the test
   command's exit code must not contradict a clean log.

Limits: a gold patch that changes compiled extensions or packaging metadata would need the
skipped reinstall (none observed yet); per-run limits are Aethens' defaults (1 GiB, 1 CPU,
256 pids), stricter than SWE-bench's, so a memory-hungry suite can fail C001 for that reason and
every such finding is checked against the official harness before it is counted.

## Generic SWE-style field map (`swe-jsonl`)

A team's own SWE-style export can load without new code: write a map from the export's field
names to the canonical names above. When `test_command` is already a full eval script (it
contains the SWE-bench test-output markers, or starts with `#!`), it is kept verbatim. When it
is a command or a list of commands, the importer writes a short script that `cd`s to `/testbed`,
runs optional mapped `rebuild_cmds`, and wraps the commands in those markers. That generated
script is enough to load an aethens-task/v1 directory. It does not claim to reproduce
SWE-bench-Live or SWE-rebench evaluation (Live `rebuild_cmds` may install packages; rebench
images and parsers are their own). `log_parser_aliases` can rewrite a dataset name such as
`pytest` to `parse_log_pytest`. The importer still never runs code and never uses the network.

## Terminal-Bench 2 / Harbor

`aethens.importers.harbor.scan_harbor_task` reads `task.toml`, `tests/test.sh` and
`solution/solve.sh`. On terminal-bench-2 @ 2fd12b88: 89 tasks; 89 verifiers install their test
dependencies from the network at test time (82 use `uvx`, most `apt-get install curl` and the uv
installer); 34 reference solutions also need the network; all 89 read or write absolute paths
such as `/app`, `/tests`, `/logs/verifier`. None can run under `--network none`, non-root, with a
read-only root filesystem. The owner approved D-084 option (a) on 2026-12-19 (OD6):
`aethens audit --profile harbor` is opt-in, off by default, and cannot be selected by a task
file. It bakes dependencies at image build, uses a writable container layer, runs as root
inside the container, and still passes `--network none`. Use it only on a disposable machine.
Static coverage is in [tb2-harbor-coverage.md](tb2-harbor-coverage.md).

`aethens audit PATH` also accepts a Harbor task directory (`task.toml` and
`tests/test.sh`) or a directory of such tasks. The default check is C008: a static
read of `tests/test.sh`, language test files, and `tests/test.patch`. It does not
run task code.

- **Test files** (Python, Go, TypeScript, JavaScript, Rust) are read test by test,
  with comments and strings taken out first. A test is *vacuous* when nothing in it,
  and no helper it calls, can fail. C008 also names skipped tests and tests that only
  make always-true assertions. When a whole file checks nothing, that is an error;
  when some of its tests do, a warning. In `tests/test.patch` only tests that the patch
  adds or changes are judged. Files under `testdata/`, `fixtures/` and `__fixtures__/`
  are input for other tests, so they are not judged.
- **`tests/test.sh`** is followed statement by statement. It is an error when the
  reward is a success whatever the tests do: `pytest || true` before
  `echo 1 > reward.txt`, a pipeline without `pipefail`, a status that is never read.
  The same `|| true` in a clean-up line, or an `exit 0` after grading, is not a finding.
- What C008 cannot follow (`eval`, a script it was not given, a file that is not valid
  source or over the size limit) is an info finding, `unread-verifier-file`. It is never
  counted as clean.

Language detection uses `[metadata].language` when present, otherwise `test.sh` and
file names. Oversized or binary files are skipped and named in C008 coverage; they do
not fail the load. `--max-file-bytes` raises the per-file cap and is honoured by C008.

A directory with `task.yaml` is an aethens-task/v1 task even when Harbor files are
also present, and gets C001–C007 by default. C001–C007 refuse a Harbor-only
directory; C008 refuses a directory without Harbor files. Audit the two formats in
separate runs. An unknown `--only` id or an empty import export is exit 2 and
writes nothing.

## Prime Intellect `verifiers` environments

Environments are Python packages whose `load_environment()` builds a dataset (downloaded from
Hugging Face at load time) and a rubric of reward functions. The code environments read so far
(`mbpp`, `humaneval` in prime-environments) score a completion by `exec`-ing it with the dataset's
asserts in the reward process itself and return a pass fraction. A generic importer would have to
run the environment's own Python (and its dependencies) inside the sandbox; that is feasible per
environment but not built yet. Their tests are the original MBPP and HumanEval asserts, which the
MBPP+ and HumanEval audits already cover as data.
