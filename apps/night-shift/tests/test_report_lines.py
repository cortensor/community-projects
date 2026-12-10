"""5 Dec findings: line-level metric binding, 'unchanged' wording, verifier retry on OpenMinion's clarify."""

from __future__ import annotations

from night_shift import agent
from night_shift.agent import (
    OPENMINION_CLARIFY_MARK,
    compute_yesterday_deltas,
    report_lines_match_metrics,
)

STORED = {
    "explorer.total_blocks": 3148918.0,
    "explorer.latest_block_height": 3150413.0,
    "explorer.transactions_today": 36996.0,
    "dashboard.active_nodes_5m": 19.0,
    "dashboard.total_nodes_registered": 36.0,
}


def test_the_4_dec_draft_is_caught_putting_block_height_on_the_chain_line() -> None:
    draft = "Cortensor Night Shift — 2026-12-04\n- Chain: 3150413 blocks, 36996 tx today.\n- Nodes: 19 active / 36 registered."
    problems = report_lines_match_metrics(draft, STORED)
    assert problems == ["explorer.total_blocks: line says 3150413, stored 3148918"]


def test_a_draft_with_the_right_metrics_passes() -> None:
    draft = "- Chain: 3,148,918 blocks, 36996 tx today.\n- Nodes: 19 active / 36 registered."
    assert report_lines_match_metrics(draft, STORED) == []


def test_no_change_reads_unchanged() -> None:
    line, _ = compute_yesterday_deltas(
        {"dashboard.active_nodes_5m": 19.0, "explorer.transactions_today": 37431.0, "explorer.total_blocks": 3167660.0},
        {"dashboard.active_nodes_5m": 19.0, "explorer.transactions_today": 36996.0, "explorer.total_blocks": 3148918.0},
    )
    assert line == "What changed since yesterday: active nodes unchanged, tx today +435, blocks +18742."


def test_the_clarify_mark_matches_the_reply_seen_on_the_vm() -> None:
    seen = "I could not safely update the task conditions. Please restate the current task and its required conditions."
    assert OPENMINION_CLARIFY_MARK in seen
    assert hasattr(agent, "verify_morning_report_with_subagent")


def test_the_layout_names_the_metric_for_each_fixed_line() -> None:
    # 4 and 7 Dec: with "<blocks>" the model put explorer.latest_block_height on the Chain line.
    # Every key the line check binds must be named in the layout the model is given.
    from night_shift.agent import MORNING_INSTRUCTIONS, _LINE_BINDINGS

    for _pattern, keys in _LINE_BINDINGS:
        for key in keys:
            assert f"<{key}>" in MORNING_INSTRUCTIONS
    assert "latest_block_height is not the block count" in MORNING_INSTRUCTIONS


DRAFT_8_DEC = (
    "Cortensor Night Shift — 2026-12-08\n- Chain: 3226076 blocks, 37635 tx today.\n- Block time: 6.0s avg.\n"
    "- Nodes: 19 active / 36 registered.\n"
    "- Portal: health check ok, 11 sessions; model probe today: 1 of 4 models answered."
)
YESTERDAY_8_DEC = "What changed since yesterday: active nodes unchanged, tx today -744, blocks +20395."
INCIDENTS_8_DEC = "Incidents: None in the last 24 hours."
PORTAL_8_DEC = "- Portal: health check ok, 11 sessions; model probe today: 1 of 4 models answered."


def test_the_8_dec_draft_that_stopped_after_the_portal_line_gets_its_stored_tail() -> None:
    from night_shift.agent import apply_fixed_lines, is_phone_report_format

    # The model's real 8 Dec draft (VM, isolated run): right numbers, but no last two lines.
    assert not is_phone_report_format(DRAFT_8_DEC, "2026-12-08")
    fixed = apply_fixed_lines(DRAFT_8_DEC, PORTAL_8_DEC, YESTERDAY_8_DEC, INCIDENTS_8_DEC)
    assert is_phone_report_format(fixed, "2026-12-08")
    assert fixed.splitlines()[-2:] == [YESTERDAY_8_DEC, INCIDENTS_8_DEC]
    assert report_lines_match_metrics(fixed, {"explorer.total_blocks": 3226076.0, "explorer.transactions_today": 37635.0}) == []


def test_reworded_tail_lines_are_replaced_and_a_status_line_stays_last() -> None:
    from night_shift.agent import apply_fixed_lines

    draft = (
        DRAFT_8_DEC + "\nWhat changed since yesterday: nodes went up a lot.\nIncidents: two outages.\n"
        "Status: https://example.test/status/"
    )
    fixed = apply_fixed_lines(draft, PORTAL_8_DEC, YESTERDAY_8_DEC, INCIDENTS_8_DEC).splitlines()
    assert fixed[-3:] == [YESTERDAY_8_DEC, INCIDENTS_8_DEC, "Status: https://example.test/status/"]
    assert "nodes went up a lot" not in "\n".join(fixed) and "two outages" not in "\n".join(fixed)


def test_an_optional_line_in_scientific_notation_is_dropped() -> None:
    from night_shift.agent import apply_fixed_lines, is_phone_report_format

    # A real 8 Dec VM draft the verifier approved; the instructions forbid scientific notation.
    draft = DRAFT_8_DEC + "\n- Network utilization: 4.531750263936374e-08%\n- Gas price: 0.29"
    fixed = apply_fixed_lines(draft, PORTAL_8_DEC, YESTERDAY_8_DEC, INCIDENTS_8_DEC)
    assert "e-08" not in fixed
    assert "- Gas price: 0.29" in fixed
    assert is_phone_report_format(fixed, "2026-12-08")
