# Regression guard: closed OpenMinion bugs, 2026-12-15

21 closed fixes still hold on 0.1.27 and dev. None regressed.

The plan was to cover bugs closed in the month before the sweep, but no issues were closed as completed between 2026-11-15 and 2026-12-12. `gh issue list --state closed -L 1000` returns 125 closed issues, and none have a closedAt in that window. The sweep therefore covers closed-as-completed `bug` issues from the 2026-10-12..2026-11-11 closures instead.

Method: one check per issue, written from the accepted fix PR's tests. Exit 1 plus `BUG:` means the bug is present, exit 0 plus `FIXED:` means the fix holds, exit 3 means the check could not decide. The first fixed release is the first release after the fix PR merged to dev, confirmed by the check itself. Each cell is one run. No check gave BUG on 0.1.27 or dev. #605's 0.1.27 cell failed with a full disk and needs a rerun, and #606 has not been run.

To run one check on one version (the same command works in PowerShell and in bash):

```
uv run python -c "from pathlib import Path; from fixwatch import runner; r = runner.run_once(Path('checks_closed/248.py'), '0.1.27'); print(r.rc, r.stdout_tail)"
```

These checks are not part of `fixwatch matrix`.

| Issue | Fix PR | Before (rc) | First fixed (rc) | 0.1.27 | dev |
|---|---|---|---|---|---|
| 248 | #250 | 0.1.4 (1) | 0.1.5 (0) | 0 | 0 |
| 259 | #263 | 0.1.4 (1) | 0.1.5 (0) | 0 | 0 |
| 260 | #263 | 0.1.4 (1) | 0.1.5 (0) | 0 | 0 |
| 269 | #272 | 0.1.5 (1) | 0.1.6 (0) | 0 | 0 |
| 365 | #370 | 0.1.10 (1) | 0.1.11 (0) | 0 | 0 |
| 376 | #383 | 0.1.11 (1) | 0.1.12 (0) | 0 | 0 |
| 410 | #411 | 0.1.11 (1) | 0.1.12 (0) | 0 | 0 |
| 413 | #431 | 0.1.12 (1) | 0.1.13 (0) | 0 | 0 |
| 435 | #436 | 0.1.13 (1) | 0.1.14 (0) | 0 | 0 |
| 450 | #451 | 0.1.13 (1) | 0.1.14 (0) | 0 | 0 |
| 475 | #501 (+#500, #505) | 0.1.16 (1) | 0.1.17 (0) | 0 | 0 |
| 479 | #503 | 0.1.17 (1) | 0.1.18 (0) | 0 | 0 |
| 485 | #506 | 0.1.18 (1) | 0.1.19 (0) | 0 | 0 |
| 486 | #507 | 0.1.18 (1) | 0.1.19 (0) | 0 | 0 |
| 488 | #508 | 0.1.18 (1) | 0.1.19 (0) | 0 | 0 |
| 489 | #509 | 0.1.16 (1) | 0.1.17 (0) | 0 | 0 |
| 491 | #513 | 0.1.17 (1) | 0.1.18 (0) | 0 | 0 |
| 566 | #568 | 0.1.17 (1) | 0.1.18 (0) | 0 | 0 |
| 591 | #613 | 0.1.18 (1) | 0.1.19 (0) | 0 | 0 |
| 593 | #599 | 0.1.18 (1) | 0.1.19 (0) | 0 | 0 |
| 703 | #704 | 0.1.19 (1) | 0.1.20 (0) | 0 | 0 |
| 605 | #608 | 0.1.18 (1) | 0.1.19 (0) | 3 (disk full, needs a rerun) | not run |
| 606 | #609 | written, not run | | | |

Not covered: #262 (#263), #329 (#339), #482 (#504), #604 (#607), #658 (#698), #666 (#681). No check was written for them.

## Regression candidates

None. Every check that ran is FIXED on 0.1.27 and on dev.

Caveats:
- 591 tests the accepted fix: a bare `status` or `service` command exits 2. It does not test the issue's original config-path complaint.
- 248 and 269 only cover the payload and unit half of their fix PRs' tests.
