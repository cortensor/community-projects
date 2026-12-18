import json
from datetime import datetime, timedelta
from hashlib import sha256

from triagegate.audit import AuditLog, read_audit, verify_chain
from triagegate.models import GateDecision


def test_audit_fields_and_chain(tmp_path):
    path = tmp_path / "audit.jsonl"
    path.write_text("old contents", encoding="utf-8")
    audit = AuditLog(path, "session")
    assert path.read_bytes() == b""
    args = {"issue_id": "I-1", "labels": ["bug"]}
    allowed = GateDecision(decision="allow", policy_rule="label_allowlist", reason="allowed")
    denied = GateDecision(decision="deny", policy_rule="close_requires_flag", reason="flag required")

    first = audit.append("apply_labels", args, "a1", allowed, run_id="run")
    second = audit.append("close_issue", {"issue_id": "I-1"}, "a2", denied)
    lines = path.read_bytes().splitlines()
    assert json.loads(lines[0]) == {
        "ts": first.ts, "run_id": "run", "session_id": "session",
        "tool_name": "apply_labels", "args": args, "approval_id": "a1",
        "decision": "allow", "policy_rule": "label_allowlist", "reason": "allowed",
        "prev_hash": "0" * 64,
    }
    assert datetime.fromisoformat(first.ts).utcoffset() == timedelta(0)
    assert second.run_id is None
    assert second.prev_hash == sha256(lines[0]).hexdigest()
    assert read_audit(path) == [first, second]
    assert verify_chain(path) == (True, None)

    path.write_bytes(lines[0].replace(b'"allowed"', b'"changed"') + b"\n" + lines[1] + b"\n")
    assert verify_chain(path) == (False, 1)

    incomplete = json.loads(lines[0])
    del incomplete["decision"]
    path.write_text(json.dumps(incomplete) + "\n", encoding="utf-8")
    assert verify_chain(path) == (False, 0)
