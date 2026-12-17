"""Tests for APIRuntime.submit_turn streaming Q&A with chunk.data parsing."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from promise_ledger.ask import ask_streaming
from promise_ledger.models import Commitment
from promise_ledger.runtime import open_runtime
from tests.fakes.fake_openai import FakeOpenAIServer, text_completion


def test_ask_streaming_parses_chunk_data_and_returns_grounded_answer(
    spaced_tmp_dir: Path,
) -> None:
    commitments = {
        "c-01": Commitment(
            commitment_id="c-01",
            subject="Freeze v2.4 API schema",
            owner_role="release-lead",
            due=date(2026, 12, 18),
            last_mentioned="2026-W51",
        )
    }
    answer = "Authoritative due date for c-01 is 2026-12-18."

    with FakeOpenAIServer(responder=lambda _p: text_completion(answer)) as srv:
        with open_runtime(
            "offline-fake",
            data_dir=spaced_tmp_dir / ".pl-data",
            memory_enabled=False,
            base_url_override=srv.base_url,
            api_key_override="fake-key",
        ) as bundle:
            seen_status: list[str] = []
            res = ask_streaming(
                bundle,
                "Which due date is authoritative for c-01?",
                commitments=commitments,
                ledger_name="ask-test",
                on_status=seen_status.append,
            )

    assert "2026-12-18" in res.final_text
    assert len(res.status_events) >= 1
    assert seen_status == res.status_events
