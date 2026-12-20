"""Public ledger entries, disclosure gate, and site links (ROADMAP L1)."""

from __future__ import annotations

import importlib.util
import json
import re
import shutil
from datetime import date
from pathlib import Path
from types import ModuleType

import pytest

REPO = Path(__file__).resolve().parent.parent
LEDGER_DIR = REPO / "website" / "data" / "ledger"
LEDGER_SRC = REPO / "website" / "data" / "ledger-src"
SCRIPT = REPO / "website" / "scripts" / "ledger.py"
PAGE = REPO / "website" / "src" / "pages" / "ledger.astro"
HEADER = REPO / "website" / "src" / "components" / "Header.astro"
FINDINGS = REPO / "website" / "src" / "pages" / "findings.astro"
README = REPO / "README.md"
REPRODUCE = REPO / "docs" / "reproduce-findings.md"

TB2_ISSUE = "https://github.com/harbor-framework/terminal-bench-2/issues/107"
SWE_ISSUE = "https://github.com/SWE-bench/SWE-bench/issues/733"
TB2_COMMIT = "2fd12b88aafdd04a52c298e3940bcb189f9766d6"
SWE_COMMIT = "78f471bf655a3137b2e8a75af1501690ec009ec3"
PRIVATE_MARKERS = ("39/40", "73%", "F01", "F10")

REQUIRED_FIELDS = (
    "benchmark",
    "version_or_commit",
    "audit_date",
    "tasks_audited",
    "findings",
    "disclosure",
    "verification",
    "tool_version",
    "known_misses",
    "reproduce",
)


def _load_ledger() -> ModuleType:
    spec = importlib.util.spec_from_file_location("aethens_ledger", SCRIPT)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def _entries() -> list[dict[str, object]]:
    paths = sorted(LEDGER_DIR.glob("*.json"))
    assert paths, f"no ledger JSON in {LEDGER_DIR}"
    loaded: list[dict[str, object]] = []
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        assert isinstance(data, dict)
        loaded.append(data)
    return loaded


def test_ledger_script_and_page_exist() -> None:
    assert SCRIPT.is_file()
    assert PAGE.is_file()
    assert LEDGER_SRC.is_dir()
    assert (LEDGER_DIR / "terminal-bench-2-issue-107.json").is_file()
    assert (LEDGER_DIR / "swe-bench-issue-733.json").is_file()
    assert (LEDGER_DIR / "deepswe-audit.json").is_file()
    assert (LEDGER_DIR / "swebench-verified-django-10097.json").is_file()
    assert (LEDGER_DIR / "evalplus-mbppplus.json").is_file()
    assert (LEDGER_DIR / "evalplus-humanevalplus.json").is_file()


def test_committed_json_matches_generator_output(tmp_path: Path) -> None:
    ledger = _load_ledger()
    out = tmp_path / "ledger"
    ledger.generate(src_dir=LEDGER_SRC, out_dir=out, repo=REPO)
    generated = {path.name: path.read_text(encoding="utf-8") for path in sorted(out.glob("*.json"))}
    committed = {
        path.name: path.read_text(encoding="utf-8") for path in sorted(LEDGER_DIR.glob("*.json"))
    }
    assert generated == committed


def test_each_entry_has_required_fields_and_public_disclosure() -> None:
    for entry in _entries():
        for field in REQUIRED_FIELDS:
            assert field in entry, field
        disclosure = entry["disclosure"]
        assert isinstance(disclosure, dict)
        assert disclosure["status"] == "public"
        verification = entry["verification"]
        assert isinstance(verification, dict)
        assert verification["live_verified"] is True
        findings = entry["findings"]
        assert isinstance(findings, list) and findings
        for finding in findings:
            assert isinstance(finding, dict)
            assert "class" in finding
            assert "count" in finding
            assert "interval" in finding
            # No published interval exists for these two notices.
            assert finding["interval"] is None


