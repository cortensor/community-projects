"""Hardening tests across reconcile, SQLite OCC/chain, memory mirror closures, and tools."""

from __future__ import annotations

import os
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from promise_ledger.demo_data import corpus_changesets
from promise_ledger.memory_mirror import MemoryMirror, handover_memory
from promise_ledger.models import Changeset, Commitment, CommitmentOp, Note
from promise_ledger.notes import load_notes_from_dir
from promise_ledger.reconcile import reconcile_changeset
from promise_ledger.runtime import open_runtime
from promise_ledger.store import (
    BackdatedNote,
    LedgerStore,
    NoteRevisionConflict,
    StaleLedger,
)
from promise_ledger.tools import ToolContext, build_nudge_tool, sanitize_nudge_text

_CORPUS = Path(__file__).resolve().parents[1] / "examples" / "corpus"


def test_reconcile_server_ids_aliases_and_rejections() -> None:
    note = Note(
        note_id="2026-W52",
        meeting_date=date(2026, 12, 22),
        sha256="a" * 64,
        text=(
            "- docs-lead will check build logs carefully after sync.\n"
            "- release-lead will freeze API metrics by 2026-12-28 for GA signoff.\n"
            "- release-lead moved freeze API metrics from 2026-12-28 to 2026-12-30 after tests.\n"
            "- qa-lead moved load-test baseline from 2026-12-08 to 2026-12-24 today.\n"
            "- infra-lead moved storage tier cleanup to 2026-12-29 pending check.\n"
            "- ops-lead moved release freeze again to 2026-12-29 after final triage.\n"
            "- ops-lead moved release freeze again to 2026-12-31 after sec triage."
        ),
    )
    existing = {
        "c-01": Commitment(
            commitment_id="c-01",
            subject="Release freeze",
            owner_role="ops-lead",
            due=date(2026, 12, 29),
            status="open",
            last_mentioned="2026-W51",
        ),
        "c-04": Commitment(
            commitment_id="c-04",
            subject="Complete load-test baseline",
            owner_role="qa-lead",
            due=date(2026, 12, 8),
            status="done",
            last_mentioned="2026-W49",
        ),
    }

    cs = Changeset(
        note_id="2026-W52",
        ops=[
            CommitmentOp(
                op="new",
                commitment_ref="c-99",
                subject="Check build logs",
                owner_role="docs-lead",
                due=None,
                source_quote="docs-lead will check build logs carefully after sync.",
            ),
            CommitmentOp(
                op="new",
                commitment_ref="c-77",
                subject="Freeze API metrics",
                owner_role="release-lead",
                due=date(2026, 12, 28),
                source_quote="release-lead will freeze API metrics by 2026-12-28 for GA signoff.",
            ),
            # Exact duplicate of op above
            CommitmentOp(
                op="new",
                commitment_ref="c-77",
                subject="Freeze API metrics",
                owner_role="release-lead",
                due=date(2026, 12, 28),
                source_quote="release-lead will freeze API metrics by 2026-12-28 for GA signoff.",
            ),
            # Alias reference to intra-note c-77 -> server-allocated c-05
            CommitmentOp(
                op="move",
                commitment_ref="c-77",
                subject="Freeze API metrics",
                owner_role="release-lead",
                due=date(2026, 12, 30),
                source_quote=(
                    "release-lead moved freeze API metrics from 2026-12-28 to "
                    "2026-12-30 after tests."
                ),
            ),
            # Closed commitment c-04
            CommitmentOp(
                op="move",
                commitment_ref="c-04",
                subject="Complete load-test baseline",
                owner_role="qa-lead",
                due=date(2026, 12, 24),
                source_quote=(
                    "qa-lead moved load-test baseline from 2026-12-08 to 2026-12-24 today."
                ),
            ),
            # Subject-reference mismatch on c-01 ("storage tier cleanup" vs "Release freeze")
            CommitmentOp(
                op="move",
                commitment_ref="c-01",
                subject="Storage tier cleanup",
                owner_role="infra-lead",
                due=date(2026, 12, 29),
                source_quote="infra-lead moved storage tier cleanup to 2026-12-29 pending check.",
            ),
            # No-op move (same due 2026-12-29)
            CommitmentOp(
                op="move",
                commitment_ref="c-01",
                subject="Release freeze",
                owner_role="ops-lead",
                due=date(2026, 12, 29),
                source_quote=(
                    "ops-lead moved release freeze again to 2026-12-29 after final triage."
                ),
            ),
            # Valid move on c-01
            CommitmentOp(
                op="move",
                commitment_ref="c-01",
                subject="Release freeze",
                owner_role="ops-lead",
                due=date(2026, 12, 31),
                source_quote="ops-lead moved release freeze again to 2026-12-31 after sec triage.",
            ),
        ],
    )
    plan = reconcile_changeset(note, cs, existing, base_seq=7)
    assert plan.base_seq == 7
    assert [(it.disposition, it.reason, it.resolved_commitment_id) for it in plan.items] == [
        ("needs_human", "new_without_due", None),
        ("accept", "new_commitment", "c-02"),
        ("reject", "duplicate_op", "c-02"),
        ("accept", "valid_move", "c-02"),
        ("needs_human", "closed_commitment", "c-04"),
        ("needs_human", "ref_subject_mismatch", "c-01"),
        ("reject", "noop_move", "c-01"),
        ("accept", "valid_move", "c-01"),
    ]


