"""#376 @tool fails when the module uses `from __future__ import annotations` with Annotated/Field args.

Bug signal: building the JSON schema of an @tool whose parameter is `Annotated[int, Field(description=...)]`
in a module with the future import raises (args model "not fully defined") or loses the description.
Fixed: the schema builds and `days` carries description "Look-back days" and default 2.
Fix PR: #383 (merged 2026-10-24).
Source: written from fix PR 383 tests (issue repro).
"""
from __future__ import annotations

import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from typing import Annotated

from pydantic import Field

from openminion import tool


@tool
def plain(days: int = 2) -> str:
    return f"days={days}"


@tool
def annotated(days: Annotated[int, Field(description="Look-back days")] = 2) -> str:
    return f"days={days}"


plain.tool_args_model.model_json_schema()  # control: must always work
try:
    prop = annotated.tool_args_model.model_json_schema()["properties"]["days"]
except Exception as exc:  # the bug is exactly this raise
    print(f"BUG: annotated schema raised {type(exc).__name__}: {str(exc).splitlines()[0][:150]}")
    sys.exit(1)
if prop.get("description") != "Look-back days" or prop.get("default") != 2:
    print(f"BUG: days schema lost Field metadata: {prop}")
    sys.exit(1)
print(f"FIXED: days schema = {prop}")
sys.exit(0)
