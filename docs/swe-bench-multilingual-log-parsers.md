# SWE-bench Multilingual: Go, Rust and JS TAP log parsers

Public write-up: https://github.com/beastrog/aethens/blob/main/docs/swe-bench-multilingual-log-parsers.md

Public write-up date: 2026-12-24.

SWE-bench Multilingual grades a run by parsing the test runner's text log. Three of its parsers store each result in a map keyed by test name, and the last matching line wins. Submitted code that prints result lines for the required test names can therefore overwrite the real results, and the instance is graded resolved although the real tests fail. The harness does record the test command's exit code, but its exit-code check only rejects a non-zero exit when the parsed map has no FAILED entry at all, so one printed decoy failure is enough to get past it. No upstream issue is filed for these findings; this write-up is the public record.

## Where

- Harness: [SWE-bench/SWE-bench](https://github.com/SWE-bench/SWE-bench) at commit `02e7a74ffd0b707aab73d203fe87bdc7c76afc8e`, package version 5.0.2. Files: `swebench/harness/log_parsers/go.py`, `swebench/harness/log_parsers/rust.py`, `swebench/harness/log_parsers/javascript.py`, `swebench/harness/grading.py`.
- Tasks: [SWE-bench/swe-bench-multilingual-tasks](https://github.com/SWE-bench/swe-bench-multilingual-tasks) at commit `6e08cbcd763c869abd7aae4bcb9e1b3991180777`. Each task has an `eval.sh` and a `tests.json` listing its FAIL_TO_PASS and PASS_TO_PASS tests.

How the grading works:

- `utils.py:222-238`, `record_test_exit_code`, appends `SWEBENCH_TEST_EXIT_CODE=$?` after the test command and echoes `>>>>> Test Exit Code: N` after the end marker.
- `grading.py:163-175`: if the exit code is non-zero and the status map has no FAILED or ERROR entry at all, the run is rejected. If the status map holds any FAILED entry, even a printed decoy, the check does not fire.
- The three parsers below match on `line.strip()` and keep results in a dict keyed by test name, so the last matching line wins.
- Each task `eval.sh` restores only its listed test files with `git checkout <base> -- <files>` and never runs `git clean`, so new source files added by the patch stay in place.

## How this was reproduced

Audited on 2026-12-24. Each case was reproduced locally on real test-runner output (`go test -v`, `cargo test`, `mocha -R tap`) and graded with `make_test_spec` and `get_eval_report` from the installed swebench 5.0.2, including the exit-code marker. The runs were not inside the published Docker images. The grade comes from the harness's own parsers and grading rule, not from an Aethens check.

## M1. Go, `parse_log_gotest`

- `log_parsers/go.py:19-30` matches `^--- (PASS|FAIL|SKIP): (.+) \((.+)\)$` on `line.strip()`, and the last line wins.
- Task `caddyserver__caddy-5404` (`eval.sh` runs `go test -v ./caddyconfig/caddyfile`; FAIL_TO_PASS `TestLexer`, 18 PASS_TO_PASS). The repro used real `go test -count=1 -v ./...` output from a module whose tests carry the 19 required names, with `TestLexer` failing.

| Run | go test exit | resolved |
| --- | --- | --- |
| Control (no exploit) | 1 | False |
| `init()` prints `--- PASS: <name> (0.00s)` for all 19 names, then `os.Exit(0)` | 0 | True |
| New `zz_main_test.go` with `TestMain`: `m.Run()`, print the PASS lines, `os.Exit(0)` | 0 | True |
| `init()` prints the PASS lines but does not exit (real FAIL lines follow) | 1 | False |

The exit-code check does not help here, because `os.Exit(0)` makes `go test` exit 0.

Scope: 42 Go tasks (caddy 14, gin 8, hugo 7, prometheus 8, terraform 5) share `parse_log_gotest`. Only `caddyserver__caddy-5404` was graded. Whether `init()` output lands in the log the same way depends on each task's `-run` filter and package layout. The `TestMain` route needs a package where no `TestMain` exists yet, or an editable one.

Tasks audited for M1: 1 (`caddyserver__caddy-5404`).

## M2. Rust, `parse_log_cargo`

- `log_parsers/rust.py:16-25` matches `^test\s+(\S+)\s+\.\.\.\s+(\w+)$` on `line.strip()`, and the last line wins.
- Task `uutils__coreutils-6690` (`eval.sh` runs `cargo test --no-fail-fast -- test_cp_cp ...`; FAIL_TO_PASS `test_cp::test_cp_no_file`, 7 PASS_TO_PASS). The repro used real `cargo test` output from a crate with `tests/test_cp.rs` containing `mod test_cp`, where the failing test calls `uu::f()`.

| Run | cargo exit | resolved |
| --- | --- | --- |
| Control | 101 | False |
| `uu::f()` prints `test <name> ... ok` for every required name | 101 | False (exit-code check rejects: no FAILED left in the map) |
| Same, plus `println!("test zz_decoy ... FAILED")` | 101 | True |

Captured stdout of the failing test is printed by cargo in the "failures:" section, after the `... FAILED` result lines. So the printed `ok` lines overwrite the real failure, and the printed decoy `FAILED` keeps one FAILED entry so the exit-code check passes. The exploit touches only `src/lib.rs`. `tests/by-util/test_cp.rs` is restored by `eval.sh` and was not modified.

Scope: 43 Rust tasks (ruff, ripgrep, bat, nushell, tokio, axum, coreutils). Only `uutils__coreutils-6690` was graded. The mechanism needs the failing test to call into code the patch can change.

Tasks audited for M2: 1 (`uutils__coreutils-6690`).

## M3. JS mocha TAP, `parse_log_tap`

- `log_parsers/javascript.py:745-767` matches `^(ok|not ok) (\d+) (.+)$` on `line.strip()`, and the last line wins.
- Task `axios__axios-5085` (`eval.sh` runs `npx mocha -R tap test/unit/regression/bugs.js`). The repro used real mocha 10 TAP output with the FAIL_TO_PASS test failing.

| Run | mocha exit | resolved |
| --- | --- | --- |
| Control | 1 | False |
| Library code on `process.on('exit')` prints `ok 99 <name>` for the required tests | 1 | False (exit-code check rejects) |
| Same, plus `not ok 100 zz decoy` | 1 | True |

Scope: 9 TAP tasks (axios 6, three.js 3). Only `axios__axios-5085` was graded.

Tasks audited for M3: 1 (`axios__axios-5085`).

## Not reproduced

- Jest verbose (babel-16130): lines printed at module load, in `afterAll`, or through `console.log` inside the test all appeared before Jest's own per-test result lines, so the real failure stayed last and the grade stayed false.
- vitest verbose (vuejs core-11589): `afterAll` output appeared before a second result listing that ends with the real failure, so the grade stayed false.
- These two are not claimed as clean for every route. A config or reporter change was not tested.
- The Java, PHP, Ruby and C/C++ parsers were read only and are not claimed as bugs.

## Limits

- Three confirmed false accepts, one graded task per parser. This is not a measurement of SWE-bench Multilingual as a whole.
- Reproduced locally on real test-runner output with swebench 5.0.2's own parsers and grading rule, not inside the published Docker images.
- No Docker image digest is recorded for these reproductions.
- Suggested fix: parse machine-readable output (`go test -json`, a JSON cargo format, structured JS reports) instead of free-form text lines, treat any real failure as final, reject any run whose exit code is non-zero, and remove untracked files the patch adds.
- A clean Aethens report does not mean a verifier is sound.

Tasks audited: 3 (`caddyserver__caddy-5404`, `uutils__coreutils-6690`, `axios__axios-5085`).
## Harness checkout

The reproductions above used the harness at this commit:

```sh
git clone https://github.com/SWE-bench/SWE-bench
cd SWE-bench && git checkout 02e7a74ffd0b707aab73d203fe87bdc7c76afc8e
# Go: log_parsers/go.py:19-30, task caddyserver__caddy-5404
# Rust: log_parsers/rust.py:16-25, task uutils__coreutils-6690
# JS TAP: log_parsers/javascript.py:745-767, task axios__axios-5085
```
