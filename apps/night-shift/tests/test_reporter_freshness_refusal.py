"""8 Dec: OpenMinion's freshness guard answered the morning turn instead of the model.

Its LLM classifier marked the prompt as needing exact-date evidence (needs_exact_date true on
6 and 8 Dec, false on the other days for the same prompt shape). The reporter has no tools, so
the guard replaced the draft with "I couldn't provide a grounded current general answer ...".
That sentence then went to the verifier, which answered "the report draft is missing".
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
from openminion import APIRuntime

import night_shift.agent as agent_mod
from night_shift.agent import generate_morning_report, is_openminion_freshness_refusal
from night_shift.collectors import run_all_collectors
from night_shift.config import NightShiftConfig
from night_shift.storage import get_last_report, init_db

from test_agent import _FakeOpenAIServer, _fixture_client  # tests/ is on sys.path under pytest

# The exact reply recorded on the VM on 8 Dec 2026 09:02 UTC (session morning-2026-12-08).
REFUSAL_8_DEC = (
    "I couldn't provide a grounded current general answer because Missing exact-date evidence "
    "for an exact-date freshness answer.. Please retry with live data available so I can answer "
    "with sources and an exact date."
)

GROUNDED = (
    "Cortensor Night Shift — 2026-12-08\n"
    "- Chain: 3119512 blocks, 37566 transactions today.\n"
    "- Average block time: 5.94s across latest window.\n"
    "- Active nodes: 19 online of 36 registered.\n"
    "- Portal gateway: healthy with 11 tracked sessions."
)


def test_the_8_dec_reply_is_recognised_and_a_real_report_is_not() -> None:
    assert is_openminion_freshness_refusal(REFUSAL_8_DEC)
    assert is_openminion_freshness_refusal("I could not produce a grounded current answer from the available evidence.")
    assert not is_openminion_freshness_refusal(GROUNDED)


def _setup(tmp_path: Path, monkeypatch, srv) -> tuple[NightShiftConfig, Path, APIRuntime]:
    db_path = tmp_path / "night_shift.db"
    init_db(db_path)
    with _fixture_client() as fc:
        run_all_collectors(NightShiftConfig.from_env(root=tmp_path), db_path=db_path, client=fc)
    monkeypatch.setenv("CORTENSOR_API_KEY", "test-key")
    monkeypatch.setenv("NIGHT_SHIFT_PROVIDER", "cortensor-portal")
    monkeypatch.setenv("CORTENSOR_PORTAL_BASE_URL", f"http://127.0.0.1:{srv.port}/v1")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "bot-tok")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "-100123")
    cfg = NightShiftConfig.from_env(root=tmp_path)
    runtime = APIRuntime.from_config_path(str(cfg.write_openminion_config(home_root=tmp_path)), home_root=tmp_path)
    return cfg, db_path, runtime


def _tg() -> tuple[httpx.Client, list[dict]]:
    sent: list[dict] = []

    def handler(req: httpx.Request) -> httpx.Response:
        sent.append(json.loads(req.content.decode("utf-8")))
        return httpx.Response(200, json={"ok": True, "result": {"message_id": 7}})

    return httpx.Client(transport=httpx.MockTransport(handler)), sent


def test_a_refused_turn_is_retried_once_and_the_verifier_audits_the_real_draft(tmp_path: Path, monkeypatch) -> None:
    # OpenMinion makes several LLM calls per turn, so the refusal is staged at the Agent level:
    # the first session gets the guard's sentence (as on the VM), the "-retry" session a report.
    seen_sessions: list[str] = []
    real_agent = agent_mod.Agent

    class _Res:
        def __init__(self, text: str) -> None:
            self.text, self.run_id, self.stats = text, "run-test", {"total_tokens": 10}

    class StagedAgent:
        def __init__(self, *args, **kwargs) -> None:
            self._kw = kwargs

        def run(self, prompt: str, session_id: str, timeout_seconds: float = 0.0):
            if self._kw.get("agent_id") != "night-shift" or "Summarise this stored snapshot" not in prompt:
                return real_agent(**self._kw).run(prompt, session_id=session_id, timeout_seconds=timeout_seconds)
            seen_sessions.append(session_id)
            return _Res(REFUSAL_8_DEC if not session_id.endswith("-retry") else GROUNDED)

    audited: list[str] = []

    def approving_verifier(draft_text, **_kwargs):
        audited.append(draft_text)
        return agent_mod.VerifierOutcome(
            ran=True, verdict="approved", reason="ok", corrected=False, original_body=draft_text, final_body=draft_text
        )

    monkeypatch.setattr(agent_mod, "Agent", StagedAgent)
    monkeypatch.setattr(agent_mod, "verify_morning_report_with_subagent", approving_verifier)
    with _FakeOpenAIServer(lambda _req: "ok") as srv:
        cfg, db_path, runtime = _setup(tmp_path, monkeypatch, srv)
        tg, sent = _tg()
        try:
            with tg:
                out = generate_morning_report(
                    cfg, db_path=db_path, runtime=runtime, telegram_client=tg,
                    now_local=datetime(2026, 12, 8, 9, 0, tzinfo=ZoneInfo("UTC")),
                )
        finally:
            runtime.close()
    assert seen_sessions[:2] == ["morning-2026-12-08", "morning-2026-12-08-retry"]
    assert out.reporter_refusals == [REFUSAL_8_DEC]
    # The verifier saw the retried report, never the guard's sentence.
    assert audited and not any(is_openminion_freshness_refusal(d) for d in audited)
    assert "Active nodes: 19 online of 36 registered" in audited[0]
    assert out.template_used_because != "OpenMinion freshness refusal on both tries"
    assert len(sent) == 1 and "grounded current" not in sent[0]["text"]


def test_two_refusals_send_the_deterministic_report_and_skip_the_verifier(tmp_path: Path, monkeypatch) -> None:
    def route(req_json: dict) -> str:
        joined = "\n".join(str(m.get("content", "")) for m in req_json.get("messages", []))
        return REFUSAL_8_DEC if "dated 2026-12-08 09:00" in joined else "ok"

    def must_not_run(*_a, **_k):
        raise AssertionError("the verifier must not audit a freshness refusal")

    monkeypatch.setattr(agent_mod, "verify_morning_report_with_subagent", must_not_run)
    with _FakeOpenAIServer(route) as srv:
        cfg, db_path, runtime = _setup(tmp_path, monkeypatch, srv)
        tg, sent = _tg()
        try:
            with tg:
                out = generate_morning_report(
                    cfg, db_path=db_path, runtime=runtime, telegram_client=tg,
                    now_local=datetime(2026, 12, 8, 9, 0, tzinfo=ZoneInfo("UTC")),
                )
        finally:
            runtime.close()
    assert len(out.reporter_refusals) == 2
    assert out.verifier is not None and out.verifier.verdict == "skipped" and not out.verifier.ran
    assert out.template_used_because == "OpenMinion freshness refusal on both tries"
    assert out.body.startswith("Cortensor Night Shift — 2026-12-08")
    assert len(sent) == 1 and "grounded current" not in sent[0]["text"]
    details = json.loads(get_last_report(db_path)["grounding_details"])
    assert details["template_used_because"] == "OpenMinion freshness refusal on both tries"
    assert len(details["reporter_refusals"]) == 2


def test_the_prompt_opening_says_it_is_a_stored_snapshot() -> None:
    from night_shift.agent import report_prompt_opening

    opening = report_prompt_opening("2026-12-08", "UTC")
    # The old opening ("Morning report date: ... Latest stored ...") was classified as needing
    # exact-date evidence 10 times out of 10 on 8 Dec; this one 0 out of 10.
    assert opening.startswith("Summarise this stored snapshot")
    assert "dated 2026-12-08 09:00 UTC" in opening
    assert "Latest" not in opening and "Morning report date" not in opening
