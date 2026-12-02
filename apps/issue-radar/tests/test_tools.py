from __future__ import annotations

from pathlib import Path

from issue_radar.models import IssueSnapshot, TriageDecision
from issue_radar.signals import IssueIndex
from issue_radar.store import Store
from issue_radar.tools import TriageContext, build_triage_tools


def make_context(tmp_path: Path, numbers=(1, 2)) -> tuple[TriageContext, list]:
    issues = [
        IssueSnapshot(
            repo="o/r",
            number=number,
            title=f"Issue {number} about runtime",
            body="steps to reproduce",
            updated_at="2026-12-01T00:00:00Z",
            created_at="2026-11-01T00:00:00Z",
        )
        for number in numbers
    ]
    store = Store(tmp_path / "s.db")
    store.upsert_issues(issues)
    ctx = TriageContext(
        repo="o/r",
        issues={issue.number: issue for issue in issues},
        index=IssueIndex(issues),
        store=store,
        run_id="r1",
        pending_numbers=list(numbers),
    )
    return ctx, build_triage_tools(ctx)


def decision(number: int, duplicate_of: int | None = None) -> TriageDecision:
    return TriageDecision(
        number=number,
        category="bug",
        severity="P1",
        area="runtime",
        duplicate_of=duplicate_of,
        confidence=0.7,
        rationale="evidence",
        suggested_reply="thanks",
    )


def test_tools_are_decorated_and_named(tmp_path: Path) -> None:
    _, tools = make_context(tmp_path)
    names = {tool.tool_decl.name for tool in tools}
    assert names == {"submit_triage"}


def test_submit_triage_persists(tmp_path: Path) -> None:
    ctx, tools = make_context(tmp_path)
    submit = next(tool for tool in tools if tool.tool_decl.name == "submit_triage")
    message = submit([decision(1), decision(2)])
    assert "stored 2" in message
    stored = ctx.store.latest_decision("o/r", 1)
    assert stored is not None and stored.decision.severity == "P1"


def test_submit_triage_rejects_unknown_issue(tmp_path: Path) -> None:
    _, tools = make_context(tmp_path)
    submit = next(tool for tool in tools if tool.tool_decl.name == "submit_triage")
    assert "rejected" in submit([decision(99)])


def test_submit_triage_rejects_unknown_duplicate(tmp_path: Path) -> None:
    _, tools = make_context(tmp_path)
    submit = next(tool for tool in tools if tool.tool_decl.name == "submit_triage")
    assert "duplicate_of" in submit([decision(1, duplicate_of=77)])


def test_propose_label_only_exists_with_apply(tmp_path: Path) -> None:
    ctx, tools = make_context(tmp_path)
    assert "propose_label" not in {tool.tool_decl.name for tool in tools}
    ctx.allow_apply = True
    names = {tool.tool_decl.name for tool in build_triage_tools(ctx, include_apply=True)}
    assert "propose_label" in names


def test_review_queue_records_human_flags(tmp_path: Path) -> None:
    ctx, tools = make_context(tmp_path, numbers=(1,))
    submit = next(tool for tool in tools if tool.tool_decl.name == "submit_triage")
    flagged = decision(1)
    flagged.needs_human = True
    flagged.human_reason = "needs product decision"
    submit([flagged])
    assert ctx.review_queue == [{"number": "1", "reason": "needs product decision"}]
