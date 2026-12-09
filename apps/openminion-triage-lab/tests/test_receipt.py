from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

from openminion_triage.agent import run_triage
from openminion_triage.models import Severity, TriageDecision
from openminion_triage.observations import ObservationLog
from openminion_triage.receipt import (
    build_receipt,
    default_receipt_path,
    load_receipt,
    receipt_to_markdown,
    relink_receipt,
    write_receipt,
)
from openminion_triage.store import IssueStore
from openminion_triage.tools import build_tools

TURN_TIMEOUT_SECONDS = 300.0
RECORDED_LIVE_RECEIPT = (
    Path(__file__).resolve().parents[1] / "reports" / "runs" / "ISS-101-20261129T163407Z.json"
)
MOMENT = datetime(2026, 11, 27, 12, 0, tzinfo=UTC)


def test_the_receipt_path_is_named_after_the_issue_and_the_moment() -> None:
    path = default_receipt_path("reports", "ISS-101", MOMENT)
    assert path.name == "ISS-101-20261127T120000Z.json"
    assert path.parent.name == "runs"


def test_the_receipt_records_the_issue_the_decision_and_the_sdk_facts(
    store: IssueStore, config_path: Path
) -> None:
    run = run_triage(
        store, config_path, "ISS-101", structured=False, timeout_seconds=TURN_TIMEOUT_SECONDS
    )
    issue = store.require("ISS-101")
    payload = build_receipt(
        run,
        issue,
        mode="offline",
        config_path=config_path,
        command="openminion-triage run --issue ISS-101",
        moment=MOMENT,
    )
    assert payload["receipt_version"] == 1
    assert payload["mode"] == "offline"
    assert payload["provider"] == "echo"
    assert payload["issue"]["id"] == "ISS-101"
    assert payload["sdk"]["run_state"] == "completed"
    assert payload["sdk"]["stats"]["llm_calls"] >= 1
    assert payload["generated_at"].startswith("2026-11-27T12:00:00")
    assert payload["error"] is None
    assert payload["sdk"]["version"].startswith("0.1.")


def test_the_receipt_links_every_claim_back_to_a_tool(
    store: IssueStore, config_path: Path
) -> None:
    run = run_triage(
        store, config_path, "ISS-101", structured=False, timeout_seconds=TURN_TIMEOUT_SECONDS
    )
    log = ObservationLog()
    tools = build_tools(store, log)
    tools[0]("ISS-101")
    run.observations = log.observations
    run.decision = TriageDecision(
        issue_id="ISS-101",
        severity=Severity.HIGH,
        category="bug",
        summary="Crash on startup when the config file is missing",
        next_action="open a bug fix",
        confidence=0.9,
        evidence=["The process aborts with an unhandled FileNotFoundError"],
    )
    payload = build_receipt(
        run,
        store.require("ISS-101"),
        mode="offline",
        config_path=config_path,
        command="openminion-triage run --issue ISS-101",
        moment=MOMENT,
    )
    claims = payload["claims"]
    assert claims
    links = payload["evidence_links"]
    assert len(links) == len(claims)
    assert any(link["tool"] == "read_issue" for link in links)
    assert any(link["match"] == "verbatim" for link in links)


def test_the_receipt_is_written_as_json(tmp_path: Path) -> None:
    payload = {"receipt_version": 1, "issue": {"id": "ISS-101"}}
    target = write_receipt(payload, tmp_path / "runs" / "receipt.json")
    assert target.exists()
    assert json.loads(target.read_text(encoding="utf-8"))["receipt_version"] == 1


def test_the_receipt_renders_as_markdown() -> None:
    payload = {
        "receipt_version": 1,
        "generated_at": "2026-11-27T12:00:00+00:00",
        "mode": "offline",
        "provider": "echo",
        "model": "echo",
        "command": "openminion-triage run --issue ISS-101",
        "issue": {"id": "ISS-101"},
        "decision_markdown": "## ISS-101 — high",
        "evidence_links": [
            {"claim": "a crash", "tool": "read_issue", "arguments": {}, "match": "verbatim"}
        ],
        "tool_observations": [
            {"sequence": 1, "tool": "read_issue", "arguments": {"issue_id": "ISS-101"}}
        ],
        "sdk": {"session_id": "s", "run_id": "r", "run_state": "completed"},
    }
    markdown = receipt_to_markdown(payload)
    assert "# Triage receipt ISS-101" in markdown
    assert "read_issue" in markdown
    assert "run state: `completed`" in markdown


def test_relinking_a_recorded_live_receipt_links_every_claim_without_changing_it() -> None:
    before = RECORDED_LIVE_RECEIPT.read_bytes()
    recorded = load_receipt(RECORDED_LIVE_RECEIPT)
    relinked = relink_receipt(recorded)
    recorded_unlinked = [link for link in recorded["evidence_links"] if link["tool"] is None]
    relinked_unlinked = [link for link in relinked["evidence_links"] if link["tool"] is None]
    assert len(recorded_unlinked) == 2
    assert relinked_unlinked == []
    assert [link["claim"] for link in relinked["evidence_links"]] == recorded["claims"]
    assert "recomputed from the recorded tool observations" in receipt_to_markdown(relinked)
    assert RECORDED_LIVE_RECEIPT.read_bytes() == before
