"""P2: a wheel install, import, audit and report summary with no package index.

The documented steps are in docs/OFFLINE.md. These tests never open a network
connection. When the kernel allows a network namespace, each subprocess runs
inside one so a hidden download fails. Docker tests skip when the daemon or
``python:3.12-slim`` is missing, unless AETHENS_REQUIRE_DOCKER=1.
"""

from __future__ import annotations

import base64
import functools
import hashlib
import json
import os
import shutil
import subprocess
import sys
import zipfile
from collections import Counter
from pathlib import Path

import pytest
import yaml

from aethens import __version__

REPO = Path(__file__).resolve().parent.parent
DOC = REPO / "docs" / "OFFLINE.md"
IMAGE = "python:3.12-slim"

# Shortened HumanEval+ record shape (same fields as tests/test_importers.py).
# The check does not import numpy, so the written task can run on python:3.12-slim
# after the image field is rewritten. Real EvalPlus exports need aethens-evalplus:py3.12.
HE_ROW = {
    "task_id": "HumanEval/7",
    "prompt": 'def inc(x: int) -> int:\n    """Return x + 1."""\n',
    "canonical_solution": "    return x + 1\n",
    "entry_point": "inc",
    "test": "def check(candidate):\n    assert candidate(1) == 2\n",
}

_DOC_NEEDLES = (
    "wheelhouse",
    "--no-index",
    "PyYAML",
    "docker save",
    "docker load",
    "aethens import",
    "aethens audit",
    "summar",
    "python:3.12-slim",
    "aethens-evalplus:py3.12",
    "network",
)


def test_offline_doc_lists_prep_and_airgap_steps() -> None:
    text = DOC.read_text(encoding="utf-8")
    for needle in _DOC_NEEDLES:
        assert needle in text, needle
    lowered = text.lower()
    for banned in ("price", "revenue", "customer", "sales", "employer"):
        assert banned not in lowered
    assert "aethens-summary/v1" in text
    assert "cannot be exploited" not in lowered
    readme = (REPO / "docs" / "README.md").read_text(encoding="utf-8")
    assert "OFFLINE.md" in readme


def _uv() -> str:
    found = shutil.which("uv")
    if found is None:
        pytest.skip("uv is required to build and install a wheel with no index")
    return found


