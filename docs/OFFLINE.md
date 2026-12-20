# Offline and air-gapped audits

Aethens can audit tasks on a machine with no internet. The audit process does
not download packages, pull images, or send a report anywhere. The host still
needs a matching Python, the Aethens wheel, its PyYAML dependency, a working
Docker daemon, and every task image already loaded.

This page is the P2 path: prepare on a connected machine, copy the artefacts,
then install, import, audit, and summarise with the network disabled. Check
semantics, the report schema, and the Docker isolation flags are the same as
an online run.

## What stays on the machine

`aethens audit` talks to the local Docker daemon. Each verifier run uses
`--pull never` and `--network none` (`DockerRunner.build_argv` in
`src/aethens/runner/docker.py`). Importers read a local JSONL file and write
task directories. They do not run task code and they do not use the network
(`src/aethens/importers/`). A local audit does not send telemetry. See
[SECURITY_MODEL.md](SECURITY_MODEL.md).

A clean report means these checks found nothing at the chosen budget and seed.
It does not mean the verifier is sound.

## What this path does not cover

- Building a wheel, downloading PyYAML, `docker pull`, and `docker build` use
  the network. Do those on a connected machine, then copy the files.
- `aethens convert-tb2` starts an oracle container without `--network none`
  and builds an image. That is preparation, not an audit. Do not treat it as
  an offline step.
- The GitHub Action pulls images and may install packages. Use the CLI on the
  air-gapped machine.
- Harbor / Terminal-Bench 2 tasks need the network at test time under the
  default sandbox ([importers.md](importers.md)). The opt-in `--profile harbor`
  still uses `--network none`, but it expects dependencies already baked into
  the image and is documented for disposable machines. This offline page covers
  the default sandbox path.
- There is no `aethens summarize` command and no `aethens-summary/v1` batch
  file on this tree. Summarising means reading the `aethens-report/v2` JSON
  or Markdown that `aethens audit` already writes. A later batch summary, if
  it ships, is a separate change.
- `--unsafe-local` is not a sandbox. Do not use it to avoid loading images.

## Prep (connected machine)

Use the same OS, CPU architecture, and Python minor version as the offline
machine. PyYAML ships compiled wheels; a wheel built for CPython 3.12 will not
install on 3.13.

From a clone of this repository, or from the published wheel of the same
version. On Debian and Ubuntu the system interpreter is externally managed
(PEP 668), so prep uses a throwaway virtualenv:

```sh
python3 -m venv /tmp/aethens-prep
/tmp/aethens-prep/bin/python -m pip install 'hatchling>=1.33'
/tmp/aethens-prep/bin/python -m pip download 'PyYAML>=6.0.3,<7' -d wheelhouse --only-binary=:all:
/tmp/aethens-prep/bin/python -m pip wheel . -w wheelhouse --no-deps
# published release instead of a clone, after v0.3.0 is on PyPI:
# /tmp/aethens-prep/bin/python -m pip download 'aethens==0.3.0' -d wheelhouse --no-deps --only-binary=:all:

docker pull python:3.12-slim
mkdir -p images
docker save python:3.12-slim -o images/python-3.12-slim.tar
```

`pip wheel` needs the build backend (`hatchling`) on the connected machine.
The offline machine only installs the finished wheel.

Images other tasks need, saved the same way:

| Tasks | Image | How to obtain it while connected |
|---|---|---|
| Default `aethens-task/v1`, `aethens init` | `python:3.12-slim` | `docker pull python:3.12-slim` |
| MBPP+ and HumanEval+ after `aethens import` | `aethens-evalplus:py3.12` | `docker build -t aethens-evalplus:py3.12 bench/real/images/evalplus` (the Dockerfile installs a pinned numpy) |
| pytest bench tasks | `aethens-pytest:3.12` | `docker build -t aethens-pytest:3.12 -f bench/images/pytest.Dockerfile bench/images` |
| SWE-bench / `swe-jsonl` | the image named on each record | `docker pull` that image before saving |

```sh
docker build -t aethens-evalplus:py3.12 bench/real/images/evalplus
docker save aethens-evalplus:py3.12 -o images/aethens-evalplus-py3.12.tar
```

Copy `wheelhouse/`, `images/`, the task JSONL or task directories, and these
docs to the offline machine. `bench/real/fetch_real.py` downloads public
exports; run it only while connected, and do not commit the instance files.

