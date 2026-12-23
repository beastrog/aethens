"""Repository hygiene for B7: workflows, the Action, release, README traceability."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path
from typing import Any

import yaml

REPO = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO / ".github" / "workflows"
USES = re.compile(r"uses:\s*([^\s#]+)")


def _yaml(path: Path) -> Any:
    data = yaml.safe_load(path.read_text())
    # PyYAML parses the bare key `on` as boolean True.
    if isinstance(data, dict) and True in data:
        data["on"] = data.pop(True)
    return data


def test_required_files_exist() -> None:
    for name in (
        "README.md",
        "LICENSE",
        "SECURITY.md",
        "CONTRIBUTING.md",
        "CODE_OF_CONDUCT.md",
        "CHANGELOG.md",
        "action.yml",
        "docs/DISCLOSURE.md",
        "docs/task-format.md",
        "docs/report-schema.json",
        "docs/summary-schema.json",
        "bench/summary-golden.json",
        ".github/ISSUE_TEMPLATE/bug_report.yml",
        ".github/ISSUE_TEMPLATE/feature_request.yml",
        ".github/ISSUE_TEMPLATE/false_positive.yml",
        ".github/ISSUE_TEMPLATE/new_check_proposal.yml",
        "SUPPORT.md",
        "GOVERNANCE.md",
        "NOTICE",
        "docs/LICENSING.md",
        ".github/ISSUE_TEMPLATE/ran-it.yml",
        ".github/workflows/ci.yml",
        ".github/workflows/release.yml",
        ".github/workflows/action-selftest.yml",
        ".github/workflows/website.yml",
    ):
        assert (REPO / name).is_file(), name


def test_all_third_party_actions_pinned_to_sha() -> None:
    for path in [*WORKFLOWS.glob("*.yml"), REPO / "action.yml"]:
        for ref in USES.findall(path.read_text()):
            if ref.startswith("./"):
                continue
            assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", ref), f"{path.name}: {ref}"


def test_no_secrets_and_no_pull_request_target() -> None:
    for path in [*WORKFLOWS.glob("*.yml"), REPO / "action.yml"]:
        text = path.read_text()
        assert "secrets: inherit" not in text, path.name
        assert "pull_request_target" not in text, path.name
        if path.name == "traffic.yml":
            assert re.fullmatch(
                r"(?s).*secrets\.TRAFFIC_TOKEN.*",
                text,
            )
            assert not re.search(r"secrets\.(?!TRAFFIC_TOKEN\b)[A-Za-z_]", text), path.name
            continue
        assert not re.search(r"secrets\.[A-Za-z_]", text), path.name


def test_ci_and_selftest_are_read_only() -> None:
    for name in ("ci.yml", "action-selftest.yml"):
        wf = _yaml(WORKFLOWS / name)
        assert wf["permissions"] == {"contents": "read"}, name
        assert "pull_request" in wf["on"], name
    assert set(_yaml(WORKFLOWS / "action-selftest.yml")["on"]) == {"pull_request"}


def test_the_job_that_builds_the_site_cannot_deploy_it() -> None:
    # npm ci and the build run the code of every package the site uses.
    wf = _yaml(WORKFLOWS / "pages.yml")
    assert wf["permissions"] == {"contents": "read"}
    jobs = wf["jobs"]
    builders = [n for n, j in jobs.items() if any("npm " in s.get("run", "") for s in j["steps"])]
    assert builders == ["build"]
    assert jobs["build"]["permissions"] == {"contents": "read", "pages": "read"}
    assert jobs["deploy"]["permissions"] == {"pages": "write", "id-token": "write"}


def test_website_workflow_is_read_only_sha_pinned_and_does_not_deploy() -> None:
    path = WORKFLOWS / "website.yml"
    text = path.read_text()
    wf = _yaml(path)
    assert wf["permissions"] == {"contents": "read"}
    on = wf["on"]
    assert set(on) == {"pull_request", "push"}
    assert on["pull_request"] is None or "paths" not in (on["pull_request"] or {})
    assert "main" in on["push"]["branches"]
    expected_paths = [
        "website/**",
        "bench/results.json",
        "bench/external/results.json",
        ".github/workflows/website.yml",
    ]
    assert on["push"]["paths"] == expected_paths
    assert "pull_request_target" not in text
    assert "id-token" not in text
    assert "pages: write" not in text
    assert "deploy-pages" not in text
    assert "upload-pages-artifact" not in text
    assert "configure-pages" not in text
    for ref in USES.findall(text):
        assert re.fullmatch(r"[\w.-]+/[\w./-]+@[0-9a-f]{40}", ref), ref
    concurrency = wf["concurrency"]
    assert concurrency["cancel-in-progress"] == "${{ github.event_name == 'pull_request' }}"
    jobs = wf["jobs"]
    assert len(jobs) == 1
    job = jobs["build"]
    assert job["name"] == "website build"
    assert job["timeout-minutes"] == 10
    assert job["runs-on"] == "ubuntu-24.04"


def test_release_uses_trusted_publishing_only_in_publish_job() -> None:
    wf = _yaml(WORKFLOWS / "release.yml")
    assert wf["on"]["release"] == {"types": ["published"]}
    assert set(wf["on"]) == {"release", "workflow_dispatch"}
    assert wf["permissions"] == {"contents": "read"}
    jobs = wf["jobs"]
    with_id_token = [n for n, j in jobs.items() if j.get("permissions", {}).get("id-token")]
    assert set(with_id_token) == {"publish", "publish-testpypi"}
    for name in ("publish", "publish-testpypi"):
        assert jobs[name]["permissions"] == {"id-token": "write"}
    assert jobs["publish"]["environment"]["name"] == "pypi"
    assert jobs["publish"]["if"] == "github.event_name == 'release'"
    assert jobs["publish-testpypi"]["environment"]["name"] == "testpypi"
    assert jobs["publish-testpypi"]["if"] == "github.event_name == 'workflow_dispatch'"
    text = (WORKFLOWS / "release.yml").read_text()
    assert "pypa/gh-action-pypi-publish@" in text
    assert "uv build" in text
    for job in jobs.values():
        for step in job["steps"]:
            inputs = {k.lower() for k in (step.get("with") or {})}
            assert not inputs & {"password", "user", "api-token", "token"}, step
    assert "PYPI_API_TOKEN" not in text.upper()


def test_action_inputs_never_interpolated_into_scripts() -> None:
    action = _yaml(REPO / "action.yml")
    assert action["runs"]["using"] == "composite"
    for step in action["runs"]["steps"]:
        if "run" in step:
            assert "${{" not in step["run"], step.get("name")


def test_readme_numbers_match_bench_results() -> None:
    from importlib.util import module_from_spec, spec_from_file_location

    spec = spec_from_file_location("render_readme", REPO / "bench" / "render_readme.py")
    assert spec and spec.loader
    mod = module_from_spec(spec)
    spec.loader.exec_module(mod)
    results = json.loads((REPO / "bench" / "results.json").read_text())
    readme = (REPO / "README.md").read_text()
    block = mod.render_block(results)
    assert block in readme, "README bench block is stale: run `python bench/render_readme.py`"


def test_readme_does_not_overclaim() -> None:
    text = (REPO / "README.md").read_text().lower()
    assert "cannot be exploited" not in text
    assert "self-authored" in text
    assert "known misses" in text


def test_action_installs_with_isolated_pip_and_caps_the_summary() -> None:
    action = _yaml(REPO / "action.yml")
    install = next(s for s in action["runs"]["steps"] if "pip install" in s.get("run", ""))
    assert "python -I -m pip" in install["run"]
    pull = next(s for s in action["runs"]["steps"] if "docker pull" in s.get("run", ""))
    assert "set -f" in pull["run"]
    audit = next(s for s in action["runs"]["steps"] if s.get("id") == "audit")
    script = audit["run"]
    assert "rm -f -- aethens-report.md" in script
    assert 'audit -- "$AETHENS_PATH"' not in script
    # The path must come after every option, behind --.
    assert 'args+=(-- "$AETHENS_PATH")' in script
    assert script.index("--output aethens-report.md") < script.index('args+=(-- "$AETHENS_PATH")')
    assert script.index('args+=(-- "$AETHENS_PATH")') < script.index('aethens "${args[@]}"')
    assert "head -c 1048576 aethens-report.md" in script


def test_action_audit_step_survives_findings_exit_code() -> None:
    # GitHub runs `shell: bash` with -e; without `set +e` a findings exit (1) would abort the step
    # before the report reaches the job summary and the exit-code output.
    action = _yaml(REPO / "action.yml")
    audit = next(s for s in action["runs"]["steps"] if s.get("id") == "audit")
    script = audit["run"]
    assert script.index("set +e") < script.index('aethens "${args[@]}"')
    assert 'exit "$code"' in script and "GITHUB_STEP_SUMMARY" in script
    assert "AETHENS_JOBS" in script and "AETHENS_CACHE_DIR" in script
    assert "AETHENS_NO_CACHE" in script


def test_release_drafter_never_publishes() -> None:
    path = WORKFLOWS / "release-drafter.yml"
    text = path.read_text()
    assert "pull_request_target" not in text
    wf = _yaml(path)
    on = wf["on"]
    assert "push" in on and "main" in on["push"]["branches"]
    for job in wf["jobs"].values():
        for step in job.get("steps") or []:
            inputs = step.get("with") or {}
            if "publish" in inputs:
                assert inputs["publish"] is False, step


def test_action_has_marketplace_metadata() -> None:
    action = _yaml(REPO / "action.yml")
    assert action["name"] == "Aethens audit"
    assert action.get("author")
    assert action["description"]
    branding = action["branding"]
    assert branding["icon"]
    assert branding["color"]


def test_pyproject_has_release_metadata() -> None:
    import tomllib

    project = tomllib.loads((REPO / "pyproject.toml").read_text())["project"]
    assert project["requires-python"] == ">=3.11"
    classifiers = project["classifiers"]
    assert "Programming Language :: Python :: 3.11" in classifiers
    assert "Programming Language :: Python :: 3.12" in classifiers
    urls = project["urls"]
    assert urls["Homepage"]
    assert urls["Repository"] == "https://github.com/beastrog/aethens"
    assert urls["Issues"].startswith("https://github.com/beastrog/aethens")
    assert urls["Discussions"] == "https://github.com/beastrog/aethens/discussions"
    assert "Changelog" in urls
    for author in project["authors"]:
        assert "email" not in author


def test_sdist_excludes_website() -> None:
    import tomllib

    hatch = tomllib.loads((REPO / "pyproject.toml").read_text())["tool"]["hatch"]
    exclude = hatch["build"]["targets"]["sdist"]["exclude"]
    assert "website" in exclude


def test_package_metadata_and_website_omit_unrelated_company_name() -> None:
    # Public contact is GitHub Discussions. The needle is built from parts so
    # this test file does not match itself.
    needle = ("fo" + "lric").encode()
    paths = [
        REPO / "pyproject.toml",
        REPO / "action.yml",
        REPO / ".github/workflows/release.yml",
    ]
    tracked = subprocess.check_output(
        ["git", "ls-files", "-z", "website"],
        cwd=REPO,
    ).split(b"\0")
    rels = [rel.decode() for rel in tracked if rel]
    assert rels, "expected tracked files under website/"
    paths.extend(REPO / rel for rel in rels)
    seen: set[Path] = set()
    for path in paths:
        if path in seen:
            continue
        seen.add(path)
        data = path.read_bytes().lower()
        assert needle not in data, path.relative_to(REPO).as_posix()
