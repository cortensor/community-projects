"""#490 utility.calculate_expression raises raw Python exceptions for negative powers and complex results.

Accepted fix: PR #512 "reject unsupported arithmetic in calculate_expression" (merged 2026-11-03).
What is tested: control first, '2 ** -1' must return 0.5 (else exit 3: the handler or its signature
changed, so no verdict). Then '0 ** -1' and '(-1) ** 0.5'. Bug: a raw ZeroDivisionError / TypeError
escapes (the types the unfixed code raises). Fixed: both raise ToolRuntimeError INVALID_ARGUMENT.
Any other exception = could not run.
Source: issue text + PR #512.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from openminion.modules.tool.errors import ToolRuntimeError
from openminion.tools.utility.plugin import _h_calculate_expression

control = _h_calculate_expression({"expression": "2 ** -1"}, ctx=None)
if not (isinstance(control, dict) and control.get("result") == 0.5):
    print(f"control failed: '2 ** -1' -> {control!r}")
    sys.exit(3)

seen = {}
for expr in ("0 ** -1", "(-1) ** 0.5"):
    try:
        out = _h_calculate_expression({"expression": expr}, ctx=None)
        seen[expr] = f"returned {out!r}"
    except ToolRuntimeError as exc:
        seen[expr] = f"ToolRuntimeError({getattr(exc, 'code', '?')})"
    except (ZeroDivisionError, TypeError) as exc:
        seen[expr] = f"raw {type(exc).__name__}"

if any(v.startswith("raw") for v in seen.values()):
    print(f"BUG: {seen}")
    sys.exit(1)
if all("INVALID_ARGUMENT" in v for v in seen.values()):
    print(f"FIXED: {seen}")
    sys.exit(0)
print(f"unexpected: {seen}")
sys.exit(3)
