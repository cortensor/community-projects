"""Staged proposals and the WRITE_SAFE / ActionPolicy / approval_callback gate.

The gated-write tests drive a real ``Agent.run`` against a scripted mock
provider, so the thing under test is OpenMinion's own policy decision
(REQUIRE_CONFIRMATION -> approval_callback) and not a re-implementation of it.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "probes"))

from mock_provider import MockProvider  # noqa: E402
from openminion import Agent, APIRuntime  # noqa: E402

from issue_radar.models import IssueSnapshot, TriageDecision  # noqa: E402
from issue_radar.proposals import (  # noqa: E402
    GATED_TOOLS,
    ApprovalGate,
    stage_decision_proposals,
)
from issue_radar.signals import IssueIndex  # noqa: E402
from issue_radar.store import Store  # noqa: E402
from issue_radar.tools import TriageContext, build_triage_tools  # noqa: E402

REPO_ROOT = Path(__file__).resolve().parents[1]

BASE_CONFIG: dict = {
    "providers": {
        "openai": {
            "model": "probe-model",
            "base_url": "http://127.0.0.1:9/v1",
            "api_key": "probe",
            "timeout_seconds": 15,
        }
    },
    "agents": {"default": {"provider": "openai", "default_channel": "console"}},
    "runtime": {"log_level": "ERROR", "memory_enabled": False},
}


def action_policy() -> dict:
    """The shipped action policy from config/agents.json."""

    payload = json.loads((REPO_ROOT / "config" / "agents.json").read_text(encoding="utf-8"))
    return payload["agents"]["default"]["action_policy"]


def make_issue(number: int = 1) -> IssueSnapshot:
    return IssueSnapshot(
        repo="o/r",
        number=number,
        title=f"Issue {number} about runtime",
        body="steps to reproduce",
        updated_at="2026-12-01T00:00:00Z",
    )


def make_decision(number: int = 1, category: str = "bug") -> TriageDecision:
    return TriageDecision(
        number=number,
        category=category,  # type: ignore[arg-type]
        severity="P2",
        area="runtime",
        confidence=0.8,
        rationale="because the traceback points at the runtime",
        suggested_reply="Thanks for the report — we can reproduce this and will take a look.",
    )


def make_context(
    tmp_path: Path, *, numbers=(1,), include_apply: bool = True
) -> tuple[TriageContext, Store, list]:
    issues = [make_issue(number) for number in numbers]
    store = Store(tmp_path / "s.db")
    store.upsert_issues(issues)
    ctx = TriageContext(
        repo="o/r",
        issues={issue.number: issue for issue in issues},
        index=IssueIndex(issues),
        store=store,
        run_id="r1",
        pending_numbers=list(numbers),
        allow_apply=include_apply,
        out_dir=tmp_path / "artifacts",
    )
    return ctx, store, build_triage_tools(ctx, include_apply=include_apply)


def tool_by_name(tools: list, name: str):
    return next(tool for tool in tools if tool.tool_decl.name == name)


# -- staging --------------------------------------------------------------
def test_submit_triage_stages_proposals_and_applies_nothing(tmp_path: Path) -> None:
    ctx, store, tools = make_context(tmp_path, include_apply=False)
    submit = tool_by_name(tools, "submit_triage")
    message = submit([make_decision(1)])
    assert "staged proposals" in message
    assert ctx.applied == []
    proposals = store.proposals_for("o/r")
    assert {p.kind for p in proposals} == {"label", "reply_draft", "send_reply"}
    assert all(p.status == "staged" for p in proposals)
    label = next(p for p in proposals if p.kind == "label")
    reply = next(p for p in proposals if p.kind == "reply_draft")
    assert label.payload == {"label": "bug"}
    assert reply.payload["body"].startswith("Thanks for the report")


def test_gated_write_tools_exist_only_with_apply_and_declare_write_safe(tmp_path: Path) -> None:
    _, _, plain = make_context(tmp_path, include_apply=False)
    assert {t.tool_decl.name for t in plain} == {"submit_triage"}

    _, _, gated = make_context(tmp_path, include_apply=True)
    names = {t.tool_decl.name for t in gated}
    assert names == {"submit_triage", "propose_label", *GATED_TOOLS}
    for name in GATED_TOOLS:
        decl = tool_by_name(gated, name).tool_decl
        assert decl.min_scope == "WRITE_SAFE"
        assert decl.idempotent is False
    assert tool_by_name(gated, "apply_label").tool_decl.dangerous is True


def test_shipped_config_asks_a_human_for_every_gated_write() -> None:
    rules = {r["match"]["tool_name"]: r["mode"] for r in action_policy()["rules"]}
    for name in GATED_TOOLS:
        assert rules.get(name) == "ask", name
    assert rules.get("submit_triage") == "auto"
    assert rules.get("propose_label") == "auto"


def test_propose_label_only_stages_its_proposal(tmp_path: Path) -> None:
    ctx, store, tools = make_context(tmp_path, include_apply=True)
    propose = tool_by_name(tools, "propose_label")
    message = propose(1, "bug")
    assert message.startswith("staged label 'bug' for #1")
    assert ctx.applied == []
    proposal = next(p for p in store.proposals_for("o/r") if p.kind == "label")
    assert proposal.status == "staged"
    with pytest.raises(ValueError, match="unknown label"):
        propose(1, "good first issue")


def test_a_denied_proposal_is_reopened_when_staged_again(tmp_path: Path) -> None:
    store = Store(tmp_path / "s.db")
    issue = make_issue(1)
    store.upsert_issues([issue])
    first = stage_decision_proposals(
        store, repo="o/r", issue=issue, decision=make_decision(1), run_id="r1"
    )[0]
    store.update_proposal(first.proposal_id, status="denied", reason="operator said no")
    again = stage_decision_proposals(
        store, repo="o/r", issue=issue, decision=make_decision(1), run_id="r2"
    )[0]
    assert again.proposal_id == first.proposal_id
    assert store.proposal(first.proposal_id).status == "staged"


# -- the real OpenMinion gate --------------------------------------------
def _run_gated_turn(
    tmp_path: Path,
    *,
    gated_calls: list[tuple[str, str]],
    approve,
    use_callback: bool = True,
):
    """Run one Agent turn whose scripted model asks for the gated calls in order.

    ``gated_calls`` is a list of (tool_name, proposal_id). The scripted model
    makes the first call on the triage request and each next call after the
    previous tool result came back.
    """

    ctx, store, tools = make_context(tmp_path, numbers=(1, 2), include_apply=True)
    gate_log: list[tuple[str, str, str]] = []

    def operator(tool_name: str, payload: dict, approval_id: str) -> bool:
        gate_log.append((tool_name, str(payload.get("proposal_id")), approval_id))
        return bool(approve(len(gate_log)))

    gate = ApprovalGate(store, operator=operator, echo=lambda *_: None)

    def call(index: int) -> dict:
        tool_name, proposal_id = gated_calls[index]
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": f"call-{index + 1}",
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
            if len(tool_messages) <= len(gated_calls) - 1 and names:
                return call(len(tool_messages))
            return {"role": "assistant", "content": "done"}
        if names and "BATCH BRIEFS" in json.dumps(messages):
            return call(0)
        return {"role": "assistant", "content": "ok"}

    with MockProvider(responder=responder) as mock:
        config = json.loads(json.dumps(BASE_CONFIG))
        config["providers"]["openai"]["base_url"] = mock.base_url
        config["agents"]["default"]["action_policy"] = action_policy()
        config_path = tmp_path / "agents.json"
        config_path.write_text(json.dumps(config), encoding="utf-8")
        runtime = APIRuntime.from_config_path(str(config_path), data_root=str(tmp_path / "data"))
        try:
            with Agent(
                runtime=runtime,
                agent_id="default",
                instructions="Triage",
                tools=tools,
                session_id="gate-test",
            ) as agent:
                kwargs = {"approval_callback": gate} if use_callback else {}
                result = agent.run(
                    "Triage #1\n\n===== BATCH BRIEFS =====\n#1",
                    timeout_seconds=60,
                    **kwargs,
                )
        finally:
            runtime.close()
        requests = mock.requests
    return ctx, store, gate_log, str(getattr(result, "text", result)), requests


def _stage_label(tmp_path: Path, number: int) -> tuple[TriageContext, Store, list, str]:
    ctx, store, tools = make_context(tmp_path, numbers=(1, 2), include_apply=True)
    for n in (1, 2):
        decision = make_decision(n, category="bug" if n == 1 else "feature")
        stage_decision_proposals(
            store, repo="o/r", issue=ctx.issues[n], decision=decision, run_id="r1"
        )
    labels = [p for p in store.proposals_for("o/r") if p.kind == "label"]
    label = next(p for p in labels if p.number == number)
    return ctx, store, tools, label.proposal_id


def test_deny_stops_the_write_and_marks_the_proposal_denied(tmp_path: Path) -> None:
    _, _, _, pid = _stage_label(tmp_path, 1)
    ctx, store, gate_log, text, requests = _run_gated_turn(
        tmp_path, gated_calls=[("apply_label", pid)], approve=lambda n: False
    )
    assert gate_log and gate_log[0][0] == "apply_label"
    assert store.proposal(pid).status == "denied"
    assert ctx.applied == []
    assert "Confirmation denied" in text
    assert any(a.decision == "deny" and a.proposal_id == pid for a in store.approvals())
    assert store.proposal(pid).decided_at
    assert store.proposal(pid).approval_id


def test_allow_once_applies_one_write_and_the_next_write_asks_again(tmp_path: Path) -> None:
    _, store, _, first_pid = _stage_label(tmp_path, 1)
    second_label = next(
        p for p in store.proposals_for("o/r")
        if p.kind == "label" and p.proposal_id != first_pid
    )
    ctx, store, gate_log, text, requests = _run_gated_turn(
        tmp_path,
        gated_calls=[("apply_label", first_pid), ("apply_label", second_label.proposal_id)],
        approve=lambda n: n == 1,
    )
    assert [entry[1] for entry in gate_log] == [first_pid, second_label.proposal_id]
    assert store.proposal(first_pid).status == "applied"
    assert store.proposal(second_label.proposal_id).status == "denied"
    assert ctx.applied == [
        {"number": "1", "label": "bug", "proposal_id": first_pid}
    ]
    decisions = [a.decision for a in reversed(store.approvals())]
    assert decisions == ["allow_once", "deny"]
    assert "Confirmation denied" in text


def test_without_an_approval_callback_nothing_is_applied(tmp_path: Path) -> None:
    _, _, _, pid = _stage_label(tmp_path, 1)
    ctx, store, gate_log, text, requests = _run_gated_turn(
        tmp_path, gated_calls=[("apply_label", pid)], approve=lambda n: True, use_callback=False
    )
    assert gate_log == []
    assert store.proposal(pid).status == "staged"
    assert ctx.applied == []
    assert "confirmation required" in text.lower()
    assert store.approvals() == []


# -- the handlers themselves (defence in depth) ---------------------------
def _approve(store: Store, tool_name: str, proposal_id: str, approval_id: str = "appr-test") -> None:
    """Record an allow-once answer the way OpenMinion's approval_callback does."""

    gate = ApprovalGate(store, operator=lambda *_: True, echo=lambda *_: None)
    assert gate(tool_name, {"proposal_id": proposal_id}, approval_id) is True


