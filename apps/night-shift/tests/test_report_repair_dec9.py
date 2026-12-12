"""9 Dec 2026 morning report: the first draft turned explorer.network_utilization_pct (4.2754e-08)
into "0.00004275%"; the repair turn answered with OpenMinion action syntax as plain text."""
from night_shift.agent import _unwrap_agent_text, prompt_metrics

LEAKED = (
    'start\ntask_update {\nexpected_revision: 0\nuser_quote: "Your draft contained ungrounded numbers"\n}\n'
    'respond(answer="Cortensor Night Shift — 2026-12-09\n- Chain: 3243262 blocks, 37403 tx today.\n'
    '- Block time: 5.031s avg.\n- Nodes: 19 active / 36 registered.", freshness="52709463844444443ms")'
)


def test_report_is_taken_from_leaked_respond_call() -> None:
    text = _unwrap_agent_text(LEAKED)
    assert text.startswith("Cortensor Night Shift — 2026-12-09\n- Chain: 3243262 blocks")
    assert "task_update" not in text
    assert "52709463844444443" not in text


def test_plain_reports_are_unchanged() -> None:
    plain = "Cortensor Night Shift — 2026-12-09\n- Chain: 1 blocks, 2 tx today."
    assert _unwrap_agent_text(plain) == plain


def test_prompt_leaves_out_values_that_print_in_scientific_notation() -> None:
    flat = {
        "explorer.network_utilization_pct": 4.2754459528282496e-08,
        "dashboard.node_version_query_time_s": 0.496,
        "explorer.total_blocks": 3243262.0,
        "portal.model.oss-120b.sessions": 0.0,
    }
    seen = prompt_metrics(flat)
    assert "explorer.network_utilization_pct" not in seen
    assert "dashboard.node_version_query_time_s" not in seen
    assert seen["explorer.total_blocks"] == 3243262.0
    assert seen["portal.model.oss-120b.sessions"] == 0.0


def test_escaped_newlines_in_the_answer_become_lines() -> None:
    raw = r'start' + "\n" + r'respond(answer="Cortensor Night Shift — 2026-12-09\n- Nodes: 19 active / 36 registered.", freshness="1ms")'
    assert _unwrap_agent_text(raw) == "Cortensor Night Shift — 2026-12-09\n- Nodes: 19 active / 36 registered."


# 12 Dec 2026 morning report: the same respond call, written with braces and colons.
LEAKED_BRACES = (
    'task_update {\nexpected_revision: 0\nuser_quote: "Summarise this stored snapshot (collected by Night Shift, '
    'dated 2026-12-12 09:00 UTC; everything needed is below, no lookup)."\n}\n'
    'respond {\nanswer: "Cortensor Night Shift — 2026-12-12\n- Chain: 3299507 blocks, 35384 tx today.\n'
    '- Block time: 7.8s avg.\n- Nodes: 19 active / 36 registered.\n'
    '- Portal: health check ok, 11 sessions; model probe today: 2 of 4 models answered."\n'
    'freshness: local_only\n}'
)


def test_report_is_taken_from_leaked_respond_call_with_braces() -> None:
    text = _unwrap_agent_text(LEAKED_BRACES)
    assert text.startswith("Cortensor Night Shift — 2026-12-12\n- Chain: 3299507 blocks")
    assert text.endswith("model probe today: 2 of 4 models answered.")
    assert "task_update" not in text
    assert "freshness" not in text
    assert "2026-12-12 09:00 UTC" not in text
