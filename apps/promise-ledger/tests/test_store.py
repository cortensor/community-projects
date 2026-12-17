"""Tests for SQLite event store idempotency and deterministic fold."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from promise_ledger.demo_data import corpus_changesets
from promise_ledger.notes import load_notes_from_dir
from promise_ledger.reconcile import reconcile_changeset
from promise_ledger.store import LedgerStore


def test_store_apply_plan_is_idempotent_by_note_sha(spaced_tmp_dir: Path) -> None:
    corpus = Path(__file__).resolve().parents[1] / "examples" / "corpus"
    notes = load_notes_from_dir(corpus)
    changesets = corpus_changesets()

    with LedgerStore(spaced_tmp_dir / "ledger.db") as store:
        note1 = notes[0]
        plan1 = reconcile_changeset(note1, changesets[note1.note_id], store.fold())
        first = store.apply_plan(
            note=note1,
            plan=plan1,
            run_id="r1",
            provider="offline",
            model="test",
            approved_at="2026-11-24T00:00:00Z",
        )
        second = store.apply_plan(
            note=note1,
            plan=plan1,
            run_id="r2",
            provider="offline",
            model="test",
            approved_at="2026-11-24T00:00:00Z",
        )
        assert len(first) == 4
        assert second == []
        assert len(store.list_events()) == 4


def test_fold_tracks_moves_done_and_restated_conflict(spaced_tmp_dir: Path) -> None:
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
        folded = store.fold()
        assert folded["c-01"].due == date(2026, 12, 18)
        assert len(folded["c-01"].due_history) == 3
        assert len(folded["c-01"].restated_dues) == 1
        assert folded["c-01"].restated_dues[0][0] == date(2026, 12, 11)
        assert folded["c-04"].status == "done"
