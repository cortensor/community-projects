"""#260 TurnTimeoutError is raised by Agent.run but is not exported from openminion.

Bug signal: `from openminion import TurnTimeoutError` fails, or is a different class than
openminion.api.turns.TurnTimeoutError (the one Agent.run raises).
Fixed: openminion.TurnTimeoutError is openminion.api.TurnTimeoutError is openminion.api.turns.TurnTimeoutError.
Fix PR: #263 (merged 2026-10-14).
Source: written from fix PR 263 tests/api/test_public_surface.py::test_timeout_export_preserves_existing_exception_identity.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import openminion
import openminion.api as api
from openminion.api.turns import TurnTimeoutError as existing

top = getattr(openminion, "TurnTimeoutError", None)
mid = getattr(api, "TurnTimeoutError", None)
if top is None or mid is None or not (top is mid is existing):
    print(f"BUG: openminion.TurnTimeoutError={top!r} openminion.api.TurnTimeoutError={mid!r} turns={existing!r}")
    sys.exit(1)
print(f"FIXED: openminion.TurnTimeoutError is api.turns.TurnTimeoutError ({existing.__module__})")
sys.exit(0)