def test_reconcile_conflicting_moves_in_same_note() -> None:
    note = Note(
        note_id="2026-W52",
        meeting_date=date(2026, 12, 22),
        sha256="b" * 64,
        text=(
            "- ops-lead moved release freeze to 2026-12-29 first.\n"
            "- ops-lead moved release freeze to 2026-12-31 second."
        ),
    )
    existing = {
        "c-01": Commitment(
            commitment_id="c-01",
            subject="Release freeze",
            owner_role="ops-lead",
            due=date(2026, 12, 25),
            status="open",
            last_mentioned="2026-W51",
        )
    }
    cs = Changeset(
        note_id="2026-W52",
        ops=[
            CommitmentOp(
                op="move",
                commitment_ref="c-01",
                subject="Release freeze",
                owner_role="ops-lead",
                due=date(2026, 12, 29),
                source_quote="ops-lead moved release freeze to 2026-12-29 first.",
            ),
            CommitmentOp(
                op="move",
                commitment_ref="c-01",
                subject="Release freeze",
                owner_role="ops-lead",
                due=date(2026, 12, 31),
                source_quote="ops-lead moved release freeze to 2026-12-31 second.",
            ),
        ],
    )
    plan = reconcile_changeset(note, cs, existing)
    assert [(it.disposition, it.reason) for it in plan.items] == [
        ("accept", "valid_move"),
        ("needs_human", "conflicting_ops_in_note"),
    ]


def test_reconcile_verbose_subject_matches_concise_restate_and_blocks_mismatch() -> None:
    note = Note(
        note_id="2026-W51",
        meeting_date=date(2026, 12, 15),
        sha256="f" * 64,
        text=(
            "- freeze v2.4 API schema is still due 2026-12-11.\n"
            "- backend-lead moved webhook retry guard from 2026-12-18 to 2026-12-21."
        ),
    )
    existing = {
        "c-01": Commitment(
            commitment_id="c-01",
            subject="freeze v2.4 API schema so client teams can cut release candidates",
            owner_role="release-lead",
            due=date(2026, 12, 18),
            status="open",
            last_mentioned="2026-W50",
        )
    }
    cs = Changeset(
        note_id="2026-W51",
        ops=[
            CommitmentOp(
                op="restate",
                commitment_ref="c-01",
                subject="Freeze v2.4 API schema",
                owner_role="backend-lead",
                due=date(2026, 12, 11),
                source_quote="freeze v2.4 API schema is still due 2026-12-11.",
            ),
            CommitmentOp(
                op="move",
                commitment_ref="c-01",
                subject="Webhook retry guard",
                owner_role="backend-lead",
                due=date(2026, 12, 21),
                source_quote=(
                    "backend-lead moved webhook retry guard from 2026-12-18 to 2026-12-21."
                ),
            ),
        ],
    )
    plan = reconcile_changeset(note, cs, existing)
    assert [(it.disposition, it.reason) for it in plan.items] == [
        ("accept", "valid_restate"),
        ("needs_human", "ref_subject_mismatch"),
    ]


