"""Tests for deterministic board flags, sorting, and attribution verdicts."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from promise_ledger.attribution import classify_attribution
from promise_ledger.board import build_board
from promise_ledger.demo_data import corpus_changesets
from promise_ledger.notes import load_notes_from_dir
from promise_ledger.reconcile import reconcile_changeset
from promise_ledger.store import LedgerStore


def test_board_emits_all_four_flags_in_priority_order(spaced_tmp_dir: Path) -> None:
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
                model="test",
                approved_at=f"{note.meeting_date.isoformat()}T00:00:00Z",
            )
        board = build_board(store.fold(), store.list_ingested_note_ids(), date(2026, 12, 16))

    assert [(i.commitment_id, i.flag) for i in board.items] == [
        ("c-01", "CONFLICT"),
        ("c-03", "OVERDUE"),
        ("c-05", "MOVED"),
        ("c-02", "SILENT"),
    ]
    assert len(board.items[0].evidence) == 2


def test_three_layer_attribution_verdicts() -> None:
    d_true = date(2026, 12, 18)
    d_stale = date(2026, 12, 11)
    assert (
        classify_attribution(
            ledger_due=d_true,
            store_active_dues=[d_stale],
            turn_memory_record_count=1,
            model_due=d_stale,
        )
        == "store_divergent"
    )
    assert (
        classify_attribution(
            ledger_due=d_true,
            store_active_dues=[d_true],
            turn_memory_record_count=0,
            model_due=d_stale,
        )
        == "context_missing"
    )
    assert (
        classify_attribution(
            ledger_due=d_true,
            store_active_dues=[d_true],
            turn_memory_record_count=1,
            model_due=d_stale,
        )
        == "model_divergent"
    )
    assert (
        classify_attribution(
            ledger_due=d_true,
            store_active_dues=[d_true],
            turn_memory_record_count=1,
            model_due=d_true,
        )
        == "consistent"
    )
