from __future__ import annotations

from pathlib import Path

from issue_radar.github import GitHubClient
from issue_radar.models import IssueSnapshot, RunRecord
from issue_radar.store import Store
from issue_radar.workflow import RadarWorkflow, fallback_decision


def make_workflow(tmp_path: Path) -> tuple[RadarWorkflow, Store]:
    store = Store(tmp_path / "s.db")
    workflow = RadarWorkflow(
        config_path="config/agents.json",
        repo="o/r",
        store=store,
        client=GitHubClient(tmp_path / "cache"),
        out_dir=tmp_path / "artifacts",
        model_label="test-model",
        echo=lambda *a, **k: None,
    )
    return workflow, store


def issue(updated_at: str = "2026-12-01T00:00:00Z") -> IssueSnapshot:
    return IssueSnapshot(
        repo="o/r",
        number=1,
        title="Crash on start",
        body="steps to reproduce",
        updated_at=updated_at,
    )


def test_triage_is_a_noop_when_everything_is_current(tmp_path: Path) -> None:
    workflow, store = make_workflow(tmp_path)
    current = issue()
    store.upsert_issues([current])
    store.record_decision(current, fallback_decision(current), run_id="seed")

    snapshot = tmp_path / "snapshot.json"
    snapshot.write_text(
        '{"issues": [{"repo": "o/r", "number": 1, "title": "Crash on start",'
        ' "body": "steps to reproduce", "updated_at": "2026-12-01T00:00:00Z"}],'
        ' "pulls": []}',
        encoding="utf-8",
    )
    outcome = workflow.triage(limit=1, snapshot_path=snapshot)
    assert outcome.run.status == "noop"
    assert outcome.run.calls == 0
    assert "already has a decision" in outcome.markdown


def test_fallback_is_transparent_and_deterministic(tmp_path: Path) -> None:
    decision = fallback_decision(issue())
    assert decision.number == 1
    assert decision.confidence == 0.15
    assert decision.needs_info is True
    assert "fallback" in decision.rationale.lower()


def test_run_record_round_trip(tmp_path: Path) -> None:
    store = Store(tmp_path / "s.db")
    run = RunRecord(run_id="x", repo="o/r", kind="triage", started_at="2026-12-02T00:00:00Z")
    store.start_run(run)
    assert store.last_run("o/r", "triage") is not None


def test_parse_structured_reply_strips_agent_prefix_and_task_update() -> None:
    from issue_radar.agents import parse_structured_reply
    from issue_radar.models import DuplicateVerdict

    text = 'default: {"task_update": {"operation": "start"}, "same_problem": true, "canonical": 922, "reason": "same", "confidence": 0.9}'
    verdict = parse_structured_reply(text, DuplicateVerdict)
    assert verdict.same_problem is True
    assert verdict.canonical == 922