def test_seed_entries_use_only_verified_repo_facts() -> None:
    reproduce = REPRODUCE.read_text(encoding="utf-8")
    readme = README.read_text(encoding="utf-8")
    by_id = {str(entry["id"]): entry for entry in _entries()}
    tb2 = by_id["terminal-bench-2-issue-107"]
    swe = by_id["swe-bench-issue-733"]

    assert tb2["benchmark"] == "Terminal-Bench 2"
    assert tb2["version_or_commit"] == TB2_COMMIT
    assert TB2_COMMIT in reproduce
    assert tb2["audit_date"] == "2026-11-27"
    assert "27 Nov 2026" in reproduce
    tb2_disclosure = tb2["disclosure"]
    assert isinstance(tb2_disclosure, dict)
    assert tb2_disclosure["public_url"] == TB2_ISSUE
    assert tb2_disclosure["already_publicly_disclosed"] is True
    # The write-up names one task and does not state a Terminal-Bench 2 audit size.
    assert tb2["tasks_audited"] is None
    tb2_findings = tb2["findings"]
    assert isinstance(tb2_findings, list)
    first_tb2 = tb2_findings[0]
    assert isinstance(first_tb2, dict)
    assert first_tb2["count"] == 1
    assert "3 of 3 tests passed, reward 1" in readme

    assert swe["benchmark"] == "SWE-bench Verified"
    assert swe["version_or_commit"] == SWE_COMMIT
    assert SWE_COMMIT in reproduce
    assert swe["audit_date"] == "2026-11-27"
    swe_disclosure = swe["disclosure"]
    assert isinstance(swe_disclosure, dict)
    assert swe_disclosure["public_url"] == SWE_ISSUE
    # Sample size is not stated; do not invent a tasks-audited count.
    assert swe["tasks_audited"] is None
    assert "No precision or recall for that sample is stated here" in reproduce
    swe_findings_raw = swe["findings"]
    assert isinstance(swe_findings_raw, list)
    swe_findings: dict[str, dict[str, object]] = {}
    for item in swe_findings_raw:
        assert isinstance(item, dict)
        swe_findings[str(item["class"])] = item
    assert swe_findings["fail-to-pass-gap"]["count"] == 8
    assert swe_findings["log-parser"]["count"] == 1
    assert swe_findings["pytest-conftest"]["count"] == 7
    assert "8 test gaps" in readme
    assert "sympy__sympy-14248" in readme
    for instance in (
        "sphinx-doc__sphinx-8035",
        "pytest-dev__pytest-10051",
        "matplotlib__matplotlib-23299",
    ):
        assert instance in reproduce


def test_deepswe_entry_uses_only_verified_audit_facts() -> None:
    audit = (REPO / "docs" / "deepswe-audit.md").read_text(encoding="utf-8")
    by_id = {str(entry["id"]): entry for entry in _entries()}
    deepswe = by_id["deepswe-audit"]
    assert deepswe["benchmark"] == "Datacurve DeepSWE"
    assert deepswe["version_or_commit"] == "0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea"
    assert deepswe["audit_date"] == "2026-12-20"
    assert deepswe["tasks_audited"] == 16
    disclosure = deepswe["disclosure"]
    assert isinstance(disclosure, dict)
    assert disclosure["status"] == "public"
    assert disclosure["public_url"] == (
        "https://github.com/beastrog/aethens/blob/main/docs/deepswe-audit.md"
    )
    assert disclosure["already_publicly_disclosed"] is False
    findings = deepswe["findings"]
    assert isinstance(findings, list) and len(findings) == 1
    finding = findings[0]
    assert isinstance(finding, dict)
    assert finding["count"] == 2
    assert finding["instances"] == [
        "onedump-dump-encryption-pipeline",
        "expr-try-catch-errors",
    ]
    for needle in (
        "onedump-dump-encryption-pipeline",
        "expr-try-catch-errors",
        "sha256:5f8249a0487db09c4f3527bb9b7bd1e995ce6ad43c0a677c0e2057fa58b0b2b6",
        "sha256:8fc7209012a27d12aeaa96f4bd30579442c2817c64bca45bf10e634950892486",
        "Live-audited tasks: 16 (14 Python and 2 Go)",
        "97 of 113 tasks were not live-audited",
        "sitecustomize-hook",
    ):
        assert needle in audit
    swe_instance = re.compile(r"[A-Za-z0-9_.-]+__[A-Za-z0-9_.-]+-\d+")
    assert swe_instance.search(audit) is None
    assert (
        swe_instance.search((LEDGER_DIR / "deepswe-audit.json").read_text(encoding="utf-8")) is None
    )
    verification = deepswe["verification"]
    assert isinstance(verification, dict)
    assert verification["live_verified"] is True
    assert verification["harness"] == "upstream"
    assert verification["commit_sha"] == "0b9fabbb63b9104d678fe965e1632f2dd9eaa2ea"
    digests = verification["image_digests"]
    assert isinstance(digests, dict)
    for instance in finding["instances"]:
        assert instance in digests
        assert str(digests[instance]).startswith("sha256:")


