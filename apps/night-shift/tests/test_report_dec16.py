"""16 Dec 2026 morning: the model wrote the right report inside a third spelling of OpenMinion's
respond call, with no bracket ("respond" on one line, answer="..." on the next), so the layout check
saw the wrapper and the deterministic report went out. The same draft repeated the changes since
yesterday and the incident status as metric lines."""

from __future__ import annotations

import pytest

from night_shift.agent import (
    _report_from_reporter_text,
    apply_fixed_lines,
    is_phone_report_format,
    report_lines_match_metrics,
)

# The model draft recorded on the VM (reports row 14, verifier original_body without the stored lines).
DRAFT_16_DEC = (
    "start\n"
    "task_update{\n"
    "\"expected_revision\": 0,\n"
    "\"user_quote\": \"Summarise this stored snapshot (collected by Night Shift, dated 2026-12-16 09:00 UTC; everything needed is below, no lookup).\",\n"
    "\"objective\": \"Summarise the provided Cortensor metrics snapshot.\",\n"
    "\"set_conditions\": [\n"
    "{\n"
    "\"tool_name\": \"respond\",\n"
    "\"parameter\": \"answer\",\n"
    "\"quote\": \"Cortensor Night Shift — 2026-12-16\\n- Chain: 3364662 blocks, 34535 tx today.\\n- Block time: 5.4s avg.\\n- Nodes: 19 active / 36 registered.\\n- Portal: health check ok, 11 sessions; model probe today: 2 of 4 models answered.\\n- Active nodes unchanged since yesterday.\\n- Transactions today +104 since yesterday.\\n- Blocks +17191 since yesterday.\\n- No incidents reported.\"\n"
    "}\n"
    "]\n"
    "}\n"
    "respond\n"
    "answer=\"Cortensor Night Shift — 2026-12-16\\n- Chain: 3364662 blocks, 34535 tx today.\\n- Block time: 5.4s avg.\\n- Nodes: 19 active / 36 registered.\\n- Portal: health check ok, 11 sessions; model probe today: 2 of 4 models answered.\\n- Active nodes unchanged since yesterday.\\n- Transactions today +104 since yesterday.\\n- Blocks +17191 since yesterday.\\n- No incidents reported.\"\n"
    "freshness=\"local_only\""
)
PORTAL = "- Portal: health check ok, 11 sessions; model probe today: 2 of 4 models answered."
YESTERDAY = "What changed since yesterday: active nodes unchanged, tx today +104, blocks +17191."
INCIDENTS = "Incidents: None in the last 24 hours."


def test_the_16_dec_draft_is_unwrapped_and_keeps_the_layout() -> None:
    report = apply_fixed_lines(_report_from_reporter_text(DRAFT_16_DEC), PORTAL, YESTERDAY, INCIDENTS)
    assert report.splitlines() == [
        "Cortensor Night Shift — 2026-12-16",
        "- Chain: 3364662 blocks, 34535 tx today.",
        "- Block time: 5.4s avg.",
        "- Nodes: 19 active / 36 registered.",
        PORTAL,
        YESTERDAY,
        INCIDENTS,
    ]
    assert is_phone_report_format(report, "2026-12-16")
    stored = {
        "explorer.total_blocks": 3364662.0,
        "explorer.transactions_today": 34535.0,
        "dashboard.active_nodes_5m": 19.0,
        "dashboard.total_nodes_registered": 36.0,
    }
    assert report_lines_match_metrics(report, stored) == []


@pytest.mark.parametrize(
    "call",
    [
        'respond(answer="REPORT")',
        'respond { answer: "REPORT" freshness: local_only }',
        'respond {"answer": "REPORT"}',
        'respond\nanswer="REPORT"\nfreshness="local_only"',
    ],
)
def test_every_spelling_of_the_respond_call_gives_its_answer(call: str) -> None:
    assert _report_from_reporter_text("task_update{}\n" + call) == "REPORT"


def test_plain_text_that_only_mentions_respond_is_left_alone() -> None:
    text = "Two models did not respond. The answer is stored."
    assert _report_from_reporter_text(text) == text
