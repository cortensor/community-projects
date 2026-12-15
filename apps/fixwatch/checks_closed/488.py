"""#488 scheduling: cron day-of-week ranges ending in Sunday-as-7 are mis-parsed.

Bug signal: _parse_cron_expression rejects "5-7"/"1-7" (ValueError) or collapses "0-7" to {0}.
Fixed: 5-7 -> {0,5,6}, 1-7 and 0-7 -> full week, 7 -> {0}, 1-7/2 -> {0,1,3,5}.
Fix PR: #508 (merged to dev 2026-11-04).
Source: written from fix PR 508 tests.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from openminion.modules.task.scheduling.schedule import _parse_cron_expression

want = {"5-7": {0, 5, 6}, "1-7": set(range(7)), "0-7": set(range(7)), "7": {0}, "1-7/2": {0, 1, 3, 5}}
got = {}
for dow in want:
    try:
        got[dow] = set(_parse_cron_expression(f"0 9 * * {dow}").days_of_week)
    except ValueError as e:
        got[dow] = f"ValueError: {e}"
wrong = {k: v for k, v in got.items() if v != want[k]}
if wrong:
    print(f"BUG: wrong day-of-week sets: {wrong}")
    sys.exit(1)
print(f"FIXED: all day-of-week ranges parse as expected {sorted(want)}")
sys.exit(0)