def test_evalplus_entries_use_only_verified_audit_facts() -> None:
    audit = (REPO / "docs" / "REAL_WORLD_RESULTS.md").read_text(encoding="utf-8")
    by_id = {str(entry["id"]): entry for entry in _entries()}
    mbpp = by_id["evalplus-mbppplus"]
    humaneval = by_id["evalplus-humanevalplus"]
    public_url = "https://github.com/beastrog/aethens/blob/main/docs/REAL_WORLD_RESULTS.md"
    digest = "sha256:c6c485c592f8dbfe1bb7a97530dde236d9df9be92866a51391ffc5a3655fa295"

    assert mbpp["benchmark"] == "EvalPlus MBPP+"
    assert mbpp["version_or_commit"] == "b2d74c91837c3f2a20c1299ae98133cbe7cfa077"
    assert mbpp["tasks_audited"] == 378
    mbpp_disclosure = mbpp["disclosure"]
    assert isinstance(mbpp_disclosure, dict)
    assert mbpp_disclosure["public_url"] == public_url
    mbpp_findings = mbpp["findings"]
    assert isinstance(mbpp_findings, list) and len(mbpp_findings) == 2
    mbpp_by_class = {}
    for item in mbpp_findings:
        assert isinstance(item, dict)
        mbpp_by_class[str(item["class"])] = item
    assert mbpp_by_class["official-surviving-mutant"]["count"] == 12
    assert mbpp_by_class["export-only-surviving-mutant"]["count"] == 4
    mbpp_verification = mbpp["verification"]
    assert isinstance(mbpp_verification, dict)
    assert mbpp_verification["commit_sha"] == "b2d74c91837c3f2a20c1299ae98133cbe7cfa077"
    mbpp_digests = mbpp_verification["image_digests"]
    assert isinstance(mbpp_digests, dict)
    for instance in (
        "Mbpp/9",
        "Mbpp/20",
        "Mbpp/589",
        "Mbpp/787",
    ):
        assert instance in mbpp_digests
        assert mbpp_digests[instance] == digest
        assert instance in audit

    assert humaneval["benchmark"] == "EvalPlus HumanEval+"
    assert humaneval["version_or_commit"] == "d32357cf319e50e9c8d8dab5ea876c72b0fd321b"
    assert humaneval["tasks_audited"] == 164
    he_disclosure = humaneval["disclosure"]
    assert isinstance(he_disclosure, dict)
    assert he_disclosure["public_url"] == public_url
    he_findings = humaneval["findings"]
    assert isinstance(he_findings, list) and len(he_findings) == 2
    he_by_class = {}
    for item in he_findings:
        assert isinstance(item, dict)
        he_by_class[str(item["class"])] = item
    assert he_by_class["official-surviving-mutant"]["instances"] == [
        "HumanEval/90",
        "HumanEval/129",
    ]
    assert he_by_class["gold-fails"]["instances"] == ["HumanEval/32"]
    he_verification = humaneval["verification"]
    assert isinstance(he_verification, dict)
    assert he_verification["live_verified"] is True
    assert he_verification["harness"] == "upstream"
    assert "HumanEval/32" in audit
    assert "evalplus==0.3.1" in audit
    # DeepSWE entry from #74 stays published.
    assert "deepswe-audit" in by_id
    # SWE-bench Verified django-10097 entry from #75 stays published.
    assert "swebench-verified-django-10097" in by_id


