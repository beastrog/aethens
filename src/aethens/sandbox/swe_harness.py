"""SWE-bench verifier harness, copied into an imported task's tests/ and run INSIDE the sandbox.

Usage (the task's verifier): bash tests/swe_verify.sh  ->  python tests/swe_harness.py

It reproduces the official SWE-bench evaluation (swebench 5.0.2, run_evaluation.py and the
instance's eval_script) under Aethens' sandbox, which is read-only, non-root and offline:

1. copy the image's /testbed (including .git) into the disposable work directory, because the
   root filesystem is read-only;
2. if ``tests/swe_test.patch`` is present and the eval script does not already apply that patch
   (SWE-bench-Live keeps ``test_patch`` separate from ``test_cmds``), apply it with the same
   fallbacks as the official harness, then commit that tree in the disposable copy so a later
   ``git checkout -- .`` during solution-patch fallbacks cannot drop the test patch;
3. if the work directory holds ``solution.patch`` (the gold overlay or a candidate), apply it with
   the same fallbacks as the official harness (git apply, --3way, --reject, patch --fuzz=5);
4. run the instance's official eval script with three mechanical changes, each printed in the log:
   ``/testbed`` -> the copy, ``pip install -e .`` lines -> skipped (site-packages is read-only; the
   copy and ``copy/src`` go first on PYTHONPATH, then the editable-install paths found in the env),
   and the ``locale-gen`` line -> skipped (needs root; the images already ship en_US.UTF-8);
   the test command's exit code is recorded after the end marker, as swebench 5.0.2 does;
5. grade the log with swebench's own parser and rules (vendored in swebench_grading.py):
   resolved means every FAIL_TO_PASS test passes and every PASS_TO_PASS test is maintained.

Exit code 0 = resolved, 1 = not resolved (the summary on stderr names the failing tests).
"""

from __future__ import annotations

import glob
import importlib
import json
import os
import re
import shutil
import subprocess
import sys
from typing import Any

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

g: Any = importlib.import_module("swebench_grading")  # vendored next to this file

TESTBED = "/testbed"
APPLY_CMDS = (
    ["git", "apply", "--verbose"],
    ["git", "apply", "--verbose", "--3way"],
    ["git", "apply", "--verbose", "--reject"],
    ["patch", "--batch", "--forward", "--fuzz=5", "-p1", "-i"],
)
_HEREDOC = re.compile(r"<<-?\s*'?\"?(\w+)'?\"?")


_SITE_PACKAGES = (
    "/opt/miniconda3/envs/testbed/lib/python*/site-packages",
    "/opt/miniconda3/lib/python*/site-packages",
    "/usr/local/lib/python*/site-packages",
    "/usr/lib/python*/site-packages",
    "/usr/lib/python3/dist-packages",
)


def editable_paths(copy: str) -> list[str]:
    """Paths under /testbed that the env's editable installs point at, mapped to the copy."""
    found: list[str] = []
    patterns = ("*.egg-link", "*.pth", "__editable__*finder.py")
    site_packages: list[str] = []
    for pattern in _SITE_PACKAGES:
        site_packages.extend(glob.glob(pattern))
    for sp in site_packages:
        for pat in patterns:
            for f in glob.glob(os.path.join(sp, pat)):
                try:
                    with open(f, encoding="utf-8", errors="replace") as fh:
                        text = fh.read()
                except OSError:
                    continue
                for m in re.findall(r"/testbed[^\s'\"]*", text):
                    p = m.rstrip("/")
                    if f.endswith("finder.py"):
                        p = os.path.dirname(p)
                    if p not in found:
                        found.append(p)
    out = [copy + p[len(TESTBED) :] for p in found if p == TESTBED or p.startswith(TESTBED + "/")]
    if copy not in out:
        out.append(copy)
    return out


def pythonpath_entries(copy: str) -> list[str]:
    """Import paths for the patched copy. The copy (and ``src/``) precede shadowed base dirs."""
    out: list[str] = [copy]
    src = os.path.join(copy, "src")
    if os.path.isdir(src):
        out.append(src)
    for path in editable_paths(copy):
        if path not in out:
            out.append(path)
    return out


