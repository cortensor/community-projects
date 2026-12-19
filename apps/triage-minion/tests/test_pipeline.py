import json
from pathlib import Path

import pytest

from triage_minion import tools
from triage_minion.pipeline import TriageMinion
from triage_minion.store import Store

SAMPLE = [
    {
        "id": "T-1",
        "subject": "비품 구매 요청",
        "body": "회의실 의자 12개 구매 요청. 예산 240만원, 납기 12/22, 품목 사무용 의자.",
        "received": "2026-12-14",
        "requester": "총무팀 김",
    },
    {
        "id": "T-2",
        "subject": "(긴급) 3층 누수",
        "body": "3층 탕비실에서 물이 새고 있습니다.",
        "received": "2026-12-14",
        "requester": "영업지원 박",
    },
    {
        "id": "T-3",
        "subject": "NDA 검토",
        "body": "신규 협력사 NDA 검토 요청. 상대방 B테크, 기한 12/20.",
        "received": "2026-12-14",
        "requester": "구매팀 이",
    },
]


@pytest.fixture()
def store(tmp_path: Path) -> Store:
    (tmp_path / "inbox.jsonl").write_text(
        "\n".join(json.dumps(t, ensure_ascii=False) for t in SAMPLE) + "\n", encoding="utf-8"
    )
    return Store(tmp_path)


def test_store_roundtrip(store: Store):
    tickets = store.load_tickets()
    assert [t.id for t in tickets] == ["T-1", "T-2", "T-3"]
    assert store.get_ticket("T-2").subject.startswith("(긴급)")


def test_tool_scopes_are_declared():
    assert tools.list_tickets.tool_decl.min_scope == "READ_ONLY"
    assert tools.read_ticket.tool_decl.min_scope == "READ_ONLY"
    assert tools.save_draft.tool_decl.min_scope is None          # local write
    assert tools.save_draft.tool_decl.idempotent is True
    assert tools.queue_reply.tool_decl.dangerous is True         # irreversible


def test_pipeline_runs_end_to_end(store: Store):
    minion = TriageMinion(store, session_id="pytest-1")
    report = minion.run(limit=5, agent_digest=False)
    assert report["tickets"] == 3
    assert report["queued"] == 2               # contract item held for a human
    assert report["needs_human"] == 1
    assert (store.root / "drafts.jsonl").exists()
    assert (store.root / "outbox.jsonl").exists()
    assert (store.root / "journal.jsonl").exists()
    rows = [json.loads(l) for l in (store.root / "outbox.jsonl").read_text(encoding="utf-8").splitlines()]
    assert {r["ticket_id"] for r in rows} == {"T-1", "T-2"}


def test_agent_turn_uses_same_tools(store: Store):
    """One real Agent turn on the credential-free echo provider."""
    minion = TriageMinion(store, session_id="pytest-agent")
    report = minion.run(limit=2, agent_digest=True)
    assert isinstance(report["digest"], str) and report["digest"]
