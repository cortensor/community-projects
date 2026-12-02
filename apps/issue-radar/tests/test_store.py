from __future__ import annotations

from pathlib import Path

from issue_radar.models import IssueSnapshot, TriageDecision
from issue_radar.store import Store


def make_issue(number: int = 1, updated_at: str = "2026-12-01T00:00:00Z") -> IssueSnapshot:
    return IssueSnapshot(
        repo="o/r",
        number=number,
        title=f"Issue {number}",
        body="body",
        updated_at=updated_at,
        created_at="2026-11-01T00:00:00Z",
    )


def decision(number: int = 1, severity: str = "P2") -> TriageDecision:
    return TriageDecision(
        number=number,
        category="bug",
        severity=severity,  # type: ignore[arg-type]
        area="runtime",
        confidence=0.8,
        rationale="because",
        suggested_reply="thanks",
    )


def test_record_and_read_back(tmp_path: Path) -> None:
    store = Store(tmp_path / "s.db")
    issue = make_issue()
    store.upsert_issues([issue])
    store.record_decision(issue, decision(), run_id="r1")
    stored = store.latest_decision("o/r", 1)
    assert stored is not None
    assert stored.decision.severity == "P2"
    assert store.is_current(issue)


def test_new_revision_makes_issue_pending_again(tmp_path: Path) -> None:
    store = Store(tmp_path / "s.db")
    first = make_issue(updated_at="2026-12-01T00:00:00Z")
    store.upsert_issues([first])
    store.record_decision(first, decision(), run_id="r1")
    edited = make_issue(updated_at="2026-12-02T00:00:00Z")
    store.upsert_issues([edited])
    assert store.pending("o/r", [edited]) == [edited]
    assert store.is_current(edited) is False


def test_latest_decision_wins(tmp_path: Path) -> None:
    store = Store(tmp_path / "s.db")
    issue = make_issue()
    store.upsert_issues([issue])
    store.record_decision(issue, decision(severity="P3"), run_id="r1")
    store.record_decision(issue, decision(severity="P0"), run_id="r2")
    latest = store.latest_decision("o/r", 1)
    assert latest is not None and latest.decision.severity == "P0"
    assert len(store.decisions_for("o/r")) == 1


def test_runs_are_recorded(tmp_path: Path) -> None:
    from issue_radar.models import RunRecord

    store = Store(tmp_path / "s.db")
    run = RunRecord(run_id="abc", repo="o/r", kind="triage", started_at="2026-12-02T00:00:00Z")
    store.start_run(run)
    run.status = "completed"
    run.finished_at = "2026-12-02T00:01:00Z"
    store.finish_run(run)
    last = store.last_run("o/r", "triage")
    assert last is not None and last.status == "completed"
    assert store.run_count("o/r") == 1