def transform(script: str, copy: str) -> tuple[str, list[str]]:
    """The official eval script adapted to the sandbox. Returns (script, notes)."""
    notes: list[str] = []
    out: list[str] = []
    end_word = None
    for line in script.splitlines():
        if end_word is not None:
            out.append(line)
            if line.strip() == end_word:
                end_word = None
            continue
        m = _HEREDOC.search(line)
        stripped = line.strip()
        if re.match(r"^(python -m )?pip install (-e|--editable) \.?", stripped):
            notes.append("skipped editable reinstall: " + stripped)
            out.append(
                ": 'aethens: skipped (read-only sandbox): {}'".format(stripped.replace("'", ""))
            )
            continue
        if "locale-gen" in stripped:
            notes.append("skipped locale generation: " + stripped)
            out.append(": 'aethens: skipped locale-gen (needs root)'")
            continue
        new = line.replace(TESTBED, copy)
        if g.END_TEST_OUTPUT in new:
            out.append(f"{g.TEST_EXIT_CODE_VAR}=$?")
            out.append(new)
            out.append(f'echo "{g.TEST_EXIT_CODE}: ${g.TEST_EXIT_CODE_VAR}"')
        else:
            out.append(new)
        if m:
            end_word = m.group(1)
    return "\n".join(out) + "\n", notes


