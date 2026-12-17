"""Tests for real OpenMinion Agent extraction loop against FakeOpenAIServer."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from promise_ledger.demo_data import corpus_changesets
from promise_ledger.extract import extract_note
from promise_ledger.notes import load_notes_from_dir
from promise_ledger.presets import TURN_TIMEOUT_S
from promise_ledger.reconcile import reconcile_changeset
from promise_ledger.runtime import open_runtime
from promise_ledger.store import LedgerStore
from promise_ledger.tools import ToolContext
from tests.fakes.fake_openai import FakeOpenAIServer, text_completion, tool_call_completion


def test_extract_note_runs_real_agent_loop_and_validates_changeset(spaced_tmp_dir: Path) -> None:
    corpus = Path(__file__).resolve().parents[1] / "examples" / "corpus"
    note1 = load_notes_from_dir(corpus)[0]
    expected_cs = corpus_changesets()[note1.note_id]
    cs_payload = json.loads(expected_cs.model_dump_json())

    def responder(payload: dict[str, Any]) -> dict[str, Any]:
        tool_names = [t.get("function", {}).get("name") for t in payload.get("tools", [])]
        if "submit_output" in tool_names:
            return tool_call_completion("submit_output", cs_payload, call_id="call_submit")
        return text_completion(json.dumps(cs_payload))

    with FakeOpenAIServer(responder=responder) as srv:
        with LedgerStore(spaced_tmp_dir / "ledger.db") as store:
            ctx = ToolContext(
                store=store,
                notes_by_id={note1.note_id: note1},
                outbox_dir=spaced_tmp_dir / "outbox",
            )
            with open_runtime(
                "offline-fake",
                data_dir=spaced_tmp_dir / ".pl-data",
                memory_enabled=False,
                base_url_override=srv.base_url,
                api_key_override="fake-key",
            ) as bundle:
                assert bundle.timeout_seconds == TURN_TIMEOUT_S["offline-fake"]
                res = extract_note(bundle, note1, ctx, ledger_name="replay")
                assert res.status == "ok"
                assert res.changeset is not None
                assert len(res.changeset.ops) == 4

                plan = reconcile_changeset(note1, res.changeset, store.fold())
                assert all(item.disposition == "accept" for item in plan.items)
                written = store.apply_plan(
                    note=note1,
                    plan=plan,
                    run_id="replay-1",
                    provider="offline-fake",
                    model="fake-model",
                    approved_at="2026-11-24T00:00:00Z",
                )
                assert len(written) == 4
