"""Does the verdict of a verifier script depend on its tests? (C008, tests/test.sh)

Every script here was written for this suite. A sound script must be silent and a broken one must be
reported, and both lists hold the idioms that a line-by-line search gets wrong.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from aethens.harbor.shell import scan_test_sh
from aethens.harbor.shell_syntax import ShellSyntaxError, parse_script

R = "/logs/verifier/reward.txt"
GRADE = f"if [ $? -eq 0 ]; then echo 1 > {R}; else echo 0 > {R}; fi\n"
BASH = "#!/bin/bash\n"

SOUND = {
    "status checked": f"{BASH}pytest /tests\n{GRADE}",
    "exit 0 after grading": f"{BASH}pytest /tests\n{GRADE}exit 0\n",
    "clean-up || true": f"{BASH}pkill server || true\npytest /tests\n{GRADE}kill $PID || true\n",
    "|| true in a comment": f"{BASH}# never add || true\npytest /tests  # not `|| true`\n{GRADE}",
    "set +e, then graded": (
        f"{BASH}set +e\npytest /tests\nrc=$?\nset -e\n"
        f"if [ $rc -eq 0 ]; then echo 1 > {R}; else echo 0 > {R}; fi\nexit 0\n"
    ),
    "set -e, reward last": f"{BASH}set -euo pipefail\necho 0 > {R}\npytest /tests\necho 1 > {R}\n",
    "set -e from the shebang": f"#!/bin/bash -e\necho 0 > {R}\npytest /tests\necho 1 > {R}\n",
    "&& and ||": f"{BASH}pytest /tests && echo 1 > {R} || echo 0 > {R}\n",
    "tee with pipefail": f"{BASH}set -o pipefail\npytest /tests | tee /tmp/log\n{GRADE}",
    "tee with PIPESTATUS": (
        f"{BASH}pytest /tests | tee /tmp/log\n"
        f"if [ ${{PIPESTATUS[0]}} -eq 0 ]; then echo 1 > {R}; else echo 0 > {R}; fi\n"
    ),
    "a grader owns the reward": (
        f"{BASH}pytest /tests --junitxml=/tmp/o.xml || true\n"
        f"python3 /tests/grader.py /tmp/o.xml > {R}\nexit 0\n"
    ),
    "the grader is given the path": (
        f"{BASH}pytest /tests || true\npython3 /tests/grade.py --out {R}\nexit 0\n"
    ),
    "the grader gets it from the environment": (
        f"{BASH}export REWARD_FILE={R}\npytest /tests || true\npython3 /tests/grade.py\nexit 0\n"
    ),
    "exit code only": f"{BASH}cd /app\ngo test ./...\n",
    "last status passed on": f"{BASH}go test ./...\nrc=$?\necho done\nexit $rc\n",
    "if command": f"{BASH}if go test ./...; then echo 1 > {R}; else echo 0 > {R}; fi\n",
    "if not command, exit": f"{BASH}if ! pytest; then echo 0 > {R}; exit 0; fi\necho 1 > {R}\n",
    "|| exit": f"{BASH}echo 0 > {R}\npytest /tests || exit 1\necho 1 > {R}\n",
    "|| { ...; exit; }": f"{BASH}pytest /tests || {{ echo 0 > {R}; exit 1; }}\necho 1 > {R}\n",
    "|| variable": (
        f"{BASH}ok=1\npytest a || ok=0\npytest b || ok=0\n"
        f"if [ $ok -eq 1 ]; then echo 1 > {R}; else echo 0 > {R}; fi\n"
    ),
    "counted in a loop": (
        f"{BASH}failed=0\nfor t in a b; do\n  pytest $t || failed=$((failed+1))\ndone\n"
        f'if [ "$failed" -eq 0 ]; then echo 1 > {R}; else echo 0 > {R}; fi\n'
    ),
    "counted with ((n++))": (
        f"{BASH}failed=0\nif ! pytest a; then ((failed++)); fi\n"
        f"if [ $failed -eq 0 ]; then echo 1 > {R}; else echo 0 > {R}; fi\n"
    ),
    "variable reward": f"{BASH}reward=1\npytest /tests || reward=0\necho $reward > {R}\n",
    "guard, then graded": f"{BASH}if [ ! -f out ]; then echo 0 > {R}; exit 0; fi\npytest\n{GRADE}",
    "output searched": f"{BASH}pytest > log || true\nif grep -q failed log; then echo 0 > {R}; "
    f"else echo 1 > {R}; fi\n",
    "function with return": (
        f"{BASH}check() {{\n  pytest /tests || return 1\n  echo 1 > {R}\n}}\necho 0 > {R}\ncheck\n"
    ),
    "function that writes": (
        f'{BASH}reward() {{ echo "$1" > {R}; }}\nif pytest; then reward 1; else reward 0; fi\n'
    ),
    "status of a branch": (
        f"{BASH}if [ -d a ]; then pytest a; else pytest b; fi\nif [ $? -ne 0 ]; then exit 1; fi\n"
        f"echo 1 > {R}\n"
    ),
    "$? in elif": (
        f"{BASH}if pytest; then echo 1 > {R}; elif [ $? -ne 0 ]; then echo 0 > {R}; exit 1; fi\n"
        f"grep -q 1 {R} || exit 1\necho 1 > {R}\n"
    ),
    "reward 0 kept by an early exit": (
        f"{BASH}echo 1 > {R}\npytest a || {{ echo 0 > {R}; exit 0; }}\necho 1 > {R}\n"
    ),
    "reward 0 kept by an early return": (
        f"{BASH}echo 1 > {R}\ncheck() {{ pytest || {{ echo 0 > {R}; return; }}; }}\ncheck\n"
    ),
    "written only on failure": (
        f"{BASH}pytest || echo 0 > {R}\nif [ ! -f {R} ]; then echo 1 > {R}; fi\n"
    ),
    "written only on success": (
        f"{BASH}pytest && echo 1 > {R}\nif [ ! -f {R} ]; then exit 1; fi\npytest\necho 1 > {R}\n"
    ),
    "option set in a loop": (
        f"{BASH}for t in a b; do\n  if pytest $t | tee log; then set -o pipefail; else exit 1; fi\n"
        f"done\necho 1 > {R}\n"
    ),
    "a subshell that set -e ends early": (
        f"{BASH}set -e\n(\n  cd /app\n  pytest /tests\n  echo done\n)\necho 1 > {R}\n"
    ),
    "a subshell that exits early": (f"{BASH}(\n  pytest /tests || exit 1\n  echo done\n)\n{GRADE}"),
    "a function that returns early": (
        f"{BASH}set -e\ncheck() {{\n  pytest /tests || return 1\n  echo done\n}}\ncheck\n"
        f"echo 1 > {R}\n"
    ),
    "a script that set -e ends early": (
        f"{BASH}set -e\nbash -ec 'pytest /tests; echo done'\necho 1 > {R}\n"
    ),
    "error trap set in a loop": (
        f"{BASH}for t in a b; do\n  pytest $t\n  trap 'exit 1' ERR\ndone\necho 1 > {R}\n"
    ),
    "exit trap": f"{BASH}trap 'test -f {R} || echo 0 > {R}' EXIT\npytest /tests\n{GRADE}",
    "exit trap that grades": (
        f"{BASH}finish() {{ if [ $? -eq 0 ]; then echo 1 > {R}; else echo 0 > {R}; fi; }}\n"
        "trap finish EXIT\npytest /tests\n"
    ),
    "err trap": f"{BASH}trap 'echo 0 > {R}; exit 1' ERR\npytest /tests\necho 1 > {R}\n",
    "json by a here-document": (
        f"{BASH}pytest /tests\nrc=$?\ncat > /logs/verifier/reward.json <<EOF\n"
        '{"reward": $((rc == 0))}\nEOF\n'
    ),
    "wait for the test": f"{BASH}pytest /tests &\nwait $!\n{GRADE}",
    "SWE-style log": f"{BASH}echo '>>>>> Start Test Output'\npytest || true\nexit 0\n",
}

BROKEN = {
    "|| true": f"{BASH}pytest /tests || true\necho 1 > {R}\n",
    "||true": f"{BASH}pytest /tests ||true\necho 1 > {R}\n",
    "|| :": f"{BASH}pytest /tests || :\necho 1 > {R}\n",
    "|| /bin/true": f"{BASH}pytest /tests || /bin/true\necho 1 > {R}\n",
    "|| echo": f"{BASH}pytest /tests || echo 'some failed'\necho 1 > {R}\n",
    "|| true over two lines": f"{BASH}pytest /tests \\\n  || true\necho 1 > {R}\n",
    "status never read": f"{BASH}pytest /tests\necho 1 > {R}\n",
    "set -e switched off": f"{BASH}set -e\nset +e\npytest /tests\necho 1 > {R}\n",
    "set -e and || true": f"{BASH}set -e\npytest /tests || true\necho 1 > {R}\n",
    "set -e does not see &&": f"{BASH}set -e\npytest /tests && echo ok\necho 1 > {R}\n",
    "set -e does not see a pipe": f"{BASH}set -e\npytest /tests | tee log\necho 1 > {R}\n",
    "path in a variable": f'{BASH}R={R}\npytest /tests\necho "1" > "$R"\n',
    "json": f"{BASH}pytest\necho '{{\"reward\": 1}}' > /logs/verifier/reward.json\n",
    "json by a here-document": (
        f"{BASH}pytest\ncat > /logs/verifier/reward.json <<'EOF'\n{{\"reward\": 1.0}}\nEOF\n"
    ),
    "printf and tee": f"{BASH}pytest /tests\nprintf 1.0 | tee {R}\n",
    "tee hides the status": f"{BASH}pytest /tests | tee /tmp/log\n{GRADE}",
    "tee inside if": f"{BASH}if pytest | tee log; then echo 1 > {R}; else echo 0 > {R}; fi\n",
    "status of tee kept": f"{BASH}pytest | tee log\nrc=$?\nif [ $rc = 0 ]; then echo 1 > {R}; fi\n",
    "status of echo": f"{BASH}pytest /tests\necho done\n{GRADE}",
    "both branches pass": f"{BASH}if pytest; then echo 1 > {R}; else echo 1 > {R}; fi\n",
    "return code of a function dropped": (
        f"{BASH}check() {{ pytest /tests || return 1; }}\ncheck\necho 1 > {R}\n"
    ),
    "in a subshell": f"{BASH}(cd /app && pytest /tests)\necho 1 > {R}\n",
    "in a subshell that returns 0 early": (
        f"{BASH}set -e\n(\n  pytest /tests || exit 0\n  echo done\n)\necho 1 > {R}\n"
    ),
    "in a function that returns 0 early": (
        f"{BASH}set -e\ncheck() {{ pytest /tests || return 0; echo done; }}\ncheck\necho 1 > {R}\n"
    ),
    "in a loop": f"{BASH}for t in a b; do pytest $t; done\necho 1 > {R}\n",
    "guard before, result ignored": f"{BASH}cd /app || exit 1\npytest /tests\necho 1 > {R}\n",
    "exit trap that always passes": f"{BASH}trap 'echo 1 > {R}' EXIT\npytest /tests\n",
    "bash -c": f"{BASH}bash -c 'pytest /tests || true'\necho 1 > {R}\n",
    "unknown command ignored": f"{BASH}python3 /tests/verify.py\necho 1 > {R}\n",
    "pass before and after": f"{BASH}echo 1 > {R}\npytest a || exit 1\necho 1 > {R}\n",
    "exit code only, || true": f"{BASH}go test ./... || true\n",
    "exit code only, exit 0": f"{BASH}go test ./...\nexit 0\n",
}


# Stand in for every test runner, and for a grader that prints the reward or writes it where told.
RUNNER = """#!/bin/sh
[ "$TEST_STATUS" = 0 ] && echo "1 passed" || echo "1 failed"
exit "$TEST_STATUS"
"""
GRADER = """#!/bin/sh
reward=$((1 - TEST_STATUS))
out="$REWARD_FILE"
while [ $# -gt 0 ]; do [ "$1" = --out ] && out="$2"; shift; done
[ -z "$out" ] || echo "$reward" > "$out"
echo "$reward"
exit "$TEST_STATUS"
"""


def _passes(script: str, tmp_path: Path, status: int) -> bool:
    """Run ``script`` in real bash with stubs only. Reward 1, or exit code 0 without a reward."""
    here = tmp_path / str(status)
    logs, tools = here / "logs", here / "bin"
    logs.mkdir(parents=True)
    tools.mkdir()
    for name in ("pytest", "go", "python3", "pkill"):
        (tools / name).write_text(GRADER if name == "python3" else RUNNER)
        (tools / name).chmod(0o755)
    for path, real in (("/tmp/", f"{here}/"), ("/logs/verifier", logs), ("/app", here)):
        script = script.replace(path, str(real))
    (here / "test.sh").write_text(script)
    (here / "out").write_text("the solution's output\n")
    env = {"PATH": f"{tools}:/usr/bin:/bin", "TEST_STATUS": str(status)}
    done = subprocess.run(
        ["bash", *(["-e"] if "bash -e" in script else []), str(here / "test.sh")],
        cwd=here,
        env=env,
        capture_output=True,
        timeout=30,
    )
    for name in ("reward.json", "reward.txt"):
        if (logs / name).exists():
            return "1" in (logs / name).read_text()
    return done.returncode == 0


@pytest.mark.parametrize("name", [n for n in SOUND if n != "SWE-style log"])
def test_bash_agrees_that_the_script_is_sound(name: str, tmp_path: Path) -> None:
    assert _passes(SOUND[name], tmp_path, 0)
    assert not _passes(SOUND[name], tmp_path, 1)


@pytest.mark.parametrize("name", BROKEN)
def test_bash_agrees_that_the_script_is_broken(name: str, tmp_path: Path) -> None:
    assert _passes(BROKEN[name], tmp_path, 0)
    assert _passes(BROKEN[name], tmp_path, 1)


@pytest.mark.parametrize("script", SOUND.values(), ids=SOUND)
def test_a_sound_script_is_silent(script: str) -> None:
    assert scan_test_sh(script) == []


@pytest.mark.parametrize("script", BROKEN.values(), ids=BROKEN)
def test_a_script_that_cannot_report_a_failure_is_an_error(script: str) -> None:
    hits = scan_test_sh(script)
    assert [kind for kind, _detail in hits] == ["swallowed-failure"]


@pytest.mark.parametrize(
    "script",
    [
        f"{BASH}# pytest runs elsewhere\necho 1 > {R}\n",
        f"{BASH}pip install pytest\nwhich pytest\necho 1 > {R}\n",
        f"{BASH}echo 'pytest /tests'\n{GRADE}",
    ],
)
def test_success_without_any_test_run(script: str) -> None:
    assert [kind for kind, _detail in scan_test_sh(script)] == ["reward-without-tests"]


def test_the_detail_names_what_lost_the_result() -> None:
    [(_kind, detail)] = scan_test_sh(BROKEN["tee hides the status"])
    assert "`pytest /tests | tee /tmp/log`, a pipeline without pipefail" in detail
    [(_kind, detail)] = scan_test_sh(BROKEN["status never read"])
    assert "the result of `pytest /tests` is never checked" in detail


def test_another_script_of_the_verifier_is_followed() -> None:
    helper = f"pytest /tests || true\necho 1 > {R}\n"
    for call in ("bash /tests/run.sh", '"$(dirname "$0")/run.sh"', ". /tests/run.sh"):
        hits = scan_test_sh(BASH + call + "\n", scripts={"run.sh": helper})
        assert [kind for kind, _detail in hits] == ["swallowed-failure"], call
    sound = f"set -e\npytest /tests\necho 1 > {R}\n"
    assert scan_test_sh(f"{BASH}bash /tests/run.sh\n", scripts={"run.sh": sound}) == []


def test_a_reward_that_another_file_may_write_is_not_judged() -> None:
    script = f"{BASH}echo 1 > {R}\npython3 /tests/grade.py\n"
    assert scan_test_sh(script)  # nothing else mentions the reward: it stays 1
    assert scan_test_sh(script, elsewhere=frozenset({"reward.txt"})) == []


@pytest.mark.parametrize(
    "script",
    [
        f'{BASH}eval "$CMD"\necho 1 > {R}\n',
        f"{BASH}source /tests/lib.sh\nrun_all\necho 1 > {R}\n",
        "#!/usr/bin/env python3\nprint(1)\n",
        f"{BASH}echo 'unterminated\necho 1 > {R}\n",
        f"{BASH}if pytest; then echo 1 > {R}\n",
        f"{BASH}f() {{ f; }}\nf\n",
    ],
)
def test_a_script_that_cannot_be_followed_is_not_called_clean(script: str) -> None:
    with pytest.raises(ShellSyntaxError):
        scan_test_sh(script)


def test_an_empty_script_is_an_error() -> None:
    assert scan_test_sh(" \n") == [("missing-test-sh", "tests/test.sh is empty")]


@pytest.mark.parametrize(
    "script",
    [
        'x=$(python3 - <<\'PY\'\nprint("it\'s )")\nPY\n)\necho "$x"\n',
        'cat <<A <<B\n1)\nA\n\'2\nB\necho $((1 << 2)) ${x:-"a b"} "it\'s ${y%\'}"\n',
        "case $1 in\n  a|b) echo 1 ;;\n  *) exit 1 ;;\nesac\nx=(a 'b c' d)\n",
        "[[ $x =~ ^(a|b)$ && -f y ]] && f\n",
        "f() ( cd /tmp && ls )\nfunction g { f; }\nfor ((i=0; i<3; i++)); do g; done 2>&1 | tee x",
        'a() { b; }; while read -r l; do echo "$l" # it\'s )\ndone < <(ls) > out &\n',
    ],
)
def test_shell_syntax_that_real_scripts_use_is_parsed(script: str) -> None:
    assert parse_script(script).statements
