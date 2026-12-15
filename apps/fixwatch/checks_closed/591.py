"""#591 cli: bare `openminion status` / `openminion service` resolve a different config file than other commands.

Accepted fix: a bare group requires a subcommand (argparse exits 2 with "required") instead of falling
through to the home-root config loader / onboarding route.
Bug signal: build_parser().parse_args(["status"]) or (["service"]) returns without SystemExit(2).
Fixed: both exit 2 with "required"; "status readiness" and "service status" still parse (control).
Fix PR: #613 (merged to dev 2026-11-05).
Source: written from fix PR 613 tests.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import contextlib
import io

from openminion.cli.parser.base import build_parser

for argv in (["status", "readiness"], ["service", "status"]):
    a = build_parser().parse_args(argv)
    if getattr(a, "handler", None) is None:
        print(f"control failed: {argv} has no handler")
        sys.exit(3)

bad = {}
for group in ("status", "service"):
    err = io.StringIO()
    try:
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(err):
            build_parser().parse_args([group])
        bad[group] = "parsed without a subcommand"
    except SystemExit as e:
        if e.code != 2 or "required" not in err.getvalue().lower():
            bad[group] = f"exit {e.code}: {err.getvalue()[-120:]!r}"
if bad:
    print(f"BUG: bare groups not rejected: {bad}")
    sys.exit(1)
print("FIXED: bare status and service exit 2 (subcommand required)")
sys.exit(0)
