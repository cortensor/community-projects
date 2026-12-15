"""#478: the label tracks #796 (record a security event only for a real policy decision).

The freshness-guard title bug was left unapproved by the maintainer (checks/not_in_wheel/478.py).
Bug signal: an ordinary failed tool result (NOT_FOUND, TIMEOUT, RATE_LIMITED, UPSTREAM_ERROR) is projected
as a policy_denied security event. Fixed: no event for those; a legacy policy_denied code still gives one.
Source: #796 acceptance comment (2026-11-19).
"""
import os
import sys
import traceback

sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from openminion.services.brain.post_execution.postprocess_metadata import _security_events_from_tool_results


def events(code):
    item = {"tool_name": "file.read", "call_id": f"c-{code}", "ok": False, "error_code": code, "data": {}}
    found, _ = _security_events_from_tool_results(tool_results_payload=[item])
    return [(e["event_kind"], e["source"]) for e in found]


control = events("policy_denied")
if control != [("policy_denied", "policy")]:
    print(f"control: legacy policy_denied code gave {control}")
    sys.exit(3)
ordinary = {code: events(code) for code in ("NOT_FOUND", "TIMEOUT", "RATE_LIMITED", "UPSTREAM_ERROR")}
wrong = {code: ev for code, ev in ordinary.items() if ev}
if not wrong:
    print(f"FIXED: ordinary failures give no security event; control={control}")
    sys.exit(0)
if all(ev == [("policy_denied", "policy")] for ev in wrong.values()):
    print(f"BUG: ordinary failures recorded as policy denials: {wrong}")
    sys.exit(1)
print(f"unexpected events: {wrong}")
sys.exit(3)
