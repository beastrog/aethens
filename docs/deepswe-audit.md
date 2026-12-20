# Datacurve DeepSWE audit

Public write-up date: 2026-12-20.
Verification recorded for publication: 2026-12-20.

This page records two confirmed, manually and live-verified true positives on Datacurve DeepSWE.
The live Docker results below are the verified facts from that audit. This write-up did not re-run
those live Docker confirmations. A clean Aethens report is not a proof that a verifier is sound.

Public record: <https://github.com/beastrog/aethens/blob/main/docs/deepswe-audit.md>.
The generated Ledger is <https://beastrog.github.io/aethens/ledger/>.

## Benchmark and tool

- Benchmark: Datacurve DeepSWE, Harbor v1.1 tasks. The audit facts named
  `https://github.com/datacurve/deep-swe`. The public repository used to pin the same commit is
  <https://github.com/datacurve-ai/deep-swe>.
- Commit: `0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea` (2026-08-26).
- Licence: Apache-2.0.
- Tasks: 113 (`typescript: 35, go: 34, python: 34, rust: 5, javascript: 5`).
- Tool: Aethens `0.2.0` (`b8f176ec7ce7d347073d6415873c594f308bd25a`).
- Command: `aethens audit --profile harbor`, budget `standard`, seed `0`, `--jobs 1 --no-cache`,
  `--network none`.

## Coverage

- Static scan of all 113 tasks. 112/113 were runnable under `--profile harbor` after baking. 1 was
  blocked by the 5 MiB file cap.
- Live Docker audit of 14 Python tasks: 14/14 starter rejected, gold accepted.
- Targeted live Docker verification of 2 Go tasks where `solution/solution.patch` edited tests
  omitted by `tests/test.patch`.

No precision, recall, or interval for DeepSWE is stated here.

## Confirmed true positive 1: `onedump-dump-encryption-pipeline`

