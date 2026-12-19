"""The single-file HTML dashboard: self-contained, offline, data-driven."""

from __future__ import annotations

import json
import re
from pathlib import Path

from issue_radar.dashboard import dashboard_payload, payload_from_store, render_dashboard
from issue_radar.models import IssueSnapshot, TriageDecision
from issue_radar.proposals import stage_decision_proposals
from issue_radar.store import Store


def test_dashboard_is_one_self_contained_file() -> None:
    payload = dashboard_payload(
        repo="o/r",
        decisions=[
            {
                "number": 1,
                "issue_title": "Crash <script>alert(1)</script> on start",
                "decided_at": "2026-12-19T00:00:00+00:00",
                "run_id": "r1",
                "source": "model",
                "decision": {
                    "number": 1,
                    "category": "bug",
                    "severity": "P1",
                    "area": "runtime",
                    "confidence": 0.9,
                    "rationale": "evidence",
                    "suggested_reply": "thanks",
                    "needs_info": False,
                    "duplicate_of": None,
                },
            }
        ],
        proposals=[
            {
                "proposal_id": "label-1-abcdef",
                "number": 1,
                "kind": "label",
                "payload": {"label": "bug"},
                "status": "staged",
            }
        ],
        approvals=[],
        generated_at="2026-12-19T00:00:00+00:00",
        source="unit test",
    )
    html = render_dashboard(payload)
    assert html.startswith("<!DOCTYPE html>")
    assert 'id="dashboard-data"' in html
    assert 'id="q"' in html and 'id="f-category"' in html and 'id="f-severity"' in html
    assert 'id="f-status"' in html
    # No CDN, font host, or any other outbound asset reference.
    assert "http://" not in html and "https://" not in html
    assert "<link" not in html and "<script src" not in html

    embedded = re.search(
        r'<script id="dashboard-data" type="application/json">(.*?)</script>', html, re.S
    )
    assert embedded is not None
    data = json.loads(embedded.group(1))
    assert data["decisions"][0]["number"] == 1
    # The issue text cannot break out of the script element.
    assert "<script>alert(1)</script>" not in html
    assert "\\u003cscript\\u003e" in html


def test_payload_from_store_carries_proposals_and_approvals(tmp_path: Path) -> None:
    store = Store(tmp_path / "s.db")
    issue = IssueSnapshot(
        repo="o/r",
        number=7,
        title="Issue 7",
        body="body",
        updated_at="2026-12-01T00:00:00Z",
    )
    store.upsert_issues([issue])
    decision = TriageDecision(
        number=7,
        category="bug",
        severity="P2",
        area="runtime",
        confidence=0.8,
        rationale="r",
        suggested_reply="thanks",
    )
    store.record_decision(issue, decision, run_id="r1")
    staged = stage_decision_proposals(store, repo="o/r", issue=issue, decision=decision, run_id="r1")
    store.update_proposal(staged[0].proposal_id, status="denied", reason="denied in test")
    store.record_approval(
        approval_id="a-1",
        tool="apply_label",
        proposal_id=staged[0].proposal_id,
        decision="deny",
        reason="unit test",
        operator="operator",
    )

    payload = payload_from_store(store, repo="o/r", source="unit test")
    assert len(payload["decisions"]) == 1
    assert payload["decisions"][0]["decision"]["severity"] == "P2"
    assert len(payload["proposals"]) == 3
    assert {p["kind"] for p in payload["proposals"]} == {"label", "reply_draft", "send_reply"}
    assert payload["approvals"][0]["decision"] == "deny"
    html = render_dashboard(payload)
    assert "label-7-" in html
