#!/usr/bin/env python3
"""Offline approval-gate demo -> the interactive single-file dashboard.

No network, no API key. It puts three real things into one SQLite store:

1. the three decisions the recorded free-tier run stored on 2026-12-11
   (``evidence/outcome/audit-decisions.json``: #922 from the model, #905 and
   #913 as transparent fallbacks);
2. the label, reply-draft and send-reply proposals that ``submit_triage``
   stages for #922 (staged — nothing applied by triage);
3. one real OpenMinion 0.1.27 round-trip through ActionPolicy and the
   approval_callback for each gated write the scripted model asks for:

   ==================  ============  ==========================
   gated tool          operator      resulting proposal state
   ==================  ============  ==========================
   apply_label         allow_once    applied (label plan)
   write_reply_draft   allow_once    applied (replies/*.md)
   send_reply          deny          denied  (handler never ran)
   ==================  ============  ==========================

Then it renders the single-file dashboard (``docs/index.html`` by default) from
that store. Everything on the page comes from the store rows this run wrote.

    PYTHONPATH=src:probes .venv/bin/python scripts/demo_gate.py
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "probes"))

from mock_provider import MockProvider  # noqa: E402
from openminion import Agent, APIRuntime  # noqa: E402

from issue_radar.dashboard import payload_from_store, render_dashboard  # noqa: E402
from issue_radar.models import IssueSnapshot, RunRecord, TriageDecision, utc_now  # noqa: E402
from issue_radar.proposals import (  # noqa: E402
    ApprovalGate,
    stage_decision_proposals,
)
from issue_radar.signals import IssueIndex  # noqa: E402
from issue_radar.store import Store  # noqa: E402
from issue_radar.tools import TriageContext, build_triage_tools  # noqa: E402


def load_inputs() -> tuple[list[IssueSnapshot], list[dict]]:
    snapshot = json.loads((ROOT / "examples" / "snapshot.json").read_text(encoding="utf-8"))
    recorded = json.loads(
        (ROOT / "evidence" / "outcome" / "audit-decisions.json").read_text(encoding="utf-8")
    )
    wanted = {item["decision"]["number"] for item in recorded["decisions"]}
    issues = [
        IssueSnapshot.model_validate(item)
        for item in snapshot["issues"]
        if item.get("number") in wanted
    ]
    return issues, recorded["decisions"]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "index.html")
    parser.add_argument("--db", type=Path, default=ROOT / "var" / "gate-demo.db")
    args = parser.parse_args()

    repo = "openminion/openminion"
    issues, recorded = load_inputs()
    args.db.parent.mkdir(parents=True, exist_ok=True)
    if args.db.exists():
        args.db.unlink()
    store = Store(args.db)
    store.upsert_issues(issues)
    by_number = {issue.number: issue for issue in issues}

    for item in recorded:
        decision = TriageDecision.model_validate(item["decision"])
        store.record_decision(
            by_number[decision.number],
            decision,
            run_id=item["run"],
            source=item["source"],
        )

    model_item = next(item for item in recorded if item["source"] == "model")
    decision_922 = TriageDecision.model_validate(model_item["decision"])
    staged = stage_decision_proposals(
        store, repo=repo, issue=by_number[922], decision=decision_922, run_id="approval-gate-demo"
    )
    label_pid = next(p.proposal_id for p in staged if p.kind == "label")
    reply_pid = next(p.proposal_id for p in staged if p.kind == "reply_draft")
    send_pid = next(p.proposal_id for p in staged if p.kind == "send_reply")

    run = RunRecord(
        run_id="approval-gate-demo",
        repo=repo,
        kind="triage",
        started_at=utc_now(),
        model="scripted-mock (offline gate demo)",
        session_id="issue-radar-gate-demo",
    )
    store.start_run(run)

    ctx = TriageContext(
        repo=repo,
        issues=by_number,
        index=IssueIndex(issues),
        store=store,
        run_id=run.run_id,
        pending_numbers=sorted(by_number),
        allow_apply=True,
        out_dir=ROOT / "artifacts" / "gate-demo",
    )

    plan = [
        ("apply_label", label_pid, True),
        ("write_reply_draft", reply_pid, True),
        ("send_reply", send_pid, False),
    ]
    answers = iter(plan)
    asked: list[tuple[str, str, str]] = []

    def operator(tool_name: str, payload: dict, approval_id: str) -> bool:
        entry = next(answers)
        assert entry[0] == tool_name, (entry, tool_name)
        asked.append((tool_name, str(payload.get("proposal_id")), approval_id))
        return entry[2]

    gate = ApprovalGate(store, operator=operator, echo=lambda *_: None)

    def call(index: int) -> dict:
        tool_name, proposal_id, _ = plan[index]
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": f"gate-call-{index + 1}",
                    "type": "function",
                    "function": {
                        "name": tool_name,
                        "arguments": json.dumps({"proposal_id": proposal_id}),
                    },
                }
            ],
        }

    def responder(payload: dict) -> dict:
        messages = payload.get("messages", [])
        tool_messages = [m for m in messages if m.get("role") == "tool"]
        names = [t["function"]["name"] for t in payload.get("tools", [])]
        if tool_messages:
            if len(tool_messages) <= len(plan) - 1 and names:
                return call(len(tool_messages))
            return {"role": "assistant", "content": "done"}
        if names and "BATCH BRIEFS" in json.dumps(messages):
            return call(0)
        return {"role": "assistant", "content": "ok"}

    config = json.loads((ROOT / "config" / "agents.json").read_text(encoding="utf-8"))
    with MockProvider(responder=responder) as mock:
        config["providers"]["openai"].update(
            {
                "model": "scripted-mock",
                "base_url": mock.base_url,
                "api_key": "offline",
                "timeout_seconds": 20,
            }
        )
        config["runtime"]["log_level"] = "ERROR"
        config["runtime"]["memory_enabled"] = False
        config_path = ROOT / "var" / "agents.gate-demo.json"
        config_path.write_text(json.dumps(config, indent=2), encoding="utf-8")
        runtime = APIRuntime.from_config_path(str(config_path), data_root=str(ROOT / "var" / "openminion-gate-demo"))
        try:
            with Agent(
                runtime=runtime,
                agent_id="default",
                instructions="Triage #922 and ask for the staged writes.",
                tools=build_triage_tools(ctx, include_apply=True),
                session_id="issue-radar-gate-demo",
            ) as agent:
                result = agent.run(
                    "Triage #922\n\n===== BATCH BRIEFS =====\n#922",
                    timeout_seconds=90,
                    approval_callback=gate,
                )
        finally:
            runtime.close()
        requests = len(mock.requests)

    run.status = "completed"
    run.finished_at = utc_now()
    run.tool_calls = len(asked)
    store.finish_run(run)

    print(f"scripted model turn: {requests} provider requests, {len(asked)} approval questions")
    for tool_name, proposal_id, approval_id in asked:
        proposal = store.proposal(proposal_id)
        print(f"  {tool_name:18} {proposal_id:22} {proposal.status:8} approval_id={approval_id}")
    print("turn text:", str(getattr(result, "text", result))[:120])

    reference = json.loads(
        (ROOT / "examples" / "reference-decisions.json").read_text(encoding="utf-8")
    )["decisions"]
    notes = [
        "Decisions #922 (model) and #905/#913 (transparent fallbacks) are the rows the recorded 2026-12-11 free-tier run stored (evidence/outcome/audit-decisions.json); #922 is from run 0423818bc1c7.",
        "Row-level provenance: the proposals and the approval trail for #922 come from run approval-gate-demo — one scripted mock-model turn on OpenMinion 0.1.27 through the shipped config/agents.json ActionPolicy (apply_label and write_reply_draft allowed once each, send_reply denied, its handler never ran). The Run column of the proposals table shows this.",
        "Triage stages proposals (status staged) and never applies them; nothing in Issue Radar posts to GitHub. Applying writes a local label-plan row or a file under artifacts/replies/ or artifacts/outbox/.",
        "The reference column is the hand-written reference decision set from examples/reference-decisions.json.",
    ]
    dashboard = payload_from_store(
        store,
        repo=repo,
        source=(
            "Rendered by scripts/demo_gate.py from a SQLite store: the recorded 2026-12-11 "
            "free-tier decisions (3 of the 12 snapshot issues: #922 model, #905/#913 fallback) "
            "+ the offline approval-gate demo (OpenMinion 0.1.27 ActionPolicy and "
            "approval_callback, scripted mock model). No network, no API key."
        ),
        reference=reference,
        notes=notes,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(render_dashboard(dashboard), encoding="utf-8")
    print(f"wrote {args.out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
