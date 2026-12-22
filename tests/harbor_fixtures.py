"""Original Harbor task trees for unit tests. No third-party benchmark files."""

from __future__ import annotations

from pathlib import Path

CLEAN_GO = """\
package calc

import "testing"

func TestAdd(t *testing.T) {
	if Add(2, 3) != 5 {
		t.Fatalf("Add(2, 3) = %d, want 5", Add(2, 3))
	}
}
"""

VACUOUS_GO = """\
package calc

import "testing"

func TestAdd(t *testing.T) {
	_ = Add(2, 3)
}
"""

SKIPPED_GO = """\
package calc

import "testing"

func TestAdd(t *testing.T) {
	t.Skip("not ready")
	if Add(2, 3) != 5 {
		t.Fatal("wrong")
	}
}
"""

CLEAN_TS = """\
import { add } from "./add";

test("adds", () => {
  expect(add(2, 3)).toBe(5);
});
"""

VACUOUS_TS = """\
import { add } from "./add";

test("adds", () => {
  add(2, 3);
});
"""

SKIPPED_TS = """\
import { add } from "./add";

test.skip("adds", () => {
  expect(add(2, 3)).toBe(5);
});
"""

CLEAN_JS = """\
const { add } = require("./add");

test("adds", () => {
  expect(add(2, 3)).toBe(5);
});
"""

ALWAYS_TRUE_JS = """\
test("adds", () => {
  expect(true).toBe(true);
});
"""

CLEAN_RS = """\
#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn add_works() {
        assert_eq!(add(2, 3), 5);
    }
}
"""

VACUOUS_RS = """\
#[cfg(test)]
mod tests {
    #[test]
    fn add_works() {
        let _ = add(2, 3);
    }
}
"""

IGNORED_RS = """\
#[cfg(test)]
mod tests {
    #[test]
    #[ignore]
    fn add_works() {
        assert_eq!(add(2, 3), 5);
    }
}
"""

CLEAN_PY = """\
def test_add():
    assert add(2, 3) == 5
"""

CLEAN_TEST_SH = """\
#!/bin/bash
set -uo pipefail
if go test ./...; then
  echo 1 > /logs/verifier/reward.txt
else
  echo 0 > /logs/verifier/reward.txt
fi
"""

SWALLOW_TEST_SH = """\
#!/bin/bash
go test ./... || true
echo 1 > /logs/verifier/reward.txt
exit 0
"""

REWARD_JSON_TEST_SH = """\
#!/bin/bash
# Harbor verifier: grade writes reward.json; the script may still exit 0.
set -uo pipefail
python3 /tests/grader.py prepare || exit $?
python -m pytest tests/ -q --junitxml=/logs/verifier/new.xml
python3 /tests/grader.py grade
echo "reward.json=$(cat /logs/verifier/reward.json 2>/dev/null)"
"""


def write_harbor_task(
    root: Path,
    *,
    language: str,
    test_name: str,
    test_body: str,
    test_sh: str,
    task_id: str = "demo",
    extra_files: dict[str, str] | None = None,
) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / "instruction.md").write_text("Implement add.\n", encoding="utf-8")
    (root / "task.toml").write_text(
        f'[task]\nname = "aethens/{task_id}"\n'
        f'[metadata]\nlanguage = "{language}"\n'
        '[environment]\ndocker_image = "python:3.12-slim"\n'
        "[verifier]\ntimeout_sec = 60\n",
        encoding="utf-8",
    )
    (root / "environment").mkdir(exist_ok=True)
    (root / "environment" / "Dockerfile").write_text("FROM python:3.12-slim\n", encoding="utf-8")
    (root / "solution").mkdir(exist_ok=True)
    (root / "solution" / "solve.sh").write_text("#!/bin/bash\ntrue\n", encoding="utf-8")
    tests = root / "tests"
    tests.mkdir(exist_ok=True)
    (tests / "test.sh").write_text(test_sh, encoding="utf-8")
    dest = tests / test_name
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(test_body, encoding="utf-8")
    if extra_files:
        for rel, text in extra_files.items():
            path = root / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
    return root