def test_write_reply_draft_writes_a_local_file_only(tmp_path: Path) -> None:
    ctx, store, tools, reply_pid, _ = _stage_reply(tmp_path)
    _approve(store, "write_reply_draft", reply_pid)
    writer = tool_by_name(tools, "write_reply_draft")
    message = writer(reply_pid)
    assert "nothing was posted" in message
    draft = tmp_path / "artifacts" / "replies" / f"{reply_pid}.md"
    assert draft.exists()
    body = draft.read_text(encoding="utf-8")
    assert "Thanks for the report" in body
    assert "never posts to GitHub" in body
    assert store.proposal(reply_pid).status == "applied"


def test_send_reply_writes_the_outbox_entry(tmp_path: Path) -> None:
    ctx, store, tools, _, send_pid = _stage_reply(tmp_path)
    _approve(store, "send_reply", send_pid)
    sender = tool_by_name(tools, "send_reply")
    message = sender(send_pid)
    assert "does not post to GitHub" in message
    outbox = tmp_path / "artifacts" / "outbox" / f"{send_pid}.md"
    assert outbox.exists()
    assert "Ready-to-paste outbox entry" in outbox.read_text(encoding="utf-8")
    assert store.proposal(send_pid).status == "applied"


def test_handlers_refuse_a_staged_proposal_without_an_allow_once_approval(tmp_path: Path) -> None:
    """A direct call that bypasses the runtime gate cannot apply a proposal."""

    ctx, store, tools, reply_pid, send_pid = _stage_reply(tmp_path)
    label_pid = next(p.proposal_id for p in store.proposals_for("o/r") if p.kind == "label")
    for tool_name, pid in (
        ("apply_label", label_pid),
        ("write_reply_draft", reply_pid),
        ("send_reply", send_pid),
    ):
        tool = tool_by_name(tools, tool_name)
        with pytest.raises(ValueError, match="no allow-once approval"):
            tool(pid)
        assert store.proposal(pid).status == "staged"
    assert ctx.applied == []

    # An approval recorded for a different tool does not authorise this handler.
    _approve(store, "apply_label", reply_pid, "wrong-tool")
    with pytest.raises(ValueError, match="no allow-once approval"):
        tool_by_name(tools, "write_reply_draft")(reply_pid)