@functools.cache
def _unshare_prefix() -> tuple[str, ...]:
    """Return an unshare prefix that drops the network, or () if that is unavailable."""
    unshare = shutil.which("unshare")
    if unshare is None:
        return ()
    started = subprocess.run(
        [unshare, "--net", "--map-root-user", sys.executable, "-c", "print('unshare-ok')"],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    if started.returncode != 0 or "unshare-ok" not in started.stdout:
        return ()
    probe = subprocess.run(
        [
            unshare,
            "--net",
            "--map-root-user",
            sys.executable,
            "-c",
            "import socket; socket.create_connection(('1.1.1.1', 443), 2)",
        ],
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )
    # A usable namespace makes the TCP probe fail. Success would mean the
    # namespace did not actually disable the network.
    if probe.returncode == 0:
        return ()
    return (unshare, "--net", "--map-root-user")


def _run(
    argv: list[str],
    *,
    cwd: Path | None = None,
    timeout: int = 120,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    merged = os.environ.copy()
    merged["PIP_NO_INDEX"] = "1"
    merged["PIP_DISABLE_PIP_VERSION_CHECK"] = "1"
    merged["UV_OFFLINE"] = "1"
    merged["UV_NO_INDEX"] = "1"
    # tests/conftest.py points XDG_CACHE_HOME at a temp dir so the result cache
    # stays out of the real home. uv treats $XDG_CACHE_HOME/uv as its cache, so
    # keep uv on the real cache that `uv sync` filled. No index is contacted.
    merged["UV_CACHE_DIR"] = str(Path.home() / ".cache" / "uv")
    if env:
        merged.update(env)
    return subprocess.run(
        [*_unshare_prefix(), *argv],
        cwd=cwd,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
        env=merged,
    )


def _assert_network_disabled_when_namespaced() -> None:
    prefix = _unshare_prefix()
    if not prefix:
        return
    probe = _run(
        [
            sys.executable,
            "-c",
            "import socket; socket.create_connection(('1.1.1.1', 443), 2)",
        ],
        timeout=10,
    )
    assert probe.returncode != 0


def _build_wheel(wheelhouse: Path) -> Path:
    built = _run(
        [_uv(), "build", "--wheel", "--offline", "--out-dir", str(wheelhouse)],
        cwd=REPO,
        timeout=120,
    )
    assert built.returncode == 0, built.stderr
    wheels = sorted(wheelhouse.glob(f"aethens-{__version__}-*.whl"))
    assert wheels, f"no aethens wheel in {wheelhouse}: {built.stdout}\n{built.stderr}"
    return wheels[0]


def _record_line(rel: str, data: bytes) -> str:
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode()
    return f"{rel},sha256={digest},{len(data)}"


def _pyyaml_wheel_from_installed(wheelhouse: Path) -> Path:
    """Rebuild a PyYAML wheel from the copy already imported by this process.

    Tests cannot download a wheel. The air-gapped docs tell the user to put a
    matching PyYAML wheel in the wheelhouse during prep.
    """
    site = Path(yaml.__file__).resolve().parent.parent
    dist = next(site.glob("pyyaml-*.dist-info"))
    version = dist.name.removeprefix("pyyaml-").removesuffix(".dist-info")
    tags = [
        line.split(": ", 1)[1]
        for line in (dist / "WHEEL").read_text(encoding="utf-8").splitlines()
        if line.startswith("Tag: ")
    ]
    assert tags, f"{dist} has no Tag line"
    out = wheelhouse / f"pyyaml-{version}-{tags[0]}.whl"
    records: list[str] = []
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for folder in (site / "yaml", site / "_yaml", dist):
            if not folder.exists():
                continue
            for path in sorted(folder.rglob("*")):
                if not path.is_file() or path.name == "RECORD" or "__pycache__" in path.parts:
                    continue
                rel = path.relative_to(site).as_posix()
                data = path.read_bytes()
                archive.writestr(rel, data)
                records.append(_record_line(rel, data))
        record_name = f"{dist.name}/RECORD"
        records.append(f"{record_name},,")
        archive.writestr(record_name, "\n".join(records) + "\n")
    return out


def _create_venv(venv: Path) -> None:
    """Create a venv with pip from the stdlib. ``uv venv --seed`` would fetch pip."""
    created = _run([sys.executable, "-m", "venv", str(venv)], timeout=60)
    assert created.returncode == 0, created.stderr
    assert (venv / "bin" / "pip").is_file()


def _offline_venv(root: Path, wheelhouse: Path) -> Path:
    venv = root / "venv"
    _create_venv(venv)
    _pyyaml_wheel_from_installed(wheelhouse)
    pip = venv / "bin" / "pip"
    installed = _run(
        [str(pip), "install", "--no-index", "--find-links", str(wheelhouse), "aethens"],
        timeout=60,
    )
    assert installed.returncode == 0, installed.stderr
    version = _run([str(venv / "bin" / "aethens"), "--version"], timeout=30)
    assert version.returncode == 0, version.stderr
    assert __version__ in version.stdout
    return venv


def _write_humaneval_jsonl(path: Path) -> None:
    path.write_text(json.dumps(HE_ROW) + "\n", encoding="utf-8")


def _import_task(aethens: Path, source: Path, out: Path) -> Path:
    imported = _run(
        [str(aethens), "import", "humanevalplus", str(source), str(out)],
        timeout=30,
    )
    assert imported.returncode == 0, imported.stderr
    assert "imported 1 task" in imported.stdout
    task = out / "heplus-7"
    assert (task / "task.yaml").is_file()
    return task


def test_offline_wheel_install_and_import(tmp_path: Path) -> None:
    _assert_network_disabled_when_namespaced()
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    _build_wheel(wheelhouse)
    venv = _offline_venv(tmp_path, wheelhouse)
    source = tmp_path / "he.jsonl"
    _write_humaneval_jsonl(source)
    task = _import_task(venv / "bin" / "aethens", source, tmp_path / "tasks")
    loaded = _run(
        [
            str(venv / "bin" / "python"),
            "-c",
            f"from aethens.adapters import load_task; t = load_task({str(task)!r}); print(t.id)",
        ],
        timeout=30,
    )
    assert loaded.returncode == 0, loaded.stderr
    assert loaded.stdout.strip() == "heplus-7"


def _save_and_load_default_image(work: Path) -> None:
    archive = work / "python-3.12-slim.tar"
    saved = _run(["docker", "save", IMAGE, "-o", str(archive)], timeout=120)
    assert saved.returncode == 0, saved.stderr
    assert archive.is_file() and archive.stat().st_size > 0
    loaded = _run(["docker", "load", "-i", str(archive)], timeout=120)
    assert loaded.returncode == 0, loaded.stderr
    inspect = _run(["docker", "image", "inspect", IMAGE], timeout=30)
    assert inspect.returncode == 0, inspect.stderr


def _point_task_at_slim(task: Path) -> None:
    yaml_path = task / "task.yaml"
    text = yaml_path.read_text(encoding="utf-8")
    assert "aethens-evalplus:py3.12" in text
    # Importers quote the image (json.dumps); older drafts were bare.
    rewritten = text.replace('image: "aethens-evalplus:py3.12"', f"image: {IMAGE}").replace(
        "image: aethens-evalplus:py3.12", f"image: {IMAGE}"
    )
    assert rewritten != text
    yaml_path.write_text(rewritten, encoding="utf-8")


def _summarize(report_path: Path) -> str:
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["schema"] == "aethens-report/v2"
    counts = Counter(str(f["severity"]) for f in report["findings"])
    return (
        f"aethens {report['tool_version']} schema {report['schema']}\n"
        f"tasks {len(report['task_ids'])} checks {','.join(report['checks_run'])} "
        f"budget {report['budget']} seed {report['seed']}\n"
        f"findings error={counts['error']} warning={counts['warning']} info={counts['info']}\n"
        "A clean report is not a proof that a verifier is sound.\n"
    )


@pytest.mark.docker
def test_offline_load_audit_and_summarize(tmp_path: Path) -> None:
    _assert_network_disabled_when_namespaced()
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    _build_wheel(wheelhouse)
    venv = _offline_venv(tmp_path, wheelhouse)
    _save_and_load_default_image(tmp_path)
    source = tmp_path / "he.jsonl"
    _write_humaneval_jsonl(source)
    task = _import_task(venv / "bin" / "aethens", source, tmp_path / "tasks")
    _point_task_at_slim(task)
    report_path = tmp_path / "report.json"
    audited = _run(
        [
            str(venv / "bin" / "aethens"),
            "audit",
            str(task),
            "--budget",
            "smoke",
            "--format",
            "json",
            "--output",
            str(report_path),
            "--no-cache",
            "--jobs",
            "1",
        ],
        timeout=300,
        env={"XDG_CACHE_HOME": str(tmp_path / "xdg-cache")},
    )
    # C001 must be able to run. A non-zero exit from later checks is still an
    # audit result; a tool error (2) or a missing image is a failure of this path.
    assert audited.returncode in (0, 1, 3), audited.stderr
    assert report_path.is_file()
    summary = _summarize(report_path)
    assert "aethens-report/v2" in summary
    assert "not a proof that a verifier is sound" in summary
    report = json.loads(report_path.read_text(encoding="utf-8"))
    assert report["task_ids"] == ["heplus-7"]
    assert "C001" in report["checks_run"]
    c001_coverage = [row for row in report["coverage"] if row["check_id"] == "C001"]
    c001_findings = [row for row in report["findings"] if row["check_id"] == "C001"]
    assert c001_coverage or c001_findings


def test_offline_install_refuses_the_index_when_pyyaml_is_absent(tmp_path: Path) -> None:
    """pip --no-index must fail loudly if the wheelhouse has no PyYAML wheel."""
    wheelhouse = tmp_path / "wheelhouse"
    wheelhouse.mkdir()
    wheel = _build_wheel(wheelhouse)
    venv = tmp_path / "venv"
    _create_venv(venv)
    pip = venv / "bin" / "pip"
    # Install the wheel path, not the name `aethens`, so pip cannot satisfy the
    # request from a local name lookup that skips the missing PyYAML dependency.
    failed = _run(
        [str(pip), "install", "--no-index", "--find-links", str(wheelhouse), str(wheel)],
        timeout=60,
    )
    assert failed.returncode != 0
    combined = (failed.stderr + failed.stdout).lower()
    assert "pyyaml" in combined or "yaml" in combined


def test_namespaced_run_cannot_reach_the_network() -> None:
    prefix = _unshare_prefix()
    if not prefix:
        pytest.skip("kernel user+network namespace is not available")
    probe = _run(
        [
            sys.executable,
            "-c",
            "import socket; socket.create_connection(('1.1.1.1', 443), 2)",
        ],
        timeout=10,
    )
    assert probe.returncode != 0
