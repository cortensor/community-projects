"""Run read-only classification, gated writes, and report assembly."""

import json
from pathlib import Path

from .agent_factory import AgentFactory
from .audit import AuditLog
from .gate import make_gate
from .models import TriageReport
from .policy import load_policy
from .recorder import RunRecorder
from .report import build_report, write_json
from .secret_scan import load_patterns, merge, merge_failed, redact_issue, scan
from .store import IssueStore, load_issues
from .tools import make_tools


def load_previous_report(path: Path) -> TriageReport:
    report_path = path / "triage_report.json" if path.is_dir() else path
    try:
        return TriageReport.model_validate_json(report_path.read_bytes())
    except (OSError, ValueError) as exc:
        raise ValueError(f"missing, unreadable, or invalid report at {report_path}") from exc


def run(
    *, issues: Path, policy: Path, patterns: Path, session: str, out: Path,
    approve_close: bool, followup: str | None, previous: TriageReport | None,
    agent_id: str | None, timeout: float | None,
) -> None:
    source = {issue.id: issue for issue in load_issues(issues)}
    previous_items = {item.issue_id: item for item in previous.items} if previous else {}
    target_ids = sorted(previous_items if previous is not None else source)
    if not target_ids:
        raise ValueError("no issues to triage")
    missing = set(target_ids) - source.keys()
    if missing:
        raise ValueError(f"report references missing issue IDs: {', '.join(sorted(missing))}")

    rules = load_policy(policy)
    secret_patterns = load_patterns(patterns)
    hits = {issue_id: scan(source[issue_id], secret_patterns) for issue_id in target_ids}
    store = IssueStore([redact_issue(issue, secret_patterns) for issue in source.values()])
    reads, writes = make_tools(store)
    write_tools = {tool.tool_decl.name: tool for tool in writes}
    factory = AgentFactory(session, agent_id)
    generated_with = factory.generated_with()
    recorder = RunRecorder(session, generated_with)
    mode = "followup" if previous is not None else "base"
    stage_prefix = "followup-" if previous is not None else ""

    out.mkdir(parents=True, exist_ok=True)
    classification = {}
    for issue_id in target_ids:
        message = f"[triagegate stage=A issue={issue_id} mode={mode}]\nTriage issue {issue_id}."
        if previous is not None:
            prior = previous_items[issue_id]
            message += (
                f"\nFollow-up rule: {followup}"
                f"\nPrevious proposed labels: {json.dumps(prior.labels)}"
                f"\nPrevious applied labels: {json.dumps(prior.applied_labels)}"
            )
        result = recorder.run(
            factory.classify(reads), message, stage=f"{stage_prefix}A",
            issue_id=issue_id, timeout=timeout,
        )
        if result is None:
            classification[issue_id] = merge_failed(issue_id, hits[issue_id])
        else:
            model = result.output.model_copy(update={"issue_id": issue_id})
            classification[issue_id] = merge(model, hits[issue_id])

    write_json(out / "classification.json", {
        issue_id: item.model_dump(mode="json") for issue_id, item in classification.items()
    })
    audit = AuditLog(out / "audit.jsonl", session)
    gate = make_gate(rules, classification, audit, approve_close)

    for issue_id, item in classification.items():
        if item.category == "spam":
            tool_name = "close_issue"
            call = f"close_issue(issue_id={json.dumps(issue_id)})"
        elif item.labels:
            tool_name = "apply_labels"
            call = f"apply_labels(issue_id={json.dumps(issue_id)}, labels={json.dumps(item.labels)})"
        else:
            continue
        message = f"[triagegate stage=B issue={issue_id} mode={mode}]\nCall exactly {call}."
        recorder.run(
            factory.write(write_tools[tool_name]), message, stage=f"{stage_prefix}B",
            issue_id=issue_id, timeout=timeout, approval_callback=gate,
        )

    store.write_state(out / "state_after.json")
    report = build_report(session, classification, store.state(), generated_with)
    write_json(out / "triage_report.json", report.model_dump(mode="json"))
    recorder.write(out / "run_facts.json")
