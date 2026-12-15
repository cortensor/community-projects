"""#475 @tool silently drops Field(default=...) inside Annotated when the parameter has no Python default.

Bug signal: for `x: Annotated[int, Field(default=5)]` the args model marks x required and handler({}) fails.
Fixed: x is optional and handler({}) returns 5.
Fix PR: #500/#501/#505 (merged 2026-11-01..04).
Source: written from fix PR 501 tests (issue repro).
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from typing import Annotated

from pydantic import Field, ValidationError

from openminion import tool


@tool
def a(x: Annotated[int, Field(default=5, description="x")]) -> int:
    return x


required = a.tool_decl.args_model.model_fields["x"].is_required()
try:
    out = a.tool_decl.handler({})
except ValidationError as exc:
    out = f"ValidationError: {str(exc).splitlines()[0]}"
if required or out != 5:
    print(f"BUG: x required={required}, handler({{}}) -> {out!r}")
    sys.exit(1)
print(f"FIXED: x optional, handler({{}}) -> {out!r}")
sys.exit(0)
