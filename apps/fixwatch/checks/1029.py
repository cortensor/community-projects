"""#1029 cli(timeline): build_timeline does not project durable approval.requested / approval.resolved events.

Bug signal: build_timeline emits kind="event" for approval.requested/approval.resolved.
Fixed: both are projected as kind="approval".
Source: reporter's snippet adapted.
"""
import sys

from openminion.cli.presentation.session_timeline import build_timeline
from openminion.modules.storage.runtime.session_store import EventRecord

base = {"approval_id": "apr-1", "session_id": "sess-1", "trace_id": "trace-1", "agent_id": "cordoctor",
        "tool_name": "apply_workspace_remediation", "consent_preview": "Write agents.json"}
events = [
    EventRecord(id=1, session_id="sess-1", event_type="approval.requested",
                payload={**base, "phase": "requested", "requested_at": "2026-12-06T10:00:00Z",
                         "expires_at": "2026-12-06T10:05:00Z"},
                created_at="2026-12-06T10:00:00Z", canonical_event_id="approval:apr-1:requested"),
    EventRecord(id=2, session_id="sess-1", event_type="approval.resolved",
                payload={**base, "phase": "resolved", "decision": "allow_once", "outcome": "applied",
                         "resolved_at": "2026-12-06T10:00:05Z", "live": True},
                created_at="2026-12-06T10:00:05Z", canonical_event_id="approval:apr-1:resolved"),
]
kinds = {e.event_type: e.kind for e in build_timeline(events=events)}
if all(kinds.get(t) == "approval" for t in ("approval.requested", "approval.resolved")):
    print(f"FIXED: kinds={kinds}")
    sys.exit(0)
print(f"BUG: kinds={kinds}")
sys.exit(1)