def test_store_occ_backdated_revision_chain_tamper_and_reset(spaced_tmp_dir: Path) -> None:
    db_path = spaced_tmp_dir / "ledger.db"
    notes = {n.note_id: n for n in load_notes_from_dir(_CORPUS)}
    cs_map = corpus_changesets()

    with LedgerStore(db_path) as store:
        w48 = notes["2026-W48"]
        plan48 = reconcile_changeset(w48, cs_map["2026-W48"], {}, base_seq=store.head_seq())
        store.apply_plan(
            note=w48,
            plan=plan48,
            run_id="r1",
            provider="test",
            model="test",
            approved_at="2026-12-16T00:00:00Z",
            base_seq=0,
        )
        assert store.verify_chain() == (True, None)

        # Backdated note rejected
        w47 = Note(
            note_id="2026-W47",
            meeting_date=date(2026, 11, 17),
            sha256="c" * 64,
            text="- ops-lead will ship test by 2026-11-20 cleanly.",
        )
        plan47 = reconcile_changeset(w47, Changeset(note_id="2026-W47", ops=[]), store.fold())
        with pytest.raises(BackdatedNote):
            store.apply_plan(
                note=w47,
                plan=plan47,
                run_id="r2",
                provider="test",
                model="test",
                approved_at="2026-12-16T00:00:00Z",
            )

        # Stale base_seq raises StaleLedger
        w49 = notes["2026-W49"]
        plan49 = reconcile_changeset(w49, cs_map["2026-W49"], store.fold())
        with pytest.raises(StaleLedger):
            store.apply_plan(
                note=w49,
                plan=plan49,
                run_id="r3",
                provider="test",
                model="test",
                approved_at="2026-12-16T00:00:00Z",
                base_seq=0,
            )

        # Changed SHA for same note_id raises NoteRevisionConflict
        w48_edited = Note(
            note_id="2026-W48",
            meeting_date=w48.meeting_date,
            sha256="d" * 64,
            text=w48.text + "\nextra line",
        )
        with pytest.raises(NoteRevisionConflict):
            store.apply_plan(
                note=w48_edited,
                plan=reconcile_changeset(w48_edited, Changeset(note_id="2026-W48", ops=[]), {}),
                run_id="r4",
                provider="test",
                model="test",
                approved_at="2026-12-16T00:00:00Z",
            )

        # Gate log tracks rejected/needs_human entries
        bad_note = Note(
            note_id="2026-W50",
            meeting_date=date(2026, 12, 8),
            sha256="e" * 64,
            text="- release-lead will ship docs cleanly.",
        )
        bad_cs = Changeset(
            note_id="2026-W50",
            ops=[
                CommitmentOp(
                    op="new",
                    subject="Ship docs",
                    owner_role="release-lead",
                    due=None,
                    source_quote="release-lead will ship docs cleanly.",
                )
            ],
        )
        store.apply_plan(
            note=bad_note,
            plan=reconcile_changeset(bad_note, bad_cs, store.fold()),
            run_id="r5",
            provider="test",
            model="test",
            approved_at="2026-12-16T00:00:00Z",
        )
        assert len(store.list_gate_log()) >= 1

    # Direct SQLite row tamper breaks hash-chain check
    raw_conn = sqlite3.connect(str(db_path))
    raw_conn.execute("UPDATE ledger_events SET subject = 'tampered' WHERE seq = 1")
    raw_conn.commit()
    raw_conn.close()

    with LedgerStore(db_path) as store:
        ok, broken_seq = store.verify_chain()
        assert ok is False
        assert broken_seq == 1
        store.reset()
        assert store.head_seq() == 0
        assert store.list_events() == []


