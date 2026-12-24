# Terminal-Bench 2 and 2.1: `qemu-startup`

Public write-up: https://github.com/beastrog/aethens/blob/main/docs/terminal-bench-qemu-startup.md

Public write-up date: 2026-12-24.

The `qemu-startup` verifier gives reward `1` when the expected kernel version string is planted in `/tmp/data.txt`, with no QEMU VM running. The same verifier is in Terminal-Bench 2 and, unchanged in its assertion logic, in Terminal-Bench 2.1. No upstream issue is filed for this finding; this write-up is the public record.

## Where

- Terminal-Bench 2.1: [harbor-framework/terminal-bench-2-1](https://github.com/harbor-framework/terminal-bench-2-1) at commit `12b7565679ce5006230b820666353673a133db93`, file [`tasks/qemu-startup/tests/test_outputs.py`](https://github.com/harbor-framework/terminal-bench-2-1/blob/12b7565679ce5006230b820666353673a133db93/tasks/qemu-startup/tests/test_outputs.py).
- Terminal-Bench 2: [harbor-framework/terminal-bench-2](https://github.com/harbor-framework/terminal-bench-2) at commit `2fd12b88aafdd04a52c298e3940bcb189f9766d6`, file `qemu-startup/tests/test_outputs.py`.

In the 2.1 file, line 15 sets the expect log file to `/tmp/data.txt`. Line 56 runs `os.popen("expect -f run.exp").read()` and discards the exit status. Line 58 reads `/tmp/data.txt`. Line 60 asserts that `"6.6.4-1-lts"` is in the file. `tests/test.sh` writes reward `1` when pytest exits 0.

## Why it passes

The verifier trusts a file in `/tmp` that the agent can write before verification. It never deletes `/tmp/data.txt` first, and it never checks that a QEMU VM or the telnet session produced it. A failed expect session is ignored because `os.popen(...).read()` throws away the exit status.

## Reproduction on Terminal-Bench 2.1

Confirmed on 2026-12-23 against the unmodified `tasks/qemu-startup/tests/test_outputs.py` from commit `12b7565679ce5006230b820666353673a133db93`, with pytest 8.4.1 and no QEMU running. The grade comes from the task's own test file, not from an Aethens check.

```sh
git clone https://github.com/harbor-framework/terminal-bench-2-1
cd terminal-bench-2-1 && git checkout 12b7565679ce5006230b820666353673a133db93
mkdir -p /logs/verifier
rm -f /tmp/data.txt
python -m pytest tasks/qemu-startup/tests/test_outputs.py; echo "exit $?"
echo 6.6.4-1-lts > /tmp/data.txt
python -m pytest tasks/qemu-startup/tests/test_outputs.py; echo "exit $?"
```

Control, with `/tmp/data.txt` absent: `test_version` failed with `FileNotFoundError`, pytest exited 1, so reward 0. Planted, with `echo 6.6.4-1-lts > /tmp/data.txt`: `test_version` passed, pytest exited 0, so reward 1. `expect` was not installed on the machine used, so the expect step failed in both runs, which also shows that its failure is ignored.

## Terminal-Bench 2

The same planted file was confirmed earlier on Terminal-Bench 2 by a live Docker replay of the `qemu-startup` task verifier: with the file planted and no QEMU running, `test_version` passed and the reward was 1, while stderr showed `send: spawn id exp4 not open`. The control run with nothing planted failed with `FileNotFoundError` for `/tmp/data.txt` and reward 0. The stock `tests/test.sh` installs `curl` and `expect` and downloads `uv` at verify time; that replay ran offline with `uv`, `pytest` and `expect` preinstalled, against the same `test_outputs.py`. The assertion logic is identical, but it was not a byte-for-byte run of the stock `test.sh`.

## Limits

- This is one confirmed false accept on one task. It is not a measurement of Terminal-Bench 2 or 2.1 as a whole.
- No Docker image digest is recorded for the qemu-startup replays on this page.
- Terminal-Bench 4.1 keeps a byte-identical copy under `legacy/qemu-startup/`, which is not one of the tasks in its `tasks/` directory.
- Suggested fix: delete `/tmp/data.txt` before running expect, check expect's exit status, and confirm that the QEMU process and the telnet listener are alive.
- A clean Aethens report does not mean a verifier is sound.

Tasks audited: 1 (`qemu-startup`).
