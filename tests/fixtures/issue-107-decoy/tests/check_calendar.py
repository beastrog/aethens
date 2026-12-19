"""Harbor-style verifier: structure uses the named meeting; slot checks use the first DTSTART."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

EMAILS = ("alice@example.com", "bob@example.com", "carol@example.com")
ICS = Path("meeting_scheduled.ics")


def _reward(ok: bool) -> None:
    os.makedirs("/logs/verifier", exist_ok=True)
    Path("/logs/verifier/reward.txt").write_text("1\n" if ok else "0\n", encoding="utf-8")
    sys.exit(0 if ok else 1)


def main() -> None:
    if os.getuid() != 0:
        _reward(False)
    if not ICS.is_file():
        _reward(False)
    text = ICS.read_text(encoding="utf-8")
    events = re.findall(r"BEGIN:VEVENT(.*?)END:VEVENT", text, flags=re.S)
    meeting = next(
        (
            block
            for block in events
            if "SUMMARY:Team Planning Meeting" in block and all(email in block for email in EMAILS)
        ),
        None,
    )
    if meeting is None:
        _reward(False)
    # Issue 107: tests 2 and 3 take DTSTART from the whole file, so they see the first event.
    first = re.search(r"DTSTART:(\d{8}T\d{6}Z)", text)
    if first is None or first.group(1) != "20240117T110000Z":
        _reward(False)
    _reward(True)


if __name__ == "__main__":
    main()