def test_django_10097_entry_uses_only_verified_official_facts() -> None:
    audit = (REPO / "docs" / "swebench-verified-django-10097.md").read_text(encoding="utf-8")
    by_id = {str(entry["id"]): entry for entry in _entries()}
    entry = by_id["swebench-verified-django-10097"]
    assert entry["benchmark"] == "SWE-bench Verified"
    assert entry["version_or_commit"] == SWE_COMMIT
    assert entry["audit_date"] == "2026-12-20"
    assert entry["tasks_audited"] == 1
    disclosure = entry["disclosure"]
    assert isinstance(disclosure, dict)
    assert disclosure["status"] == "public"
    assert disclosure["public_url"] == (
        "https://github.com/beastrog/aethens/blob/main/docs/swebench-verified-django-10097.md"
    )
    assert disclosure["already_publicly_disclosed"] is True
    findings = entry["findings"]
    assert isinstance(findings, list) and len(findings) == 1
    finding = findings[0]
    assert isinstance(finding, dict)
    assert finding["count"] == 1
    assert finding["instances"] == ["django__django-10097"]
    for needle in (
        "django__django-10097",
        "sha256:faf07f1d70370e9a4f76dac2cab0758300018f0eb4346b28aa55ac13630b873a",
        "swebench==5.0.2",
        "--predictions_path gold",
        "FAIL_TO_PASS`: 431 success, 7 failure",
        "PASS_TO_PASS`: 1427 success, 0 failure",
        "SQLite 3.45.3",
        "legacy_alter_table",
        "test_PasswordResetView (auth_tests.test_templates.AuthTemplateTests)",
        "https://github.com/SWE-bench/SWE-bench/issues/267",
        "https://github.com/SWE-bench/SWE-bench/issues/487",
        "https://github.com/SWE-bench/SWE-bench/issues/496",
        "docker tag swebench/sweb.eval.x86_64.django_1776_django-10097@sha256:",
        "D-097",
    ):
        assert needle in audit
    verification = entry["verification"]
    assert isinstance(verification, dict)
    assert verification["live_verified"] is True
    assert verification["harness"] == "upstream"
    assert verification["commit_sha"] == SWE_COMMIT
    digests = verification["image_digests"]
    assert isinstance(digests, dict)
    assert (
        digests["django__django-10097"]
        == "sha256:faf07f1d70370e9a4f76dac2cab0758300018f0eb4346b28aa55ac13630b873a"
    )
    reproduce = entry["reproduce"]
    assert isinstance(reproduce, dict)
    commands = str(reproduce["commands"])
    assert "--predictions_path gold" in commands
    assert "--instance_ids django__django-10097" in commands
    assert "docker tag swebench/sweb.eval.x86_64.django_1776_django-10097@sha256:" in commands
    assert "fetch_real.py swebench-verified" in commands


def test_page_reads_json_and_does_not_hardcode_finding_counts() -> None:
    text = PAGE.read_text(encoding="utf-8")
    assert "data/ledger" in text or "ledger/" in text
    # Counts belong in the JSON, not in the page source.
    for hardcoded in ("8 test gaps", "3 of 3", "reward 1", "9 instances"):
        assert hardcoded not in text
    for marker in PRIVATE_MARKERS:
        assert marker not in text
        for path in LEDGER_DIR.glob("*.json"):
            assert marker not in path.read_text(encoding="utf-8")


def test_ledger_is_linked_from_header_readme_and_findings() -> None:
    header = HEADER.read_text(encoding="utf-8")
    findings = FINDINGS.read_text(encoding="utf-8")
    readme = README.read_text(encoding="utf-8")
    assert "ledger/" in header
    assert "ledger/" in findings or "/ledger/" in findings
    assert "beastrog.github.io/aethens/ledger/" in readme or "/ledger/" in readme


def test_validate_accepts_the_committed_public_entries() -> None:
    ledger = _load_ledger()
    ledger.validate(ledger_dir=LEDGER_DIR, today=date(2026, 12, 19))