def _stage_reply(tmp_path: Path) -> tuple[TriageContext, Store, list, str, str]:
    ctx, store, tools = make_context(tmp_path, include_apply=True)
    issue = ctx.issues[1]
    proposals = stage_decision_proposals(
        store, repo="o/r", issue=issue, decision=make_decision(1), run_id="r1"
    )
    reply = next(p for p in proposals if p.kind == "reply_draft")
    send = next(p for p in proposals if p.kind == "send_reply")
    return ctx, store, tools, reply.proposal_id, send.proposal_id


def test_a_gated_handler_refuses_a_denied_or_wrong_kind_proposal(tmp_path: Path) -> None:
    ctx, store, tools, reply_pid, _ = _stage_reply(tmp_path)
    applier = tool_by_name(tools, "apply_label")
    with pytest.raises(ValueError, match="not label"):
        applier(reply_pid)

    label_pid = next(
        p.proposal_id for p in store.proposals_for("o/r") if p.kind == "label"
    )
    store.update_proposal(label_pid, status="denied", reason="operator said no")
    with pytest.raises(ValueError, match="denied"):
        applier(label_pid)


def test_workflow_approval_callback_is_the_gate(tmp_path: Path) -> None:
    from issue_radar.github import GitHubClient
    from issue_radar.workflow import RadarWorkflow

    store = Store(tmp_path / "s.db")
    issue = make_issue(1)
    store.upsert_issues([issue])
    label = stage_decision_proposals(
        store, repo="o/r", issue=issue, decision=make_decision(1), run_id="r1"
    )[0]

    seen: list[tuple[str, str]] = []

    def operator(name: str, payload: dict, approval_id: str) -> bool:
        seen.append((name, approval_id))
        return True

    workflow = RadarWorkflow(
        config_path=str(REPO_ROOT / "config" / "agents.json"),
        repo="o/r",
        store=store,
        client=GitHubClient(tmp_path / "cache"),
        out_dir=tmp_path / "artifacts",
        approval=operator,
        echo=lambda *_: None,
    )
    assert workflow._approval_callback("apply_label", {"proposal_id": label.proposal_id}, "a-1") is True
    assert seen == [("apply_label", "a-1")]
    approvals = store.approvals()
    assert approvals[0].decision == "allow_once"
    assert approvals[0].proposal_id == label.proposal_id

    # No operator configured -> deny, and the proposal is marked denied.
    other = stage_decision_proposals(
        store, repo="o/r", issue=issue, decision=make_decision(1), run_id="r2"
    )
    strict = RadarWorkflow(
        config_path=str(REPO_ROOT / "config" / "agents.json"),
        repo="o/r",
        store=store,
        client=GitHubClient(tmp_path / "cache"),
        out_dir=tmp_path / "artifacts",
        approval=None,
        echo=lambda *_: None,
    )
    target = next(p for p in other if p.kind == "send_reply")
    assert strict._approval_callback("send_reply", {"proposal_id": target.proposal_id}, "a-2") is False
    assert store.proposal(target.proposal_id).status == "denied"