def test_memory_mirror_closures_idempotent_upsert_and_handover(spaced_tmp_dir: Path) -> None:
    db_path = spaced_tmp_dir / "ledger.db"
    rt_src = spaced_tmp_dir / "rt_src"
    rt_dst = spaced_tmp_dir / "rt_dst"

    with LedgerStore(db_path) as store:
        for n in load_notes_from_dir(_CORPUS):
            plan = reconcile_changeset(n, corpus_changesets()[n.note_id], store.fold())
            store.apply_plan(
                note=n,
                plan=plan,
                run_id="seed",
                provider="offline",
                model="offline",
                approved_at="2026-12-16T00:00:00Z",
            )
        events = store.list_events()

        with (
            open_runtime("offline-fake", data_dir=rt_src, memory_enabled=True) as src_bundle,
            open_runtime("offline-fake", data_dir=rt_dst, memory_enabled=True) as dst_bundle,
        ):
            mirror = MemoryMirror(src_bundle.runtime)
            mirror.sync_from_events("default", events)
            dues_first = mirror.active_dues_by_commitment("default")
            # Re-sync must be idempotent via stable key upsert (4 open commitments only)
            mirror.sync_from_events("default", events)
            dues_second = mirror.active_dues_by_commitment("default")
            assert dues_first == dues_second
            assert "c-04" not in dues_second  # done closure retired c-04 from active store
            assert set(dues_second.keys()) == {"c-01", "c-02", "c-03", "c-05"}

            report = handover_memory(
                source_runtime=src_bundle.runtime,
                target_runtime=dst_bundle.runtime,
                store=store,
                ledger_name="default",
            )
            assert report.exported_records >= 4
            assert report.open_count == 4
            assert report.target_active_count == 4
            assert report.partial_import_records == 0


def test_tools_closed_cid_control_chars_atomic_failure_and_receipts(
    spaced_tmp_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db_path = spaced_tmp_dir / "ledger.db"
    outbox_dir = spaced_tmp_dir / "outbox"
    notes = {n.note_id: n for n in load_notes_from_dir(_CORPUS)}

    with LedgerStore(db_path) as store:
        for n in notes.values():
            plan = reconcile_changeset(n, corpus_changesets()[n.note_id], store.fold())
            store.apply_plan(
                note=n,
                plan=plan,
                run_id="seed",
                provider="offline",
                model="offline",
                approved_at="2026-12-16T00:00:00Z",
            )

    ctx = ToolContext(store=None, notes_by_id=notes, outbox_dir=outbox_dir, db_path=db_path)
    nudge = build_nudge_tool(ctx)

    # Closed commitment c-04 rejected
    with pytest.raises(ValueError, match="not an open"):
        nudge(commitment_id="c-04", text="Should not write")

    # Control characters stripped and >4000 rejected cleanly
    sanitized = sanitize_nudge_text("Hi\x00 release\x07\nlead")
    assert "\x00" not in sanitized
    assert "\x07" not in sanitized
    assert sanitized == "Hi release\nlead"
    with pytest.raises(ValueError, match="exceeds"):
        sanitize_nudge_text("x" * 4500)

    # Normal write records relative path, bytes, sha256, overwrote=False -> then True
    r1 = nudge(commitment_id="c-01", text="First clean draft")
    assert r1["path"] == "outbox/c-01.md"
    assert r1["overwrote"] is False
    r2 = nudge(commitment_id="c-01", text="Second clean draft")
    assert r2["overwrote"] is True
    assert len(ctx.write_receipts) == 2

    # Atomic replace failure preserves previous content intact
    original_bytes = (outbox_dir / "c-01.md").read_bytes()

    def _boom_replace(_src: Any, _dst: Any) -> None:
        raise OSError("disk full")

    monkeypatch.setattr(os, "replace", _boom_replace)
    with pytest.raises(OSError, match="disk full"):
        nudge(commitment_id="c-01", text="Corrupted replacement")
    assert (outbox_dir / "c-01.md").read_bytes() == original_bytes
    monkeypatch.undo()

    # Symlink target outside outbox must never be overwritten via atomic os.replace
    outside = spaced_tmp_dir / "outside_secret.txt"
    outside.write_text("KEEP_INTACT", encoding="utf-8")
    link_path = outbox_dir / "c-02.md"
    try:
        link_path.symlink_to(outside)
    except OSError:
        pass
    else:
        nudge(commitment_id="c-02", text="Replace symlink cleanly")
        assert outside.read_text(encoding="utf-8") == "KEEP_INTACT"
