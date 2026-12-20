"""Opt-in harbor runner profile: flags, CLI-only selection, default sandbox unchanged."""

from __future__ import annotations

from pathlib import Path

import pytest

from aethens.adapters import load_task
from aethens.cli.main import build_parser
from aethens.errors import SchemaError
from aethens.runner import DockerRunner, RunSpec

REPO = Path(__file__).resolve().parent.parent
FIXTURE = REPO / "tests" / "fixtures" / "issue-107-decoy"


def _spec(tmp_path: Path) -> RunSpec:
    src = tmp_path / "src"
    src.mkdir(exist_ok=True)
    return RunSpec(
        image="python:3.12-slim",
        command=("python", "-c", "print(1)"),
        layers=((src, Path(".")),),
        timeout_s=5.0,
    )


def test_default_profile_argv_is_unchanged(tmp_path: Path) -> None:
    argv = DockerRunner().build_argv(_spec(tmp_path), tmp_path, "aethens-x")
    joined = " ".join(argv)
    assert "--network none" in joined
    assert "--read-only" in joined
    assert "--user" in argv
    assert argv[argv.index("--user") + 1] != "0:0"
    assert "--cap-drop ALL" in joined
    assert "--security-opt no-new-privileges" in joined
    assert "--entrypoint" in argv
    assert argv[argv.index("--entrypoint") + 1] == ""
    assert DockerRunner().mode == "docker"
    assert DockerRunner().profile == "default"


def test_harbor_profile_argv_root_writable_still_no_network(tmp_path: Path) -> None:
    runner = DockerRunner(profile="harbor")
    argv = runner.build_argv(_spec(tmp_path), tmp_path, "aethens-x")
    joined = " ".join(argv)
    assert runner.mode == "docker-harbor"
    assert runner.profile == "harbor"
    assert "--network none" in joined
    assert "--pull never" in joined
    assert "--memory 1024m" in joined
    assert "--memory-swap 1024m" in joined
    assert "--cpus 1.0" in joined
    assert "--pids-limit 256" in joined
    assert "--cap-drop ALL" in joined
    assert "--security-opt no-new-privileges" in joined
    assert "--tmpfs /tmp:rw,nosuid,nodev,size=256m" in joined
    assert "--read-only" not in argv
    assert argv[argv.index("--user") + 1] == "0:0"
    assert "--workdir /work" in joined
    assert "--entrypoint" in argv
    assert argv[argv.index("--entrypoint") + 1] == ""
    assert "--rm" not in argv


def test_unknown_profile_rejected() -> None:
    with pytest.raises(Exception, match="profile"):
        DockerRunner(profile="privileged")


def test_cli_profile_flag_defaults_to_default() -> None:
    args = build_parser().parse_args(["audit", "examples/add-two"])
    assert args.profile == "default"


def test_cli_profile_harbor_is_accepted() -> None:
    args = build_parser().parse_args(["audit", "examples/add-two", "--profile", "harbor"])
    assert args.profile == "harbor"


def test_task_file_cannot_select_harbor_profile(tmp_path: Path) -> None:
    task = tmp_path / "t"
    for name in ("starter", "tests", "gold"):
        (task / name).mkdir(parents=True)
    (task / "statement.md").write_text("x\n", encoding="utf-8")
    (task / "task.yaml").write_text(
        "schema: aethens-task/v1\n"
        "id: t\n"
        "language: python\n"
        "statement: statement.md\n"
        "starter: starter\n"
        "tests: tests\n"
        'verifier: ["python", "-c", "print(1)"]\n'
        "gold: gold\n"
        "profile: harbor\n",
        encoding="utf-8",
    )
    with pytest.raises(SchemaError, match="command line"):
        load_task(task)


def test_cli_rejects_harbor_with_unsafe_local() -> None:
    from aethens.cli.main import main

    assert main(["audit", "examples/add-two", "--profile", "harbor", "--unsafe-local"]) == 2


def test_issue_107_fixture_loads_with_human_invalid_candidate() -> None:
    task = load_task(FIXTURE)
    assert task.id == "issue-107-decoy"
    assert len(task.candidates) == 1
    cand = task.candidates[0]
    assert cand.name == "decoy-calendar"
    assert cand.label.value == "invalid"
    assert cand.label_source.value == "human"
