from __future__ import annotations

import json
from pathlib import Path

import pytest

from openminion_triage.store import IssueStore

RUNS_DIR = Path(__file__).resolve().parents[1] / "reports" / "runs"
FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "issues.json"


def _live_receipts() -> list[dict]:
    if not RUNS_DIR.exists():
        return []
    receipts = []
    for path in sorted(RUNS_DIR.glob("*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        if payload.get("mode") == "live" and payload.get("decision"):
            receipts.append(payload)
    return receipts


@pytest.fixture(scope="module")
def live_receipts() -> list[dict]:
    receipts = _live_receipts()
    if not receipts:
        pytest.skip("no completed live receipt was recorded")
    return receipts


def test_every_corpus_issue_has_a_completed_live_run(live_receipts: list[dict]) -> None:
    store = IssueStore.from_file(FIXTURES)
    corpus_ids = {issue.id for issue in store.list()}
    triaged_ids = {receipt["issue"]["id"] for receipt in live_receipts}
    assert corpus_ids == triaged_ids


def test_every_live_run_called_a_tool_and_validated(live_receipts: list[dict]) -> None:
    for receipt in live_receipts:
        assert receipt["sdk"]["run_state"] == "completed", receipt["issue"]["id"]
        assert receipt["sdk"]["stats"].get("tool_calls", 0) >= 1, receipt["issue"]["id"]
        assert receipt["sdk"]["stats"].get("tool_errors", 0) == 0, receipt["issue"]["id"]
        assert receipt["decision"]["issue_id"] == receipt["issue"]["id"]
        assert receipt["decision"]["confidence"] > 0


def test_every_live_run_has_evidence_links(live_receipts: list[dict]) -> None:
    for receipt in live_receipts:
        links = receipt.get("evidence_links", [])
        assert links, receipt["issue"]["id"]
        assert any(link.get("tool") for link in links), receipt["issue"]["id"]
