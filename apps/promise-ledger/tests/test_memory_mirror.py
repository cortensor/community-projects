"""Tests for OpenMinion MemoryService mirroring, handover fallback, and upstream FK bug."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from promise_ledger.demo_data import corpus_changesets
from promise_ledger.memory_mirror import MemoryMirror, handover_memory
from promise_ledger.notes import load_notes_from_dir
from promise_ledger.reconcile import reconcile_changeset
from promise_ledger.runtime import open_runtime
from promise_ledger.store import LedgerStore


def _populate_store(db_path: Path) -> LedgerStore:
    corpus = Path(__file__).resolve().parents[1] / "examples" / "corpus"
    notes = load_notes_from_dir(corpus)
    changesets = corpus_changesets()
    store = LedgerStore(db_path)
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
    return store


def test_handover_absorbs_upstream_fk_crash_by_rebuilding_from_ledger(
    spaced_tmp_dir: Path,
) -> None:
    with _populate_store(spaced_tmp_dir / "ledger.db") as store:
        events = store.list_events()
        with open_runtime(
            "offline-fake",
            data_dir=spaced_tmp_dir / "src",
            memory_enabled=True,
            api_key_override="fake-key",
        ) as src_bundle:
            MemoryMirror(src_bundle.runtime).sync_from_events("demo", events)
            with open_runtime(
                "offline-fake",
                data_dir=spaced_tmp_dir / "dst",
                memory_enabled=True,
                api_key_override="fake-key",
            ) as dst_bundle:
                report = handover_memory(
                    source_runtime=src_bundle.runtime,
                    target_runtime=dst_bundle.runtime,
                    store=store,
                    ledger_name="demo",
                )
                assert report.exported_records >= 2
                assert report.upstream_import_succeeded is False
                assert report.upstream_error is not None
                assert "FOREIGN KEY constraint failed" in report.upstream_error
                assert report.rebuilt_from_ledger is True
                assert report.target_active_count >= 4

                dst_dues = MemoryMirror(dst_bundle.runtime).active_dues_by_commitment("demo")
                assert dst_dues["c-01"] == [date(2026, 12, 18)]


@pytest.mark.xfail(
    strict=True,
    reason=(
        "Upstream OpenMinion 0.1.27 bug (openminion/openminion#1208): "
        "SQLite MemoryService.import_bundle_snapshot crashes with IntegrityError "
        "(FOREIGN KEY constraint failed) on superseded records due to mutual self-FK "
        "cycle (superseded_by_id <-> supersedes_id). "
        "See docs/findings/memory-sqlite-bundle-import-fk.md"
    ),
)
def test_upstream_sqlite_bundle_import_with_superseded_records_succeeds(
    spaced_tmp_dir: Path,
) -> None:
    with _populate_store(spaced_tmp_dir / "ledger.db") as store:
        events = store.list_events()
        with open_runtime(
            "offline-fake",
            data_dir=spaced_tmp_dir / "src-raw",
            memory_enabled=True,
            api_key_override="fake-key",
        ) as src_bundle:
            src_mirror = MemoryMirror(src_bundle.runtime)
            src_mirror.sync_from_events("raw", events)
            snapshot = src_mirror.export_snapshot("raw")
            with open_runtime(
                "offline-fake",
                data_dir=spaced_tmp_dir / "dst-raw",
                memory_enabled=True,
                api_key_override="fake-key",
            ) as dst_bundle:
                dst_mirror = MemoryMirror(dst_bundle.runtime)
                # Expected: import succeeds without IntegrityError once upstream fixes merger.py
                res = dst_mirror.import_snapshot_raw(snapshot)
                assert res.applied is True
