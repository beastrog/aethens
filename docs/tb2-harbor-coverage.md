# Terminal-Bench 2 coverage under the harbor runner profile

**STATIC/DRY-RUN classification. Live Docker coverage numbers are not claimed.**

- Benchmark: Terminal-Bench 2 at `2fd12b88aafdd04a52c298e3940bcb189f9766d6`
- Tasks scanned: 89
- Runnable in the default sandbox (static): 0
- Runnable under `--profile harbor` after dependencies are baked into the image (static): 86
- Not runnable under that profile (static): 3
- Live Docker runs recorded: None

The harbor profile is opt-in (`aethens audit --profile harbor`). It runs as root with a writable container layer and `--network none`. Test-time package installs must be baked into the image first. A task file cannot select this profile.

Audit containers still mount the disposable copy at `/work`. Harbor tests that read `/app` and `/tests` need the same path mapping `aethens convert-tb2` already builds into the derived image (`/app` -> `/work`, `/tests` -> `/work/tests`). This report does not claim those converted images were executed here.

## Live Docker command

Pull the task images, then:

```sh
bench/tbench/fetch_tb2.sh /path/to/terminal-bench-2
# pull each task image named in task.toml, then:
aethens convert-tb2 --tb2 /path/to/terminal-bench-2 --out /tmp/tb2
aethens audit /tmp/tb2/tasks --profile harbor --budget smoke --no-cache
```

If Docker or the Terminal-Bench 2 images are missing, keep the static report. Do not fill in live run counts by hand.

## Tasks that the static scan says cannot run

| Task | Reasons |
|---|---|
| `fix-ocaml-gc` | tests/test.sh clones a repository at test time (needs network) |
| `sam-cell-seg` | tests/test.sh downloads a non-package artifact at test time (needs network) |
| `train-fasttext` | file over 5 MiB would be copied into aethens-task/v1: tests/private_test.tar.gz |

## Tasks the static scan says can run after baking dependencies

| Task | Notes |
|---|---|
| `adaptive-rejection-sampler` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `bn-fit-modify` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `break-filter-js-from-html` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `build-cython-ext` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `build-pmars` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `build-pov-ray` | verifier timeout_sec 12000.0 exceeds aethens-task/v1 max 3600; a converted task would run with the cap; task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `caffe-cifar-10` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `cancel-async-tasks` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `chess-best-move` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `circuit-fibsqrt` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `cobol-modernization` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `code-from-image` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `compile-compcert` | task memory_mb 4096 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed; task cpus 2 is above Aethens default 1.0; the harbor profile keeps the default unless Limits are changed |
| `configure-git-webserver` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `constraints-scheduling` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `count-dataset-tokens` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `crack-7z-hash` | task memory_mb 4096 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `custom-memory-heap-crash` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `db-wal-recovery` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `distribution-search` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `dna-assembly` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `dna-insert` | task memory_mb 4096 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `extract-elf` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `extract-moves-from-video` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `feal-differential-cryptanalysis` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `feal-linear-cryptanalysis` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `filter-js-from-html` | task memory_mb 4096 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `financial-document-processor` | task memory_mb 4096 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `fix-code-vulnerability` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `fix-git` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `gcode-to-text` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `git-leak-recovery` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `git-multibranch` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `gpt2-codegolf` | task memory_mb 8192 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `headless-terminal` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `hf-model-inference` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `install-windows-3.11` | task memory_mb 4096 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed; task cpus 2 is above Aethens default 1.0; the harbor profile keeps the default unless Limits are changed |
| `kv-store-grpc` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `large-scale-text-editing` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `largest-eigenval` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `llm-inference-batching-scheduler` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `log-summary-date-ranges` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `mailman` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `make-doom-for-mips` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `make-mips-interpreter` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `mcmc-sampling-stan` | task memory_mb 8192 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed; task cpus 4 is above Aethens default 1.0; the harbor profile keeps the default unless Limits are changed |
| `merge-diff-arc-agi-task` | task memory_mb 4096 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `model-extraction-relu-logits` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `modernize-scientific-stack` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `mteb-leaderboard` | task memory_mb 4096 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `mteb-retrieve` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `multi-source-data-merger` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `nginx-request-logging` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `openssl-selfsigned-cert` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `overfull-hbox` | task memory_mb 4096 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed; task cpus 2 is above Aethens default 1.0; the harbor profile keeps the default unless Limits are changed |
| `password-recovery` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `path-tracing` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `path-tracing-reverse` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `polyglot-c-py` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `polyglot-rust-c` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `portfolio-optimization` | task memory_mb 4096 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `protein-assembly` | task memory_mb 4096 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `prove-plus-comm` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `pypi-server` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `pytorch-model-cli` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `pytorch-model-recovery` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `qemu-alpine-ssh` | task memory_mb 4096 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `qemu-startup` | task memory_mb 4096 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `query-optimize` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `raman-fitting` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `regex-chess` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `regex-log` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `reshard-c4-data` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `rstan-to-pystan` | task memory_mb 8192 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed; task cpus 4 is above Aethens default 1.0; the harbor profile keeps the default unless Limits are changed |
| `sanitize-git-repo` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `schemelike-metacircular-eval` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `sparql-university` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `sqlite-db-truncate` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `sqlite-with-gcov` | file over 5 MiB outside tests/ and solution/: environment/vendor/sqlite-fossil-release.tar.gz; task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `torch-pipeline-parallelism` | task memory_mb 4096 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `torch-tensor-parallelism` | task memory_mb 4096 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `tune-mjcf` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `video-processing` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `vulnerable-secret` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `winning-avg-corewars` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |
| `write-compressor` | task memory_mb 2048 is above Aethens default 1024; the harbor profile keeps the default unless Limits are changed |

A clean static classification is not a live audit and is not a claim that any Terminal-Bench 2 verifier is sound.