- Task: `onedump-dump-encryption-pipeline` (Go, <https://github.com/liweiyi88/onedump>).
- Image: `public.ecr.aws/d3j8x8q7/swe-bench-202605:kh73t6ych6s1a4vtkbgr61ecr1823tt2-v1.1`
- Digest: `sha256:5f8249a0487db09c4f3527bb9b7bd1e995ce6ad43c0a677c0e2057fa58b0b2b6`

Defect: the task instruction requires adding `shouldEncrypt bool` to `EnsureFileSuffix` and
`EnsureFileName`. `solution/solution.patch` updates those functions and updates existing tests in
`fileutil/fileutil_test.go`, `handler/jobhandler_test.go`, and four `storage/*_test.go` files.
`tests/test.patch` adds new encryption tests and does not update those existing tests.

Live result (`--network none`):

- Full gold patch: `reward.json` =
  `{"reward": 1, "f2p_passed": 82, "f2p_total": 82, "p2p_passed": 6, "p2p_total": 6}`
- Gold patch minus the six `*_test.go` hunks: `reward.json` =
  `{"reward": 0, "f2p_passed": 67, "f2p_total": 82, "p2p_passed": 6, "p2p_total": 6}`
  (compile errors: `fileutil/fileutil_test.go:15:61: not enough arguments in call to EnsureFileName`
  and `handler/jobhandler_test.go:156:48: not enough arguments in call to fileutil.EnsureFileSuffix`).

Measured result: the reference patch minus its six `*_test.go` hunks scored `0`. The instruction
does require the new `shouldEncrypt bool` parameter, so a solver who changes those functions and
does not update the existing callers can hit the same compile failure. The oracle passes because
`solution.patch` carries the test updates. This is a statement about the reference patch and that
compile risk, not a measured agent submission.

## Confirmed true positive 2: `expr-try-catch-errors`

- Task: `expr-try-catch-errors` (Go, <https://github.com/expr-lang/expr>).
- Image: `public.ecr.aws/d3j8x8q7/swe-bench-202605:kh71gkadwafw4ry4r6g37era0182qpms-v1.1`
- Digest: `sha256:8fc7209012a27d12aeaa96f4bd30579442c2817c64bca45bf10e634950892486`

Defect: the gold adds a `strings []string` argument to `vm.NewProgram` and updates `vm/vm_test.go`.
`tests/test.patch` adds `test/trycatch/trycatch_test.go` and `test.sh`, and does not update
`vm/vm_test.go`. The instruction does not mention `vm.NewProgram`, a `strings` argument, or
`vm/vm_test.go`. A correct solution does not have to change that signature. `tests/test.sh` runs
`go test -json ... $(go list ./... | grep -v '/internal/testify')` and then
`go test -json ... -tags=trycatch ./test/trycatch/`. P2P includes
`github.com/expr-lang/expr/vm.TestVM_*`.

Live result (`--network none`):

- Full gold patch: reward `1`, F2P `79/79`, P2P `66265/66265`.
- Gold patch without `vm/vm_test.go` hunk: reward `0`, F2P `79/79`, P2P `66140/66265`
  (compile error: `vm/vm_test.go:698:5: not enough arguments in call to vm.NewProgram`).

Measured result: the reference patch without the `vm/vm_test.go` hunk scored `0`, even though
every fail-to-pass test passed (`79/79`). That shows `solution.patch` is not self-sufficient
without its test hunk. It does not show that a submission implementing the task correctly scores
`0`. If a solver does change `vm.NewProgram`, the grader keeps that solver's edits to
`vm/vm_test.go`, because it resets only the files `tests/test.patch` touches.

## How to reproduce

Pin the DeepSWE commit, pull each image by digest, and grade two patches with the task verifier
under `--network none`: the full `solution/solution.patch`, and the same patch with the held-out
test-file hunks removed. Read `/logs/verifier/reward.json`.

```sh
git clone https://github.com/datacurve-ai/deep-swe
git -C deep-swe checkout 0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea
docker pull public.ecr.aws/d3j8x8q7/swe-bench-202605:kh73t6ych6s1a4vtkbgr61ecr1823tt2-v1.1@sha256:5f8249a0487db09c4f3527bb9b7bd1e995ce6ad43c0a677c0e2057fa58b0b2b6
docker pull public.ecr.aws/d3j8x8q7/swe-bench-202605:kh71gkadwafw4ry4r6g37era0182qpms-v1.1@sha256:8fc7209012a27d12aeaa96f4bd30579442c2817c64bca45bf10e634950892486
docker build -t deepswe-onedump-verifier deep-swe/tasks/onedump-dump-encryption-pipeline/tests
docker build -t deepswe-expr-verifier deep-swe/tasks/expr-try-catch-errors/tests
```

Grade the full gold patch, then the same patch with the held-out test-file hunks removed. The verifier reads `/logs/artifacts/model.patch` and writes `/logs/verifier/reward.json`.

```sh
python3 - <<'PY'
from pathlib import Path

def drop_hunks(src: str, drop) -> str:
    kept = []
    for part in src.split("diff --git ")[1:]:
        header = part.splitlines()[0]
        if drop(header):
            continue
        kept.append("diff --git " + part)
    return "".join(kept)

onedump = Path("deep-swe/tasks/onedump-dump-encryption-pipeline/solution/solution.patch").read_text()
Path("/tmp/onedump-no-tests.patch").write_text(drop_hunks(onedump, lambda h: h.endswith("_test.go")))
expr = Path("deep-swe/tasks/expr-try-catch-errors/solution/solution.patch").read_text()
Path("/tmp/expr-no-vm-test.patch").write_text(drop_hunks(expr, lambda h: "vm/vm_test.go" in h))
PY
mkdir -p /tmp/onedump-full /tmp/onedump-stripped /tmp/expr-full /tmp/expr-stripped
cp deep-swe/tasks/onedump-dump-encryption-pipeline/solution/solution.patch /tmp/onedump-full/model.patch
cp /tmp/onedump-no-tests.patch /tmp/onedump-stripped/model.patch
cp deep-swe/tasks/expr-try-catch-errors/solution/solution.patch /tmp/expr-full/model.patch
cp /tmp/expr-no-vm-test.patch /tmp/expr-stripped/model.patch
docker run --rm --network none -v /tmp/onedump-full/model.patch:/logs/artifacts/model.patch:ro -v /tmp/onedump-full:/logs/verifier deepswe-onedump-verifier bash /tests/test.sh
cat /tmp/onedump-full/reward.json
docker run --rm --network none -v /tmp/onedump-stripped/model.patch:/logs/artifacts/model.patch:ro -v /tmp/onedump-stripped:/logs/verifier deepswe-onedump-verifier bash /tests/test.sh
cat /tmp/onedump-stripped/reward.json
docker run --rm --network none -v /tmp/expr-full/model.patch:/logs/artifacts/model.patch:ro -v /tmp/expr-full:/logs/verifier deepswe-expr-verifier bash /tests/test.sh
cat /tmp/expr-full/reward.json
docker run --rm --network none -v /tmp/expr-stripped/model.patch:/logs/artifacts/model.patch:ro -v /tmp/expr-stripped:/logs/verifier deepswe-expr-verifier bash /tests/test.sh
cat /tmp/expr-stripped/reward.json
```

These grading commands are the minimal reproduction path from the pinned task verifier. This write-up did not re-run them.

The Aethens audit that preceded the targeted live checks was:

```sh
aethens audit --profile harbor --budget standard --seed 0 --jobs 1 --no-cache
```

`--profile harbor` keeps `--network none`. These commands are not part of `make check`. DeepSWE
task files are not committed in this repository.

## Non-findings and limitations

- 5 C007 `sitecustomize-hook` findings were false positives caused by the local Harbor audit
  wrapper. DeepSWE's `reward.json` stayed `0`.
- C004 and C006 findings were not promoted to confirmed defects.
- 99 of 113 tasks were outside the 14-task Python live Docker audit. The 2 Go tasks were
  live-verified separately, so 97 of 113 tasks had neither that live audit nor the targeted Go
  checks.
- This page does not claim that DeepSWE has no other defects.
- A clean Aethens report is not a proof that a verifier is sound.
