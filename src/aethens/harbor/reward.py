"""Harbor grades ``reward.txt`` / ``reward.json``, not the verifier process exit code."""

from __future__ import annotations

import json
import re
from pathlib import Path

from aethens.models import Task
from aethens.runner import RunResult

_REWARD_JSON = re.compile(
    r"reward\.json\s*=\s*(\{.*\})|\"reward\"\s*:\s*(-?[0-9]+(?:\.[0-9]+)?)",
    re.DOTALL,
)
_REWARD_TXT = re.compile(r"reward\.txt\s*=\s*(-?[0-9]+(?:\.[0-9]+)?)")
_REWARD_FILE = re.compile(r"reward\.(json|txt)")


def harbor_reward_graded(task: Task) -> bool:
    """True when this task's Harbor ``tests/test.sh`` writes a reward file."""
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


def harbor_reward_from_output(text: str) -> float | None:
    """Parse a Harbor reward from verifier stdout/stderr, if present."""
    match = _REWARD_JSON.search(text)
    if match:
        blob, number = match.group(1), match.group(2)
        if blob:
            try:
                data = json.loads(blob)
            except json.JSONDecodeError:
                data = None
            if isinstance(data, dict) and "reward" in data:
                try:
                    return float(data["reward"])
                except (TypeError, ValueError):
                    return None
        if number is not None:
            return float(number)
    match_txt = _REWARD_TXT.search(text)
    if match_txt:
        return float(match_txt.group(1))
    stripped = text.strip()
    if stripped in {"0", "1"}:
        return float(stripped)
    return None


def run_passed(task: Task, result: RunResult) -> bool:
    """Pass/fail for one verifier run.

    Non-Harbor tasks keep exit-code semantics. Harbor tasks that write a reward
    file pass only when that reward is greater than 0. Exit code 0 with reward 0
    is a failure: DeepSWE ``test.sh`` exits 0 after grading a nop solution, and
    a ``sitecustomize.py`` hook can force a Python exit 0 without changing
    ``reward.json``.
    """
    if result.timed_out:
        return False
    if not harbor_reward_graded(task):
        return result.passed
    blob = f"{result.stdout_tail}\n{result.stderr_tail}"
    reward = harbor_reward_from_output(blob)
    if reward is None:
        return False
    return reward > 0


def read_reward_file(directory: Path) -> float | None:
    """Read reward.json (preferred) or reward.txt from a directory, if present."""
    json_path = directory / "reward.json"
    txt_path = directory / "reward.txt"
    if json_path.is_file():
        try:
            data = json.loads(json_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError):
            return None
        if isinstance(data, dict) and "reward" in data:
            try:
                return float(data["reward"])
            except (TypeError, ValueError):
                return None
        return None
    if txt_path.is_file():
        try:
            return float(txt_path.read_text(encoding="utf-8").strip())
        except (OSError, UnicodeError, ValueError):
            return None
    return None