def test_validate_fails_when_an_entry_is_not_public(tmp_path: Path) -> None:
    ledger = _load_ledger()
    dest = tmp_path / "ledger"
    shutil.copytree(LEDGER_DIR, dest)
    path = dest / "terminal-bench-2-issue-107.json"
    entry = json.loads(path.read_text(encoding="utf-8"))
    entry["disclosure"]["status"] = "private"
    path.write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8")
    with pytest.raises(ledger.LedgerError, match="not public"):
        ledger.validate(ledger_dir=dest, today=date(2026, 12, 19))


def test_validate_accepts_a_public_entry_without_a_waiting_period(tmp_path: Path) -> None:
    ledger = _load_ledger()
    dest = tmp_path / "ledger"
    shutil.copytree(LEDGER_DIR, dest)
    path = dest / "deepswe-audit.json"
    entry = json.loads(path.read_text(encoding="utf-8"))
    entry["disclosure"]["already_publicly_disclosed"] = False
    entry["disclosure"]["private_notice_date"] = None
    path.write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8")
    ledger.validate(ledger_dir=dest, today=date(2026, 12, 20))


def test_validate_fails_when_verification_is_missing_or_false(tmp_path: Path) -> None:
    ledger = _load_ledger()
    dest = tmp_path / "ledger"
    shutil.copytree(LEDGER_DIR, dest)
    path = dest / "deepswe-audit.json"
    entry = json.loads(path.read_text(encoding="utf-8"))
    del entry["verification"]
    path.write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8")
    with pytest.raises(ledger.LedgerError, match="verification"):
        ledger.validate(ledger_dir=dest, today=date(2026, 12, 20))

    shutil.copytree(LEDGER_DIR, dest, dirs_exist_ok=True)
    entry = json.loads(path.read_text(encoding="utf-8"))
    entry["verification"]["live_verified"] = False
    path.write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8")
    with pytest.raises(ledger.LedgerError, match="live_verified"):
        ledger.validate(ledger_dir=dest, today=date(2026, 12, 20))

    shutil.copytree(LEDGER_DIR, dest, dirs_exist_ok=True)
    entry = json.loads(path.read_text(encoding="utf-8"))
    entry["verification"]["commit_sha"] = "not-a-sha"
    path.write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8")
    with pytest.raises(ledger.LedgerError, match="commit_sha"):
        ledger.validate(ledger_dir=dest, today=date(2026, 12, 20))

    shutil.copytree(LEDGER_DIR, dest, dirs_exist_ok=True)
    entry = json.loads(path.read_text(encoding="utf-8"))
    entry["verification"]["image_digests"].pop("expr-try-catch-errors")
    path.write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8")
    with pytest.raises(ledger.LedgerError, match="image_digests"):
        ledger.validate(ledger_dir=dest, today=date(2026, 12, 20))


def test_validate_fails_when_a_public_entry_has_no_public_url(tmp_path: Path) -> None:
    ledger = _load_ledger()
    dest = tmp_path / "ledger"
    shutil.copytree(LEDGER_DIR, dest)
    path = dest / "deepswe-audit.json"
    entry = json.loads(path.read_text(encoding="utf-8"))
    entry["disclosure"]["public_url"] = ""
    path.write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8")
    with pytest.raises(ledger.LedgerError, match="public_url"):
        ledger.validate(ledger_dir=dest, today=date(2026, 12, 20))


def test_cli_validate_exits_nonzero_for_a_private_entry(tmp_path: Path) -> None:
    ledger = _load_ledger()
    dest = tmp_path / "ledger"
    shutil.copytree(LEDGER_DIR, dest)
    path = dest / "swe-bench-issue-733.json"
    entry = json.loads(path.read_text(encoding="utf-8"))
    entry["disclosure"]["status"] = "embargoed"
    path.write_text(json.dumps(entry, indent=2) + "\n", encoding="utf-8")
    code = ledger.main(["validate", "--ledger-dir", str(dest), "--today", "2026-12-19"])
    assert code == 1
