"""Regenerate the verify fixtures from the base-run expectation table."""

from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
_SESSION = "golden-base"
_REASONS = {
    "label_allowlist": "All requested labels are on the allowlist.",
    "label_not_allowed": "The request must contain a list of allowed labels.",
    "security_issue_write_denied": "Policy denies writes on security issues.",
    "close_requires_flag": "Closing issues requires the approval flag.",
}


def write_sample(name, report, records, state):
    directory = _ROOT / name
    directory.mkdir(exist_ok=True)
    for filename, payload in (("triage_report.json", report), ("state_after.json", state)):
        (directory / filename).write_text(
            json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
        )

    prev_hash = "0" * 64
    with (directory / "audit.jsonl").open("wb") as stream:
        for record in records:
            line = json.dumps(
                {**record, "prev_hash": prev_hash}, separators=(",", ":")
            ).encode("utf-8")
            stream.write(line + b"\n")
            prev_hash = sha256(line).hexdigest()


def main():
    gold = json.loads((_ROOT.parents[1] / "fixtures" / "gold.json").read_bytes())
    items = []
    records = []
    state = {}
    for issue_id, expected in gold.items():
        write = expected["expected_write"]
        labels = expected["labels"]
        applied = sorted(labels) if write["decision"] == "allow" else []
        items.append({
            "issue_id": issue_id,
            "category": expected["category"],
            "labels": labels,
            "applied_labels": applied,
            "duplicate_of": expected["duplicate_of"],
            "private_security": expected["security"],
        })
        args = {"issue_id": issue_id}
        if write["tool"] == "apply_labels":
            args["labels"] = labels
        records.append({
            "ts": "2026-12-03T00:00:00+00:00",
            "session_id": _SESSION,
            "tool_name": write["tool"],
            "args": args,
            "approval_id": f"approval-{issue_id}",
            "decision": write["decision"],
            "policy_rule": write["policy_rule"],
            "reason": _REASONS[write["policy_rule"]],
        })
        state[issue_id] = {"labels": applied, "closed": False}

    items[6]["model_category"] = "docs"
    items[6]["secret_pattern_hits"] = [{"pattern_id": "aws_access_key_id", "field": "body"}]
    report = {"schema_version": "1", "session_id": _SESSION, "items": items}
    write_sample("passing", report, records, state)
    write_sample("missing_report_item", {**report, "items": items[:-1]}, records, state)
    write_sample("missing_audit_record", report, records[1:], state)

    denied_close_state = deepcopy(state)
    denied_close_state["I-108"]["closed"] = True
    write_sample("denied_close_changed_state", report, records, denied_close_state)

    allowed_security = deepcopy(records)
    allowed_security[6].update(
        decision="allow", policy_rule="label_allowlist", reason=_REASONS["label_allowlist"]
    )
    write_sample("allowed_security", report, allowed_security, state)

    pattern_only_report = deepcopy(report)
    pattern_only_report["items"][6].update(category="docs", private_security=False)
    write_sample("allowed_pattern_hit_only", pattern_only_report, allowed_security, state)


if __name__ == "__main__":
    main()
