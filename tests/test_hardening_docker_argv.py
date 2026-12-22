"""Nothing a task controls can become a docker option (no Docker needed)."""

from __future__ import annotations

from pathlib import Path

import pytest

from aethens import cache
from aethens.adapters import load_harbor_task, load_task
from aethens.errors import RunnerError, SchemaError
from aethens.runner import DockerRunner, RunSpec
from aethens.tb2convert import Docker, Skip, convert

BAD_IMAGES = [
    "--volume=/:/host",
    "-v/:/host",
    "--privileged",
    "python:3.12-slim\n",
    "python:3.12-slim --privileged",
    "",
    "x" * 300,
]


def _spec(tmp_path: Path, **kw: object) -> RunSpec:
    base: dict[str, object] = {
        "image": "python:3.12-slim",
        "command": ("python", "-c", "1"),
        "layers": ((tmp_path, Path(".")),),
        "timeout_s": 5.0,
    }
    return RunSpec(**(base | kw))  # type: ignore[arg-type]


def _harbor_task(root: Path, image: str) -> Path:
    (root / "tests").mkdir(parents=True)
    (root / "instruction.md").write_text("do it\n")
    (root / "tests" / "test.sh").write_text("#!/bin/bash\npytest\n")
    escaped = image.replace("\n", "\\n")
    (root / "task.toml").write_text(f'[environment]\ndocker_image = "{escaped}"\n')
    return root


@pytest.mark.parametrize("profile", ["default", "harbor"])
@pytest.mark.parametrize("image", BAD_IMAGES)
def test_the_runner_refuses_an_image_that_docker_could_read_as_an_option(
    tmp_path: Path, image: str, profile: str
) -> None:
    runner = DockerRunner(profile=profile)
    with pytest.raises(RunnerError, match="not a valid image reference"):
        runner.build_argv(_spec(tmp_path, image=image), tmp_path, "aethens-x")


@pytest.mark.parametrize("image", [i for i in BAD_IMAGES if i])
def test_the_harbor_loader_refuses_the_same_images(tmp_path: Path, image: str) -> None:
    with pytest.raises(SchemaError, match="not a valid image reference"):
        load_harbor_task(_harbor_task(tmp_path / "t", image))


def test_the_harbor_loader_keeps_ordinary_images(tmp_path: Path) -> None:
    image = "registry.example.com:5000/team/env@sha256:" + "a" * 64
    assert load_harbor_task(_harbor_task(tmp_path / "t", image)).task.image == image


@pytest.mark.parametrize("image", BAD_IMAGES)
def test_the_image_fingerprint_refuses_the_same_images(image: str) -> None:
    with pytest.raises(RunnerError, match="not a valid image reference"):
        cache.inspect_image_fingerprint("/nonexistent/docker", image)


def test_the_tb2_converter_refuses_an_option_like_image(tmp_path: Path) -> None:
    task = _harbor_task(tmp_path / "t", "--format={{.Config.Env}}")
    (task / "tests" / "test.sh").write_text("uvx -p 3.13 pytest /tests/test_x.py\n")
    with pytest.raises(Skip, match="not a valid image reference"):
        convert(task, tmp_path / "out", Docker(["/nonexistent/docker"]))


@pytest.mark.parametrize("field", ["id", "image"])
def test_a_trailing_newline_is_not_part_of_an_id_or_image(tmp_path: Path, field: str) -> None:
    root = tmp_path / "t"
    for sub in ("starter", "gold", "tests"):
        (root / sub).mkdir(parents=True)
    (root / "statement.md").write_text("x\n")
    values = {"id": '"t1"', "image": '"python:3.12-slim"'}
    values[field] = values[field][:-1] + '\\n"'
    (root / "task.yaml").write_text(
        "schema: aethens-task/v1\n"
        f"id: {values['id']}\nimage: {values['image']}\n"
        "language: python\nstatement: statement.md\nstarter: starter\ntests: tests\n"
        "verifier: [python, -c, '1']\ngold: gold\n"
    )
    with pytest.raises(SchemaError, match=field):
        load_task(root)


def test_a_trailing_newline_is_not_part_of_an_environment_name(tmp_path: Path) -> None:
    with pytest.raises(RunnerError, match="invalid environment variable"):
        DockerRunner().build_argv(_spec(tmp_path, env={"A\n": "1"}), tmp_path, "aethens-x")
