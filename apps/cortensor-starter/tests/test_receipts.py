from __future__ import annotations

import json
from types import SimpleNamespace

from cortensor_starter import receipts
from cortensor_starter.paths import StarterPaths
from cortensor_starter.receipts import Receipt


def fake_result() -> SimpleNamespace:
    """The shape of an AgentRunResult from OpenMinion 0.1.26 (values from a real local run)."""
    return SimpleNamespace(
        run_id="991fc335",
        session_id="explain-1",
        run_state="completed",
        stats={"input_tokens": 16180, "output_tokens": 396, "llm_calls": 8, "tool_calls": 1, "tool_errors": 0, "duration_ms": 54500},
        metadata={
            "provider": "ollama",
            "request_id": "6cdf74ae",
            "llm_call_counts_by_purpose": json.dumps({"act": 3, "entry": 2, "freshness_classify": 1, "judge": 1, "reflect": 1, "plan": 0}),
            "max_single_call_input_tokens": "2650",
        },
    )


def test_receipt_reads_stats_and_metadata():
    receipt = receipts.from_result(Receipt("explain", "local", "llama3.1:8b", "ok"), fake_result())
    assert receipt.llm_calls == 8
    assert receipt.input_tokens == 16180
    assert receipt.calls_by_purpose == {"act": 3, "entry": 2, "freshness_classify": 1, "judge": 1, "reflect": 1}
    assert receipt.request_id == "6cdf74ae"
    assert receipt.max_call_input_tokens == 2650


def test_receipt_survives_missing_fields():
    receipt = receipts.from_result(Receipt("explain", "local", "m", "ok"), SimpleNamespace(stats=None, metadata=None))
    assert receipt.llm_calls == 0 and receipt.calls_by_purpose == {}


def test_receipts_append_and_load_skip_broken_lines(project: StarterPaths):
    receipts.append(project.receipts, Receipt("explain", "local", "m", "ok", llm_calls=3))
    with project.receipts.open("a", encoding="utf-8") as handle:
        handle.write("not json\n")
    receipts.append(project.receipts, Receipt("trial", "router-trial", "t", "timeout"))
    rows = receipts.load(project.receipts)
    assert [row["command"] for row in rows] == ["explain", "trial"]


def test_render_shows_purposes_ids_and_approvals():
    receipt = receipts.from_result(Receipt("explain", "local", "llama3.1:8b", "ok"), fake_result())
    receipt.approvals.append({"tool": "save_report_draft", "approved": False, "approval_id": "a1"})
    text = receipts.render(json.loads(receipt.to_json()))
    assert "8 model call(s) (act 3, entry 2" in text
    assert "request 6cdf74ae" in text
    assert "save_report_draft: declined" in text
