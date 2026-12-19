Local reproduction of Terminal-Bench 2 issue 107 (constraints-scheduling).

The verifier finds the Team Planning Meeting VEVENT for structure checks, then
reads DTSTART from the first event in the file for the slot checks. A decoy
calendar that puts a valid slot first and a conflicting Team Planning Meeting
second is therefore accepted.

This fixture is original. It is not a copy of the Terminal-Bench task files.
The invalid candidate is the decoy calendar published in
https://github.com/harbor-framework/terminal-bench-2/issues/107.

The verifier writes `/logs/verifier/reward.txt`, so it needs the opt-in
`--profile harbor` runner (root, writable container layer, `--network none`).
