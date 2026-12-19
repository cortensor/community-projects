"""#639: the label tracks #794 (classify a denial from the producer's explicit facts).

Bug signal: a failed result whose producer set denial_source="budget"/blocked_kind="policy_denied" but whose
error_code is not one of the legacy strings is stamped state="error". Fixed: "denied". Controls: legacy
policy_denied code -> denied, NOT_FOUND -> error, success -> ok. A non-string denial_source must not raise.
"""
import os
import sys
import time
import traceback

sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

import openminion.modules.tool.registry  # noqa: F401  (executor alone hits a circular import, per #639 acceptance note)
from openminion.modules.tool.base import ToolExecutionResult
from openminion.modules.tool.executor import _stamp_execution_facts


def state(ok, data):
    return _stamp_execution_facts(ToolExecutionResult(tool_name="t", ok=ok, content="", data=data),
                                  started_at=time.time()).state


controls = {
    "success": state(True, {}),
    "legacy": state(False, {"error_code": "policy_denied"}),
    "ordinary": state(False, {"error_code": "NOT_FOUND"}),
}
if controls != {"success": "ok", "legacy": "denied", "ordinary": "error"}:
    print(f"controls failed: {controls}")
    sys.exit(3)
explicit = {
    "budget": state(False, {"error_code": "tool_budget_exhausted", "denial_source": "budget"}),
    "blocked_kind": state(False, {"error_code": "blocked", "blocked_kind": "policy_denied"}),
}
if all(s == "denied" for s in explicit.values()):
    unhashable = state(False, {"error_code": "NOT_FOUND", "denial_source": []})
    if unhashable != "error":
        print(f"unexpected: non-string denial_source -> {unhashable}")
        sys.exit(3)
    print(f"FIXED: explicit facts -> {explicit}; controls {controls}")
    sys.exit(0)
if all(s == "error" for s in explicit.values()):
    print(f"BUG: explicit denial facts stamped {explicit}")
    sys.exit(1)
print(f"unexpected mixed result {explicit}")
sys.exit(3)
