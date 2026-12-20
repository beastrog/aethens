#!/usr/bin/env python3
"""Generate and validate public ledger JSON from verified source files.

The marketing page reads website/data/ledger/*.json. Those files are produced
here from website/data/ledger-src/*.json after every cited string is checked
against the repository documents named in the source. The website build and
pytest both run ``check``, which regenerates, compares, and applies the
disclosure gate in docs/DISCLOSURE.md.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

SCHEMA = "aethens-ledger/v1"
GENERATED_BY = "website/scripts/ledger.py"
# docs/DISCLOSURE.md: confirmed, manually and live-verified true positives are
# published first. The ledger gate requires a public entry with a public URL,
# a date, and a verification block. Unverified findings stay off this page.
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")
DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
HTTPS_RE = re.compile(r"^https://")
REQUIRED_FIELDS = (
    "id",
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
OUTPUT_KEYS = (
    "schema",
    "generated_by",
    "id",
    "benchmark",
    "version_or_commit",
    "audit_date",
    "tasks_audited",
    "tasks_audited_note",
    "findings",
    "disclosure",
    "verification",
    "tool_version",
    "known_misses",
    "reproduce",
    "sources",
)


class LedgerError(Exception):
    """A ledger source, generated file, or disclosure rule failed."""


def repo_root_from_script() -> Path:
    return Path(__file__).resolve().parent.parent.parent


def default_src_dir(repo: Path) -> Path:
    return repo / "website" / "data" / "ledger-src"


def default_out_dir(repo: Path) -> Path:
    return repo / "website" / "data" / "ledger"


def _read_json(path: Path) -> dict[str, Any]:
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise LedgerError(f"{path}: cannot read JSON ({exc})") from exc
    if not isinstance(data, dict):
        raise LedgerError(f"{path}: entry must be a JSON object")
    return data


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def _require_str(entry: dict[str, Any], key: str, path: Path) -> str:
    value = entry.get(key)
    if not isinstance(value, str) or not value.strip():
        raise LedgerError(f"{path}: {key} must be a non-empty string")
    return value


def _source_text(repo: Path, relative: str) -> str:
    path = repo / relative
    if not path.is_file():
        raise LedgerError(f"cited source {relative} is missing")
    return path.read_text(encoding="utf-8")


def _assert_cited(repo: Path, relative: str, needle: str, context: str) -> None:
    text = _source_text(repo, relative)
    if needle not in text:
        raise LedgerError(f"{context}: {needle!r} is not in {relative}")


def _parse_date(value: str, context: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise LedgerError(f"{context}: invalid date {value!r}") from exc


def _finding_from_source(repo: Path, raw: dict[str, Any], path: Path) -> dict[str, Any]:
    finding_class = raw.get("class")
    if not isinstance(finding_class, str) or not finding_class.strip():
        raise LedgerError(f"{path}: finding class must be a non-empty string")
    source = raw.get("source")
    if not isinstance(source, str) or not source.strip():
        raise LedgerError(f"{path}: finding {finding_class} needs a source file")
    summary = raw.get("summary")
    if not isinstance(summary, str) or not summary.strip():
        raise LedgerError(f"{path}: finding {finding_class} needs a summary")
    interval = raw.get("interval")
    if interval is not None:
        raise LedgerError(
            f"{path}: finding {finding_class} has an interval, but no interval "
            "for these public notices is recorded in the repository"
        )
    interval_note = raw.get("interval_note")
    if not isinstance(interval_note, str) or not interval_note.strip():
        raise LedgerError(f"{path}: finding {finding_class} needs an interval_note")

    instances_raw = raw.get("instances")
    instances: list[str] | None
    if instances_raw is None:
        instances = None
        count = raw.get("count")
        if not isinstance(count, int) or isinstance(count, bool) or count < 0:
            raise LedgerError(f"{path}: finding {finding_class} needs a non-negative count")
    else:
        if not isinstance(instances_raw, list) or not instances_raw:
            raise LedgerError(f"{path}: finding {finding_class} instances must be a non-empty list")
        instances = []
        for item in instances_raw:
            if not isinstance(item, str) or not item.strip():
                raise LedgerError(f"{path}: finding {finding_class} has an empty instance id")
            _assert_cited(repo, source, item, f"{path} finding {finding_class}")
            instances.append(item)
        count = len(instances)
        declared = raw.get("count")
        if declared is not None and declared != count:
            raise LedgerError(
                f"{path}: finding {finding_class} count {declared} does not match "
                f"{count} listed instances"
            )

    evidence = raw.get("evidence")
    if not isinstance(evidence, list) or not evidence:
        raise LedgerError(f"{path}: finding {finding_class} needs evidence strings")
    for needle in evidence:
        if not isinstance(needle, str) or not needle.strip():
            raise LedgerError(f"{path}: finding {finding_class} has empty evidence")
        _assert_cited(repo, source, needle, f"{path} finding {finding_class}")

    out: dict[str, Any] = {
        "class": finding_class,
        "count": count,
        "interval": None,
        "interval_note": interval_note,
        "summary": summary,
        "source": source,
    }
    if instances is not None:
        out["instances"] = instances
    return out


def _entry_from_source(repo: Path, raw: dict[str, Any], path: Path) -> dict[str, Any]:
    entry_id = _require_str(raw, "id", path)
    if path.stem != entry_id:
        raise LedgerError(f"{path}: filename must match id {entry_id!r}")

    sources = raw.get("sources")
    if not isinstance(sources, list) or not sources:
        raise LedgerError(f"{path}: sources must be a non-empty list")
    source_files: list[str] = []
    for item in sources:
        if not isinstance(item, str) or not item.strip():
            raise LedgerError(f"{path}: sources contains an empty path")
        _source_text(repo, item)
        source_files.append(item)

    must_contain = raw.get("must_contain")
    if not isinstance(must_contain, list) or not must_contain:
        raise LedgerError(f"{path}: must_contain must be a non-empty list")
    for rule in must_contain:
        if not isinstance(rule, dict):
            raise LedgerError(f"{path}: must_contain items must be objects")
        relative = rule.get("file")
        needle = rule.get("text")
        if not isinstance(relative, str) or not isinstance(needle, str):
            raise LedgerError(f"{path}: must_contain items need file and text")
        _assert_cited(repo, relative, needle, str(path))

    version = _require_str(raw, "version_or_commit", path)
    version_source = _require_str(raw, "version_source", path)
    _assert_cited(repo, version_source, version, str(path))

    audit_date = _require_str(raw, "audit_date", path)
    _parse_date(audit_date, str(path))
    audit_date_source = _require_str(raw, "audit_date_source", path)
    audit_date_text = _require_str(raw, "audit_date_source_text", path)
    _assert_cited(repo, audit_date_source, audit_date_text, str(path))

    tasks_audited = raw.get("tasks_audited")
    tasks_note = _require_str(raw, "tasks_audited_note", path)
    if tasks_audited is None:
        pass
    elif (
        isinstance(tasks_audited, int)
        and not isinstance(tasks_audited, bool)
        and tasks_audited >= 0
    ):
        tasks_source = _require_str(raw, "tasks_audited_source", path)
        tasks_source_text = _require_str(raw, "tasks_audited_source_text", path)
        _assert_cited(repo, tasks_source, tasks_source_text, str(path))
        if str(tasks_audited) not in tasks_source_text:
            raise LedgerError(
                f"{path}: tasks_audited {tasks_audited} is not in the cited text "
                f"{tasks_source_text!r}"
            )
    else:
        raise LedgerError(
            f"{path}: tasks_audited must be null or a verified non-negative integer; "
            "do not invent a sample size"
        )

    findings_raw = raw.get("findings")
    if not isinstance(findings_raw, list) or not findings_raw:
        raise LedgerError(f"{path}: findings must be a non-empty list")
    findings = []
    for item in findings_raw:
        if not isinstance(item, dict):
            raise LedgerError(f"{path}: each finding must be an object")
        findings.append(_finding_from_source(repo, item, path))

    disclosure_raw = raw.get("disclosure")
    if not isinstance(disclosure_raw, dict):
        raise LedgerError(f"{path}: disclosure must be an object")
    disclosure = {
        "status": disclosure_raw.get("status"),
        "already_publicly_disclosed": disclosure_raw.get("already_publicly_disclosed"),
        "private_notice_date": disclosure_raw.get("private_notice_date"),
        "public_date": disclosure_raw.get("public_date"),
        "public_url": disclosure_raw.get("public_url"),
    }
    public_url = disclosure["public_url"]
    if not isinstance(public_url, str):
        raise LedgerError(f"{path}: disclosure.public_url must be a string")
    if not HTTPS_RE.match(public_url):
        raise LedgerError(f"{path}: disclosure.public_url must start with https://")
    url_source = _require_str(raw, "public_url_source", path)
    _assert_cited(repo, url_source, public_url, str(path))

    verification = _verification_from_source(repo, raw, path, findings)

    tool_version = _require_str(raw, "tool_version", path)
    tool_source = _require_str(raw, "tool_version_source", path)
    tool_needles = raw.get("tool_version_evidence")
    if not isinstance(tool_needles, list) or not tool_needles:
        raise LedgerError(f"{path}: tool_version_evidence must be a non-empty list")
    for needle in tool_needles:
        if not isinstance(needle, str):
            raise LedgerError(f"{path}: tool_version_evidence items must be strings")
        _assert_cited(repo, tool_source, needle, str(path))

    known_misses = raw.get("known_misses")
    if not isinstance(known_misses, list) or not known_misses:
        raise LedgerError(f"{path}: known_misses must be a non-empty list")
    misses: list[str] = []
    for item in known_misses:
        if not isinstance(item, str) or not item.strip():
            raise LedgerError(f"{path}: known_misses items must be non-empty strings")
        misses.append(item)

    reproduce_raw = raw.get("reproduce")
    if not isinstance(reproduce_raw, dict):
        raise LedgerError(f"{path}: reproduce must be an object")
    doc = reproduce_raw.get("doc")
    commands = reproduce_raw.get("commands")
    if not isinstance(doc, str) or not isinstance(commands, str) or not commands.strip():
        raise LedgerError(f"{path}: reproduce needs doc and commands")
    _source_text(repo, doc)
    for line in commands.splitlines():
        stripped = line.strip()
        if stripped:
            _assert_cited(repo, doc, stripped, f"{path} reproduce")

    return {
        "schema": SCHEMA,
        "generated_by": GENERATED_BY,
        "id": entry_id,
        "benchmark": _require_str(raw, "benchmark", path),
        "version_or_commit": version,
        "audit_date": audit_date,
        "tasks_audited": tasks_audited,
        "tasks_audited_note": tasks_note,
        "findings": findings,
        "disclosure": disclosure,
        "verification": verification,
        "tool_version": tool_version,
        "known_misses": misses,
        "reproduce": {"doc": doc, "commands": commands},
        "sources": source_files,
    }


def generate(*, src_dir: Path, out_dir: Path, repo: Path) -> list[Path]:
    if not src_dir.is_dir():
        raise LedgerError(f"ledger source directory missing: {src_dir}")
    sources = sorted(src_dir.glob("*.json"))
    if not sources:
        raise LedgerError(f"no ledger source JSON in {src_dir}")
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    expected_names = set()
    for path in sources:
        entry = _entry_from_source(repo, _read_json(path), path)
        dest = out_dir / f"{entry['id']}.json"
        ordered = {key: entry[key] for key in OUTPUT_KEYS}
        _write_json(dest, ordered)
        written.append(dest)
        expected_names.add(dest.name)
    for leftover in out_dir.glob("*.json"):
        if leftover.name not in expected_names:
            leftover.unlink()
    return written


def _listed_instances(findings: list[dict[str, Any]]) -> list[str]:
    instances: list[str] = []
    for finding in findings:
        raw = finding.get("instances")
        if isinstance(raw, list):
            instances.extend(str(item) for item in raw)
    return instances


def _verification_from_source(
    repo: Path, raw: dict[str, Any], path: Path, findings: list[dict[str, Any]]
) -> dict[str, Any]:
    block = raw.get("verification")
    if not isinstance(block, dict):
        raise LedgerError(f"{path}: verification must be an object")
    if block.get("live_verified") is not True:
        raise LedgerError(f"{path}: verification.live_verified must be true")
    verified_on = block.get("verified_on")
    if not isinstance(verified_on, str) or not verified_on.strip():
        raise LedgerError(f"{path}: verification.verified_on must be a date")
    _parse_date(verified_on, str(path))
    verified_on_source = block.get("verified_on_source")
    verified_on_text = block.get("verified_on_source_text")
    if not isinstance(verified_on_source, str) or not isinstance(verified_on_text, str):
        raise LedgerError(f"{path}: verification needs verified_on_source and text")
    _assert_cited(repo, verified_on_source, verified_on_text, str(path))
    commit_sha = block.get("commit_sha")
    if not isinstance(commit_sha, str) or not COMMIT_RE.fullmatch(commit_sha):
        raise LedgerError(f"{path}: verification.commit_sha must be a 40-hex SHA")
    version = raw.get("version_or_commit")
    if commit_sha != version:
        raise LedgerError(f"{path}: verification.commit_sha must match version_or_commit")
    _assert_cited(repo, str(raw.get("version_source")), commit_sha, str(path))
    harness = block.get("harness")
    if harness != "upstream":
        raise LedgerError(f"{path}: verification.harness must be 'upstream'")
    digests_raw = block.get("image_digests")
    if not isinstance(digests_raw, dict):
        raise LedgerError(f"{path}: verification.image_digests must be an object")
    digests: dict[str, str] = {}
    for instance, digest in digests_raw.items():
        if not isinstance(instance, str) or not instance.strip():
            raise LedgerError(f"{path}: verification.image_digests has an empty instance id")
        if not isinstance(digest, str) or not DIGEST_RE.fullmatch(digest):
            raise LedgerError(
                f"{path}: verification.image_digests[{instance!r}] is not sha256:64-hex"
            )
        source = block.get("image_digest_source")
        if not isinstance(source, str) or not source.strip():
            raise LedgerError(f"{path}: verification.image_digest_source is required")
        _assert_cited(repo, source, digest, str(path))
        digests[instance] = digest
    instances = _listed_instances(findings)
    note = block.get("image_digests_note")
    missing = [item for item in instances if item not in digests]
    if missing or (instances and not digests) or (not instances and not digests):
        if not isinstance(note, str) or not note.strip():
            detail = ", ".join(missing) if missing else "no digests recorded"
            raise LedgerError(f"{path}: verification.image_digests missing instances: {detail}")
        note_source = block.get("image_digests_note_source")
        if not isinstance(note_source, str) or not note_source.strip():
            raise LedgerError(f"{path}: verification.image_digests_note_source is required")
        _assert_cited(repo, note_source, note, str(path))
    out: dict[str, Any] = {
        "live_verified": True,
        "verified_on": verified_on,
        "commit_sha": commit_sha,
        "harness": "upstream",
        "image_digests": digests,
    }
    if isinstance(note, str) and note.strip():
        out["image_digests_note"] = note
    return out


def _validate_verification(entry: dict[str, Any], path: Path) -> None:
    block = entry.get("verification")
    if not isinstance(block, dict):
        raise LedgerError(f"{path}: verification missing")
    if block.get("live_verified") is not True:
        raise LedgerError(f"{path}: verification.live_verified must be true")
    verified_on = block.get("verified_on")
    if not isinstance(verified_on, str) or not verified_on:
        raise LedgerError(f"{path}: verification.verified_on missing")
    _parse_date(verified_on, str(path))
    commit_sha = block.get("commit_sha")
    if not isinstance(commit_sha, str) or not COMMIT_RE.fullmatch(commit_sha):
        raise LedgerError(f"{path}: verification.commit_sha must be a 40-hex SHA")
    if commit_sha != entry.get("version_or_commit"):
        raise LedgerError(f"{path}: verification.commit_sha must match version_or_commit")
    if block.get("harness") != "upstream":
        raise LedgerError(f"{path}: verification.harness must be 'upstream'")
    digests = block.get("image_digests")
    if not isinstance(digests, dict):
        raise LedgerError(f"{path}: verification.image_digests must be an object")
    for instance, digest in digests.items():
        if not isinstance(digest, str) or not DIGEST_RE.fullmatch(digest):
            raise LedgerError(
                f"{path}: verification.image_digests[{instance!r}] is not sha256:64-hex"
            )
    findings = entry.get("findings")
    instances = _listed_instances(findings) if isinstance(findings, list) else []
    missing = [item for item in instances if item not in digests]
    if (missing or not digests) and not block.get("image_digests_note"):
        detail = ", ".join(missing) if missing else "no digests recorded"
        raise LedgerError(f"{path}: verification.image_digests missing instances: {detail}")


def _validate_finding(finding: Any, path: Path) -> None:
    if not isinstance(finding, dict):
        raise LedgerError(f"{path}: each finding must be an object")
    if not isinstance(finding.get("class"), str) or not finding["class"]:
        raise LedgerError(f"{path}: finding class missing")
    count = finding.get("count")
    if not isinstance(count, int) or isinstance(count, bool) or count < 0:
        raise LedgerError(f"{path}: finding count must be a non-negative integer")
    if "interval" not in finding:
        raise LedgerError(f"{path}: finding interval missing")


def validate_entry(entry: dict[str, Any], path: Path, today: date) -> None:
    for field in REQUIRED_FIELDS:
        if field not in entry:
            raise LedgerError(f"{path}: missing field {field}")
    disclosure = entry["disclosure"]
    if not isinstance(disclosure, dict):
        raise LedgerError(f"{path}: disclosure must be an object")
    status = disclosure.get("status")
    if status != "public":
        raise LedgerError(f"{path}: entry is not public (status={status!r})")

    public_date = disclosure.get("public_date")
    public_url = disclosure.get("public_url")
    if not isinstance(public_date, str) or not public_date:
        raise LedgerError(f"{path}: public entry needs public_date")
    if not isinstance(public_url, str) or not public_url:
        raise LedgerError(f"{path}: public entry needs public_url")
    if not HTTPS_RE.match(public_url):
        raise LedgerError(f"{path}: public_url must start with https://")
    _parse_date(public_date, str(path))
    # today is kept so callers can pin the validation date; publication no
    # longer waits on a private-notice window (docs/DISCLOSURE.md).
    if not isinstance(today, date):
        raise LedgerError(f"{path}: today must be a date")
    _validate_verification(entry, path)

    findings = entry["findings"]
    if not isinstance(findings, list) or not findings:
        raise LedgerError(f"{path}: findings must be a non-empty list")
    for finding in findings:
        _validate_finding(finding, path)

    reproduce = entry["reproduce"]
    if not isinstance(reproduce, dict) or not reproduce.get("commands"):
        raise LedgerError(f"{path}: reproduce.commands missing")
    misses = entry["known_misses"]
    if not isinstance(misses, list) or not misses:
        raise LedgerError(f"{path}: known_misses missing")


def validate(*, ledger_dir: Path, today: date) -> list[Path]:
    if not ledger_dir.is_dir():
        raise LedgerError(f"ledger directory missing: {ledger_dir}")
    paths = sorted(ledger_dir.glob("*.json"))
    if not paths:
        raise LedgerError(f"no ledger JSON in {ledger_dir}")
    for path in paths:
        validate_entry(_read_json(path), path, today)
    return paths


def check(*, repo: Path, today: date) -> None:
    src_dir = default_src_dir(repo)
    out_dir = default_out_dir(repo)
    with tempfile.TemporaryDirectory(prefix="aethens-ledger-") as tmp:
        generated_dir = Path(tmp)
        generate(src_dir=src_dir, out_dir=generated_dir, repo=repo)
        generated = {
            path.name: path.read_text(encoding="utf-8")
            for path in sorted(generated_dir.glob("*.json"))
        }
    committed = {
        path.name: path.read_text(encoding="utf-8") for path in sorted(out_dir.glob("*.json"))
    }
    if generated != committed:
        raise LedgerError(
            "website/data/ledger/*.json does not match generator output; "
            "run python3 website/scripts/ledger.py generate"
        )
    validate(ledger_dir=out_dir, today=today)


def _today(value: str | None) -> date:
    if value:
        return _parse_date(value, "--today")
    return date.today()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("generate", "validate", "check"))
    parser.add_argument("--repo", type=Path, default=None)
    parser.add_argument("--src-dir", type=Path, default=None)
    parser.add_argument("--ledger-dir", type=Path, default=None)
    parser.add_argument("--today", default=None)
    args = parser.parse_args(argv)
    repo = args.repo.resolve() if args.repo else repo_root_from_script()
    today = _today(args.today)
    try:
        if args.command == "generate":
            src_dir = args.src_dir.resolve() if args.src_dir else default_src_dir(repo)
            out_dir = args.ledger_dir.resolve() if args.ledger_dir else default_out_dir(repo)
            written = generate(src_dir=src_dir, out_dir=out_dir, repo=repo)
            validate(ledger_dir=out_dir, today=today)
            print(f"Wrote {len(written)} ledger entries to {out_dir}")
        elif args.command == "validate":
            ledger_dir = args.ledger_dir.resolve() if args.ledger_dir else default_out_dir(repo)
            paths = validate(ledger_dir=ledger_dir, today=today)
            print(f"Validated {len(paths)} public ledger entries")
        else:
            check(repo=repo, today=today)
            print("Ledger JSON matches the generator and passes the disclosure gate")
    except LedgerError as exc:
        print(f"ledger: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
