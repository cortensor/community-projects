"""#593 cli: root `--session` is silently ignored by `run`.

Bug signal: build_parser().parse_args(["--session", "probe-x", "run", "hi"]).session != "probe-x".
Fixed: root --session reaches run; run --session overrides root; no flag leaves None.
Fix PR: #599 (merged to dev 2026-11-05).
Source: written from fix PR 599 tests.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from openminion.cli.parser.base import build_parser

got = {
    "root": getattr(build_parser().parse_args(["--session", "probe-x", "run", "hi"]), "session", "<missing>"),
    "sub-over-root": getattr(build_parser().parse_args(["--session", "r", "run", "--session", "s", "hi"]), "session", "<missing>"),
    "none": getattr(build_parser().parse_args(["run", "hi"]), "session", "<missing>"),
}
want = {"root": "probe-x", "sub-over-root": "s", "none": None}
if got["sub-over-root"] != "s":
    print(f"control failed: run --session not honoured {got}")
    sys.exit(3)
if got != want:
    print(f"BUG: session resolved as {got}, expected {want}")
    sys.exit(1)
print(f"FIXED: {got}")
sys.exit(0)