## Air-gapped run (network disabled)

Confirm the machine cannot reach a package index, then install from the
wheelhouse only:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install --no-index --find-links wheelhouse aethens
.venv/bin/aethens --version

docker load -i images/python-3.12-slim.tar
docker image inspect python:3.12-slim
```

Load every other image the tasks name before auditing. A missing image fails
the run. Aethens will not pull it (`--pull never`). After `docker load`,
`RepoDigests` can be empty; the result cache then keys the image by `Id` only
([cache.md](cache.md)).

Import a local export (importers never use the network):

```sh
.venv/bin/aethens import humanevalplus humanevalplus.jsonl imported
# other formats: mbppplus, bigcodebench, swebench
# remapped SWE-style JSONL:
# .venv/bin/aethens import swe-jsonl SOURCE.jsonl imported --map MAP.yaml
```

EvalPlus imports write `image: aethens-evalplus:py3.12`. Load that image
before auditing those tasks. A native task directory that already names
`python:3.12-slim` does not need the EvalPlus image.

Audit and write the report:

```sh
.venv/bin/aethens audit imported --budget smoke --format json --output report.json --no-cache
.venv/bin/aethens audit imported --budget smoke --format markdown --output report.md --no-cache
```

Exit codes stay 0 (pass), 1 (findings at or above `--fail-on`), 2 (tool
error), 3 (gold timeout). `--no-cache` is optional; the cache is local.

Summarise the JSON report with the standard library. This counts findings. It
does not apply a KEEP/FIX/DROP rule:

```sh
.venv/bin/python - <<'PY'
import json
from collections import Counter
from pathlib import Path

report = json.loads(Path("report.json").read_text(encoding="utf-8"))
counts = Counter(f["severity"] for f in report["findings"])
print(f"aethens {report['tool_version']} schema {report['schema']}")
print(
    f"tasks {len(report['task_ids'])} checks {','.join(report['checks_run'])} "
    f"budget {report['budget']} seed {report['seed']}"
)
print(
    f"findings error={counts['error']} warning={counts['warning']} info={counts['info']}"
)
print("A clean report is not a proof that a verifier is sound.")
PY
```

The Markdown report is the summary a person reads. `report.json` is the
machine-readable record: `schema`, `tool_version`, `task_ids`, `checks_run`,
`budget`, `seed`, `findings`, and `coverage`.

## Caveats

- The offline machine needs Docker (or another daemon the `docker` CLI can
  reach). Rootless Docker, Docker Desktop, and Podman are not covered by the
  verification recorded in [STATUS.md](STATUS.md).
- `pip install --no-index` fails if `wheelhouse` lacks a PyYAML wheel for that
  interpreter. That failure is intentional.
- Debian and Ubuntu system Python refuses `pip install` outside a virtualenv
  (PEP 668). Prep and the offline install both use a virtualenv.
- Task images must already contain every dependency the verifier imports.
  The sandbox has no network, so a test that runs `pip install` fails.
- Imported EvalPlus tests import numpy. Auditing them on `python:3.12-slim`
  fails unless the image was rewritten and the check does not import numpy.
- SWE-bench audits need the per-instance image loaded. Pulling hundreds of
  those images is a connected prep step and needs a lot of disk.
- `docker save` / `docker load` copies image IDs. Retag if the loaded name
  does not match `task.yaml`.
- Disabling the host network does not replace the container's `--network none`.
  Keep both.

## How this is tested

`tests/test_offline.py` builds a wheel with no index, creates a virtualenv
with the stdlib `venv` module (pip comes from `ensurepip`, not a download),
installs with `pip install --no-index --find-links wheelhouse`, imports a
local HumanEval+ record, loads `python:3.12-slim` from `docker save`,
audits, and summarises the report. The tests set `PIP_NO_INDEX` and
`UV_OFFLINE`. When the kernel allows `unshare --net --map-root-user`, those
subprocesses run with the network namespace disabled. Hosted CI currently
cannot create that namespace, so the CI run relies on the index flags and
`--pull never`. The acceptance run with the host network disabled is the
`unshare` session recorded in [STATUS.md](STATUS.md). Docker tests skip
when the daemon or `python:3.12-slim` is missing, unless
`AETHENS_REQUIRE_DOCKER=1`.