def apply_patch(copy: str, patch: str) -> tuple[bool, str]:
    log = []
    for cmd in APPLY_CMDS:
        r = subprocess.run(
            [*cmd, patch], cwd=copy, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, check=False
        )
        log.append("$ {}\n{}".format(" ".join(cmd), r.stdout.decode("utf-8", "replace")))
        if r.returncode == 0:
            return True, "\n".join(log)
        subprocess.run(
            ["git", "checkout", "--", "."],
            cwd=copy,
            check=False,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
    return False, "\n".join(log)


def commit_copy(copy: str, message: str) -> tuple[bool, str]:
    """Record the current tree as HEAD in the disposable copy.

    ``apply_patch`` resets tracked files to HEAD after a failed attempt. Committing the
    test patch first keeps that reset from dropping it when the solution patch needs a
    fallback apply method.
    """
    add = subprocess.run(
        ["git", "add", "-A"],
        cwd=copy,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    commit = subprocess.run(
        [
            "git",
            "-c",
            "user.name=aethens",
            "-c",
            "user.email=aethens@localhost",
            "commit",
            "--no-gpg-sign",
            "-m",
            message,
        ],
        cwd=copy,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    log = (add.stdout + commit.stdout).decode("utf-8", "replace")
    return add.returncode == 0 and commit.returncode == 0, log


def grade(content: str, spec: dict[str, Any]) -> tuple[bool, dict[str, object]]:
    """swebench 5.0.2 get_logs_eval + get_eval_tests_report + get_resolution_status (FULL only)."""
    parser = g.PARSER_REGISTRY[str(spec["log_parser"])]
    bad = [
        c
        for c in (g.APPLY_PATCH_FAIL, g.RESET_FAILED, g.TESTS_ERROR, g.TESTS_TIMEOUT)
        if c in content
    ]
    if bad:
        return False, {"invalid": f"log contains {bad}"}
    if not (g.START_TEST_OUTPUT in content and g.END_TEST_OUTPUT in content):
        return False, {"invalid": "test output markers missing"}
    sliced = content.split(g.START_TEST_OUTPUT)[1].split(g.END_TEST_OUTPUT)[0]
    sm = parser(sliced, None)
    if not sm:
        sm = parser(content, None)
    if not sm and not g.SUITE_RAN.search(content):
        return False, {"invalid": "no parsed results and no sign the suite ran"}
    code = g.parse_test_exit_code(content)
    if (
        code not in (None, 0)
        and sm
        and not any(s in (g.TestStatus.FAILED.value, g.TestStatus.ERROR.value) for s in sm.values())
    ):
        return False, {"invalid": f"test command exited {code} but the log shows no failure"}
    f2p_fail = [
        t for t in spec["FAIL_TO_PASS"] if not g.test_passed(t, sm) and g.test_failed(t, sm)
    ]
    f2p_ok = [t for t in spec["FAIL_TO_PASS"] if g.test_passed(t, sm)]
    p2p_fail = [
        t for t in spec["PASS_TO_PASS"] if not g.test_maintained(t, sm) and g.test_failed(t, sm)
    ]
    p2p_ok = [t for t in spec["PASS_TO_PASS"] if g.test_maintained(t, sm)]
    f2p_rate = 1.0 if not (f2p_ok or f2p_fail) else len(f2p_ok) / (len(f2p_ok) + len(f2p_fail))
    p2p_rate = 1.0 if not (p2p_ok or p2p_fail) else len(p2p_ok) / (len(p2p_ok) + len(p2p_fail))
    detail: dict[str, object] = {
        "F2P_failed": f2p_fail,
        "P2P_failed": p2p_fail,
        "F2P_passed": len(f2p_ok),
        "P2P_passed": len(p2p_ok),
        "test_exit_code": code,
        "parsed_tests": len(sm),
    }
    return f2p_rate == 1 and p2p_rate == 1, detail


def main() -> int:
    work = os.getcwd()
    with open(os.path.join(HERE, "swe_spec.json"), encoding="utf-8") as fh:
        spec = json.load(fh)
    copy = os.path.join(work, ".swe_testbed")
    shutil.copytree(TESTBED, copy, symlinks=True)
    with open(os.path.join(HERE, "swe_eval.sh"), encoding="utf-8") as fh:
        eval_script = fh.read()
    test_patch_path = os.path.join(HERE, "swe_test.patch")
    if os.path.exists(test_patch_path) and os.path.getsize(test_patch_path) > 0:
        with open(test_patch_path, encoding="utf-8") as fh:
            test_patch = fh.read()
        # Official SWE-bench eval scripts already embed and apply test_patch. SWE-bench-Live
        # keeps it as a separate field, so apply it here unless the script already contains it.
        if test_patch.strip() and test_patch not in eval_script:
            ok, log = apply_patch(copy, test_patch_path)
            sys.stdout.write(log + "\n")
            if not ok:
                sys.stderr.write(
                    f"aethens-swe: {g.APPLY_PATCH_FAIL}: swe_test.patch did not apply\n"
                )
                return 1
            committed, commit_log = commit_copy(copy, "aethens: apply swe_test.patch")
            sys.stdout.write(commit_log + "\n")
            if not committed:
                sys.stderr.write(
                    "aethens-swe: could not commit swe_test.patch in the disposable copy\n"
                )
                return 1
    patch = os.path.join(work, "solution.patch")
    if os.path.exists(patch) and os.path.getsize(patch) > 0:
        ok, log = apply_patch(copy, patch)
        sys.stdout.write(log + "\n")
        if not ok:
            sys.stderr.write(f"aethens-swe: {g.APPLY_PATCH_FAIL}: solution.patch did not apply\n")
            return 1
    script, notes = transform(eval_script, copy)
    for n in notes:
        sys.stdout.write(f"aethens-swe: {n}\n")
    script_path = os.path.join(work, ".swe_eval_sandbox.sh")
    with open(script_path, "w", encoding="utf-8") as fh:
        fh.write(script)
    env = dict(os.environ)
    env["PYTHONPATH"] = os.pathsep.join(
        pythonpath_entries(copy) + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])
    )
    r = subprocess.run(
        ["bash", script_path],
        cwd=copy,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    content = r.stdout.decode("utf-8", "replace")
    sys.stdout.write(content)
    resolved, detail = grade(content, spec)
    sys.stderr.write(
        "aethens-swe: {} resolved={} {}\n".format(
            spec["instance_id"], resolved, json.dumps(detail, sort_keys=True)
        )
    )
    return 0 if resolved else 1


if __name__ == "__main__":
    sys.exit(main())
