"""Tests for OpenMinion envelope parsing, event sanitization, and answer date checks."""

from __future__ import annotations

from datetime import date

from promise_ledger.envelope import parse_reply, sanitize_status_event, verify_answer_dates
from promise_ledger.models import Commitment


def test_parse_reply_handles_ast_regex_unparsed_and_plain() -> None:
    plain = parse_reply("c-01 ledger due is 2026-12-18.")
    assert plain.envelope_kind == "plain"
    assert plain.answer == "c-01 ledger due is 2026-12-18."

    ast_dq = parse_reply(
        '```json\n{"task_update": {"status": "done"}}\n```\n'
        "[//]: # (Capped instruction execution)\n"
        'agent: respond(answer="Authoritative due for c-01 is 2026-12-18.")'
    )
    assert ast_dq.envelope_kind == "respond_ast"
    assert ast_dq.answer == "Authoritative due for c-01 is 2026-12-18."

    bracket_wrapped = parse_reply(
        '[respond(answer="Due is 2026-12-18.", freshness="local_only")]'
    )
    assert bracket_wrapped.envelope_kind == "respond_ast"
    assert bracket_wrapped.answer == "Due is 2026-12-18."

    ast_sq = parse_reply("respond(answer='Line one\\nLine two')")
    assert ast_sq.envelope_kind == "respond_ast"
    assert "Line one" in ast_sq.answer

    regex_broken_extra = parse_reply(
        'respond(answer="Grounded date is 2026-12-18.", meta=[1, 2'
    )
    assert regex_broken_extra.envelope_kind == "respond_regex"
    assert regex_broken_extra.answer == "Grounded date is 2026-12-18."

    oversize = parse_reply("respond(answer='" + ("a" * 70000) + "')")
    assert oversize.envelope_kind == "unparsed"
    assert oversize.unparsed_raw is not None

    malformed = parse_reply("respond(unclosed_call('missing")
    assert malformed.envelope_kind == "unparsed"
    assert malformed.unparsed_raw is not None

    raw_task_json = parse_reply('[{"id": "task_update", "name": "task_update", "arguments": {}}]')
    assert raw_task_json.envelope_kind == "unparsed"
    assert raw_task_json.answer == ""
    assert raw_task_json.unparsed_raw is not None

    json_ans = parse_reply(
        '{"answer": "Authoritative due is 2026-12-18.", "freshness": "local_only"}'
    )
    assert json_ans.envelope_kind == "respond_json"
    assert json_ans.answer == "Authoritative due is 2026-12-18."

    tool_list_ans = parse_reply(
        '[{"name": "respond", "arguments": {"answer": "Due is 2026-12-18.", '
        '"freshness": "local_only"}}]'
    )
    assert tool_list_ans.envelope_kind == "respond_json"
    assert tool_list_ans.answer == "Due is 2026-12-18."

    cmd_ans = parse_reply(
        '{"task_update": {"action": "start"}, "command": {"name": "respond", '
        '"arguments": {"answer": "Conflict is 12-18 vs 12-11."}}}'
    )
    assert cmd_ans.envelope_kind == "respond_json"
    assert cmd_ans.answer == "Conflict is 12-18 vs 12-11."


def test_sanitize_status_event_strips_internal_envelopes() -> None:
    hidden = sanitize_status_event("call", 'respond(answer="secret", token=1)')
    assert hidden == {"key": "call", "label": "respond", "detail": ""}

    hidden_task = sanitize_status_event("tool", '{"task_update": {"k": "v"}}')
    assert hidden_task == {"key": "tool", "label": "respond", "detail": ""}

    clean = sanitize_status_event("read", "list_open_commitments()")
    assert clean == {"key": "read", "label": "read", "detail": "list_open_commitments()"}


def test_verify_answer_dates_flags_ungrounded_dates() -> None:
    commitments = {
        "c-01": Commitment(
            commitment_id="c-01",
            subject="Freeze v2.4 API schema",
            owner_role="release-lead",
            due=date(2026, 12, 18),
            status="open",
            last_mentioned="2026-W51",
            due_history=[(date(2026, 12, 4), "ev-1"), (date(2026, 12, 18), "ev-2")],
            restated_dues=[(date(2026, 12, 11), "ev-3")],
        )
    }

    assert verify_answer_dates("c-01 moved to 2026-12-18 (restated 2026-12-11).", commitments) == []

    bad = verify_answer_dates("c-01 is due 2026-12-30 per Slack.", commitments)
    assert len(bad) == 1
    assert bad[0]["date"] == "2026-12-30"
