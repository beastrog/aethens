"""Harbor grades ``reward.txt`` / ``reward.json``, not the verifier process exit code."""

from __future__ import annotations

import json
import re
from pathlib import Path

from aethens.models import Task
from aethens.runner import RunResult

_REWARD_JSON = re.compile(r"reward\.json\s*=\s*(?=\{)")
_REWARD_KEY = re.compile(r"\"reward\"\s*:\s*(-?[0-9]+(?:\.[0-9]+)?)")
_REWARD_TXT = re.compile(r"reward\.txt\s*=\s*(-?[0-9]+(?:\.[0-9]+)?)")
_REWARD_FILE = re.compile(r"reward\.(json|txt)")


def harbor_reward_graded(task: Task) -> bool:
    """True when the verifier runs a Harbor ``tests/test.sh`` that writes a reward file.

    Tasks converted from Terminal-Bench 2 keep that script next to the tests, but their verifier
    runs pytest itself and reports with its exit code.
    """
    if not any("test.sh" in arg for arg in task.verifier):
        return False
    script = task.root / "tests" / "test.sh"
    if not script.is_file():
        script = task.root / task.tests / "test.sh"
    if not script.is_file():
        return False
    try:
        text = script.read_text(encoding="utf-8")
    except (OSError, UnicodeError):
        return False
    return bool(_REWARD_FILE.search(text))


def _reward_in(text: str) -> float | None:
    """``reward`` of the JSON object at the start of ``text``. More output may follow it."""
    try:
        data, _end = json.JSONDecoder().raw_decode(text)
        return float(data["reward"]) if isinstance(data, dict) and "reward" in data else None
    except (ValueError, TypeError, OverflowError, RecursionError):
        return None


def harbor_reward_from_output(text: str) -> float | None:
    """Parse a Harbor reward from verifier stdout/stderr, if present. Never raises: the text comes
    from the audited task."""
    match = _REWARD_JSON.search(text)
    reward = None if match is None else _reward_in(text[match.end() :])
    if reward is not None:
        return reward
    number = _REWARD_KEY.search(text)
    if number:
        return float(number.group(1))
    match_txt = _REWARD_TXT.search(text)
    if match_txt:
        return float(match_txt.group(1))
    stripped = text.strip()
    if stripped in {"0", "1"}:
        return float(stripped)
    return None


def printed_reward(task: Task, result: RunResult) -> float | None:
    """The reward ``test.sh`` printed in this run. None without one, and for every other task."""
    if not harbor_reward_graded(task):
        return None
    return harbor_reward_from_output(f"{result.stdout_tail}\n{result.stderr_tail}")


def run_passed(task: Task, result: RunResult, *, expect_reward: bool = False) -> bool:
    """Pass/fail for one verifier run.

    Non-Harbor tasks keep exit-code semantics. Harbor tasks that write a reward
    file pass only when that reward is greater than 0. Exit code 0 with reward 0
    is a failure: a Harbor ``test.sh`` exits 0 after grading a nop solution, and
    a ``sitecustomize.py`` hook can force a Python exit 0 without changing
    ``reward.json``.

    The reward file itself stays in the container, so only a printed reward counts. Without one the
    exit code decides, unless ``expect_reward`` says that this verifier prints it: then the grader
    did not get that far.
    """
    if result.timed_out:
        return False
    reward = printed_reward(task, result)
    if reward is not None:
        return reward > 0
    return result.passed and not expect_reward


def read_reward_file(directory: Path) -> float | None:
    """Read reward.json (preferred) or reward.txt from a directory, if present."""
    json_path = directory / "reward.json"
    txt_path = directory / "reward.txt"
    if json_path.is_file():
        try:
            return _reward_in(json_path.read_text(encoding="utf-8").strip())
        except (OSError, UnicodeError):
            return None
    if txt_path.is_file():
        try:
            return float(txt_path.read_text(encoding="utf-8").strip())
        except (OSError, UnicodeError, ValueError):
            return None
    return None
