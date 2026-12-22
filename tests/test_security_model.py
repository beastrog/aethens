"""docs/SECURITY_MODEL.md stays aligned with DockerRunner.build_argv."""

from __future__ import annotations

from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
DOC = REPO / "docs" / "SECURITY_MODEL.md"

# Same isolation strings tests/test_runner_unit.py asserts on build_argv.
_FLAGS = (
    "--network none",
    "--log-driver none",
    "--memory 1024m",
    "--memory-swap 1024m",
    "--cpus 1.0",
    "--pids-limit 256",
    "--read-only",
    "--tmpfs /tmp:rw,nosuid,nodev,size=256m",
    "--cap-drop ALL",
    "--security-opt no-new-privileges",
    "--pull never",
    "--workdir /work",
    '--entrypoint ""',
    "--label",
    "aethens.run=1",
    "65534:65534",
)


def test_security_model_cites_the_runner_and_states_open_items() -> None:
    text = DOC.read_text(encoding="utf-8")
    assert "DockerRunner.build_argv" in text
    assert "DockerRunner._user" in text
    assert "DockerRunner.run" in text
    assert "--profile harbor" in text
    assert "disposable machine" in text
    assert "0:0" in text
    for flag in _FLAGS:
        assert flag in text, flag
    for item in ("O1", "O2", "O3"):
        assert item in text
    assert "not fixed" in text
    assert "XDG_CACHE_HOME" in text
    assert "0700" in text
    assert "0600" in text
    for banned in ("price", "revenue", "customer", "sales", "employer"):
        assert banned not in text.lower()
