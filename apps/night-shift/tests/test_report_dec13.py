"""13 Dec 2026 morning: the deterministic report went out for two reasons, both seen on the VM.

1. The verifier answered with the model's own function-call syntax as plain text
   ("<ctrl42>call print(default_api.get_audit_inputs(...") and made no tool request, so the
   turn ended in 2.8 s with no verdict ("unparsed").
2. The model draft carried three optional metric lines (gas price, node versions, total
   transactions) where the instructions allow two; seven metric lines fail the layout check.
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import night_shift.agent as agent_mod
from night_shift.agent import apply_fixed_lines, generate_morning_report, is_phone_report_format

from test_morning_format_and_verifier import _verify  # tests/ is on sys.path under pytest
from test_reporter_freshness_refusal import _FakeOpenAIServer, _setup, _tg

# The verifier reply recorded on the VM (openminion.db, session morning-2026-12-13-verifier).
LEAKED_CALL_13_DEC = (
    "<ctrl42>call\nprint(default_api.get_audit_inputs(task_update=default_api.GetAuditInputsTaskUpdate("
    "operation='start', expected_revision=0, user_quote='Audit the stored report draft: call "
    "get_audit_inputs once, compare every number in the draft with the stored metrics, then reply "
    "starting with APPROVED:, CORRECTED:, or BLOCKED:.', objective='Compare report draft numbers with "
    "stored metrics and reply with APPROVED, CORRECTED, or BLOCKED.')))"
)

# The model draft recorded on the VM (reports row 11, verifier original_body).
DRAFT_13_DEC = (
    "Cortensor Night Shift — 2026-12-13\n"
    "- Chain: 3313574 blocks, 28016 tx today.\n"
    "- Block time: 5.5s avg.\n"
    "- Nodes: 19 active / 36 registered.\n"
    "- Portal: health check ok, 11 sessions; model probe today: 1 of 4 models answered.\n"
    "- Gas price: 0.29.\n"
    "- Distinct node versions: 4.\n"
    "- Total transactions: 6635193.\n"
    "What changed since yesterday: active nodes unchanged, tx today -7368, blocks +15020.\n"
    "Incidents: None in the last 24 hours."
)
YESTERDAY = "What changed since yesterday: active nodes unchanged, tx today -7368, blocks +15020."
INCIDENTS = "Incidents: None in the last 24 hours."


def test_the_13_dec_draft_failed_the_layout_check_as_written() -> None:
    assert not is_phone_report_format(DRAFT_13_DEC, "2026-12-13")


def test_optional_lines_beyond_two_are_dropped_and_the_draft_keeps_the_layout() -> None:
    fixed = apply_fixed_lines(DRAFT_13_DEC, None, YESTERDAY, INCIDENTS)
    assert is_phone_report_format(fixed, "2026-12-13")
    assert "- Gas price: 0.29." in fixed and "- Distinct node versions: 4." in fixed
    assert "Total transactions" not in fixed
    # The four fixed lines are never counted as optional.
    for prefix in ("- Chain:", "- Block time:", "- Nodes:", "- Portal:"):
        assert prefix in fixed


def test_two_optional_lines_are_kept_unchanged() -> None:
    two = DRAFT_13_DEC.replace("- Total transactions: 6635193.\n", "")
    assert apply_fixed_lines(two, None, YESTERDAY, INCIDENTS) == two


def test_the_leaked_call_is_unparsed_not_approved(monkeypatch) -> None:
    out = _verify(monkeypatch, LEAKED_CALL_13_DEC)
    assert out.verdict == "unparsed" and not out.corrected


def test_an_unparsed_verdict_is_retried_once_in_a_fresh_session(tmp_path: Path, monkeypatch) -> None:
    sessions: list[str] = []

    def staged_verifier(draft_text, *, session_id, **_kwargs):
        sessions.append(session_id)
        if session_id.endswith("-retry"):
            return agent_mod.VerifierOutcome(
                ran=True, verdict="approved", reason="ok", corrected=False,
                original_body=draft_text, final_body=draft_text,
            )
        return agent_mod.VerifierOutcome(
            ran=True, verdict="unparsed", reason=LEAKED_CALL_13_DEC[:240], corrected=False,
            original_body=draft_text, final_body=draft_text,
        )

    monkeypatch.setattr(agent_mod, "verify_morning_report_with_subagent", staged_verifier)
    with _FakeOpenAIServer(lambda _req: "ok") as srv:
        cfg, db_path, runtime = _setup(tmp_path, monkeypatch, srv)
        tg, _sent = _tg()
        try:
            with tg:
                out = generate_morning_report(
                    cfg, db_path=db_path, runtime=runtime, telegram_client=tg,
                    now_local=datetime(2026, 12, 13, 9, 0, tzinfo=ZoneInfo("UTC")),
                )
        finally:
            runtime.close()
    assert sessions == ["morning-2026-12-13", "morning-2026-12-13-retry"]
    assert out.verifier is not None and out.verifier.verdict == "approved"
    assert out.template_used_because != "verifier verdict unparsed"


def test_the_prompt_asks_for_as_many_lines_as_the_layout_has() -> None:
    import inspect

    src = inspect.getsource(agent_mod)
    assert "Write 5 to 8 concise" not in src
    assert "Write 7 to 9 concise phone-friendly lines in the layout above" in src
