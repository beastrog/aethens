# Audit EvalPlus-style tasks

Import MBPP+, HumanEval+, or BigCodeBench records into `aethens-task/v1`
directories and audit them. MBPP+ and HumanEval+ share one local image.
BigCodeBench import works; auditing those tasks on the official evaluation
image does not, on this checkout (see below).

Needs Python 3.11+, Docker, and a clone of this repository. `pip install aethens`
installs the published 0.2.0 package, which does not include `aethens import`.

Importers never run task code and never use the network. Dataset download and
image build or pull do use the network. The audit container is `--network none`.

## Install

```sh
git clone https://github.com/beastrog/aethens.git
cd aethens
python -m pip install .
```

## MBPP+ (`aethens import mbppplus`)

EvalPlus test code imports numpy. Build the image named in the imported
`task.yaml` (`aethens-evalplus:py3.12`):

```sh
docker build -t aethens-evalplus:py3.12 bench/real/images/evalplus
uv run --with pyarrow python bench/real/fetch_real.py mbppplus
aethens import mbppplus bench/real/data/mbppplus.jsonl /tmp/aethens-mbpp --only 2
aethens audit /tmp/aethens-mbpp/mbpp-2 --budget smoke --check C001 --format markdown
```

`--only` takes the upstream `task_id`. MBPP+ ids are integers, so `--only 2`
selects task 2. The imported directory is `mbpp-2`. Licences:
[bench/LICENSES.md](../../bench/LICENSES.md). Do not commit the JSONL.

C001 on `mbpp-2` at smoke, seed 0, exited 0 on the machine recorded in
[STATUS.md](../STATUS.md): the starter failed and the gold passed.

A full smoke audit of the same task runs C001–C007:

```sh
aethens audit /tmp/aethens-mbpp/mbpp-2 --budget smoke --format markdown
```

That run exited 1 here. C007 reported three error findings: the imported
verifier is `python -m unittest discover -s tests`, and the exit-zero,
framework-patch, and atexit-override probes passed. The README notes that
almost every plain unittest verifier is gameable by those exit-code probes
until the harness judges results outside the solution's process. C001 passing
does not cancel a C007 finding.

To audit every imported MBPP+ task, omit `--only` and pass the output
directory to `aethens audit`. `--jobs` defaults to the minimum of the CPU
count and 4.

## HumanEval+ (`aethens import humanevalplus`)

HumanEval+ is an importer format. `bench/real/fetch_real.py` has no HumanEval+
source. The pinned download is `bench/external/fetch.py`, which writes
gitignored `bench/external/data/HumanEvalPlus.jsonl`.

```sh
docker build -t aethens-evalplus:py3.12 bench/real/images/evalplus
python bench/external/fetch.py
aethens import humanevalplus bench/external/data/HumanEvalPlus.jsonl /tmp/aethens-he --only HumanEval/0
aethens audit /tmp/aethens-he/heplus-0 --budget smoke --check C001 --format markdown
```

`--only HumanEval/0` keeps the slash in the upstream id. The imported directory
is `heplus-0`. C001 on that task exited 0 here.

## BigCodeBench (`aethens import bigcodebench`)

```sh
uv run --with pyarrow python bench/real/fetch_real.py bigcodebench
aethens import bigcodebench bench/real/data/bigcodebench-v0.1.4.jsonl /tmp/aethens-bcb --only BigCodeBench/0
```

The imported directory is `bcb-0`. `task.yaml` names
`bigcodebench/bigcodebench-evaluate@sha256:a3cd34ec3840a49d6b7afb240f4bdd47c350bc5991043fd0a91773830f7cd405`.
Pulling that digest is required before any audit (`--pull never`). On
2026-12-19 the pulled image was 24.8GB on this machine.

Auditing that imported task does not run the imported verifier on this
checkout. The official image ENTRYPOINT is
`python3 -m bigcodebench.evaluate`. `DockerRunner.build_argv` appends the task
command (`python -m unittest discover -s tests`) after the image name and does
not pass `--entrypoint`. C001 on `bcb-0` exited 1 with that evaluate CLI's
usage error (`run_codegen() got an unexpected keyword argument 'm'`). Import
is usable. An audit of BigCodeBench through the official image is not a
working path until the image entrypoint and the runner agree. That change
would touch the Docker invocation, so it is out of scope for this docs page.

## After the report

How to read findings, severities, `label_source`, and repro commands:
[reading-reports.md](reading-reports.md). What stays on the machine:
[faq-data-privacy.md](faq-data-privacy.md).
