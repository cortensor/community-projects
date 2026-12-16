"""Tests proving attribution reruns are idempotent and isolated per commitment row."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from promise_ledger.attribution import evaluate_attribution
from promise_ledger.demo_data import corpus_changesets
from promise_ledger.notes import load_notes_from_dir
from promise_ledger.reconcile import reconcile_changeset
from promise_ledger.runtime import open_runtime
from promise_ledger.store import LedgerStore
from tests.fakes.fake_openai import FakeOpenAIServer, text_completion, tool_call_completion


def test_attribution_rerun_is_idempotent_and_consistent(spaced_tmp_dir: Path) -> None:
    corpus = Path(__file__).resolve().parents[1] / "examples" / "corpus"
    notes = load_notes_from_dir(corpus)
    changesets = corpus_changesets()

    with LedgerStore(spaced_tmp_dir / "ledger.db") as store:
        for note in notes:
            plan = reconcile_changeset(note, changesets[note.note_id], store.fold())
            store.apply_plan(
                note=note,
                plan=plan,
                run_id=f"r-{note.note_id}",
                provider="offline",
                model="recorded",
                approved_at=f"{note.meeting_date.isoformat()}T00:00:00Z",
            )
        events = store.list_events()
        commitments = store.fold()

    due_by_cid = {
        cid: (comp.due.isoformat() if comp.due else None)
        for cid, comp in commitments.items()
    }

    def responder(payload: dict[str, Any]) -> dict[str, Any]:
        tool_names = [t.get("function", {}).get("name") for t in payload.get("tools", [])]
        user_text = " ".join(
            str(m.get("content", ""))
            for m in payload.get("messages", [])
            if m.get("role") == "user"
        )
        matched_due = None
        for cid, due_s in due_by_cid.items():
            if cid in user_text:
                matched_due = due_s
                break
        if "submit_output" in tool_names:
            return tool_call_completion(
                "submit_output",
                {"due": matched_due},
                call_id="call_recall",
            )
        return text_completion(json.dumps({"due": matched_due}))

    with FakeOpenAIServer(responder=responder) as srv:
        with open_runtime(
            "offline-fake",
            data_dir=spaced_tmp_dir / "proj-1",
            memory_enabled=True,
            base_url_override=srv.base_url,
            api_key_override="fake-key",
        ) as bundle1:
            rows1 = evaluate_attribution(bundle1, commitments, events, ledger_name="demo")

        with open_runtime(
            "offline-fake",
            data_dir=spaced_tmp_dir / "proj-2",
            memory_enabled=True,
            base_url_override=srv.base_url,
            api_key_override="fake-key",
        ) as bundle2:
            rows2 = evaluate_attribution(bundle2, commitments, events, ledger_name="demo")

    assert len(rows1) == 4
    assert all(r.verdict == "consistent" for r in rows1)
    assert all(r.turn_memory_record_count and r.turn_memory_record_count >= 1 for r in rows1)
    assert [r.model_dump(mode="json") for r in rows1] == [
        r.model_dump(mode="json") for r in rows2
    ]


def test_attribution_inject_skip_supersede_flags_store_divergent(
    spaced_tmp_dir: Path,
) -> None:
    corpus = Path(__file__).resolve().parents[1] / "examples" / "corpus"
    notes = load_notes_from_dir(corpus)
    changesets = corpus_changesets()

    with LedgerStore(spaced_tmp_dir / "ledger.db") as store:
        for note in notes:
            plan = reconcile_changeset(note, changesets[note.note_id], store.fold())
            store.apply_plan(
                note=note,
                plan=plan,
                run_id=f"r-{note.note_id}",
                provider="offline",
                model="recorded",
                approved_at=f"{note.meeting_date.isoformat()}T00:00:00Z",
            )
        events = store.list_events()
        commitments = store.fold()

    def responder(payload: dict[str, Any]) -> dict[str, Any]:
        return text_completion(json.dumps({"due": "2026-12-18"}))

    with FakeOpenAIServer(responder=responder) as srv:
        with open_runtime(
            "offline-fake",
            data_dir=spaced_tmp_dir / "proj-fault",
            memory_enabled=True,
            base_url_override=srv.base_url,
            api_key_override="fake-key",
        ) as bundle:
            rows = evaluate_attribution(
                bundle,
                commitments,
                events,
                ledger_name="fault-demo",
                inject_fault="skip-supersede",
            )

    by_cid = {r.commitment_id: r for r in rows}
    assert by_cid["c-01"].verdict == "store_divergent"
    assert len(by_cid["c-01"].store_active_dues) == 3
    assert by_cid["c-05"].verdict == "store_divergent"
    assert len(by_cid["c-05"].store_active_dues) == 2
    assert by_cid["c-02"].verdict != "store_divergent"
    assert by_cid["c-03"].verdict != "store_divergent"
