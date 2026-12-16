"""Sole module importing OpenMinion's internal MemoryService API (version-guarded).

OpenMinion 0.1.27 does not expose a public programmatic API for write_record,
supersede_by_contradiction, or bundle export/import. All internal imports are
isolated here with an explicit version check and ledger-rebuild fallback.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import date
from typing import Any

import openminion
from openminion import APIRuntime

from promise_ledger.models import LedgerEvent
from promise_ledger.store import LedgerStore

SUPPORTED_OPENMINION_VERSION = "0.1.27"
_DUE_RE = re.compile(r"\bdue=(\d{4}-\d{2}-\d{2}|none)\b")


def _assert_supported_version() -> None:
    actual = getattr(openminion, "__version__", "unknown")
    if actual != SUPPORTED_OPENMINION_VERSION:
        raise RuntimeError(
            f"memory_mirror.py relies on internal openminion.modules.memory APIs "
            f"verified on {SUPPORTED_OPENMINION_VERSION}, found {actual!r}."
        )


def _import_portability_models() -> tuple[Any, Any]:
    _assert_supported_version()
    from openminion.modules.memory.portability.models import (
        MemoryBundleExportOptions,
        MemoryBundleImportOptions,
    )

    return MemoryBundleExportOptions, MemoryBundleImportOptions


def commitment_scope(ledger_name: str) -> str:
    return f"session:pl:{ledger_name}:memory"


def _format_record_content(ev: LedgerEvent, *, status_label: str = "open") -> str:
    due_s = ev.due.isoformat() if (ev.due and status_label == "open") else "none"
    return (
        f"commitment={ev.commitment_id} subject={ev.subject} "
        f"owner={ev.owner_role} due={due_s} status={status_label} note={ev.note_id}"
    )


def _parse_due_from_content(content: str) -> date | None:
    m = _DUE_RE.search(content)
    if not m or m.group(1) == "none":
        return None
    return date.fromisoformat(m.group(1))


@dataclass
class HandoverReport:
    """Result of mirroring and transferring memory across runtimes."""

    scope: str
    exported_records: int
    upstream_import_succeeded: bool
    upstream_error: str | None
    rebuilt_from_ledger: bool
    target_active_count: int
    open_count: int = 0
    partial_import_records: int = 0


class MemoryMirror:
    """Project LedgerEvents into OpenMinion's SQLite MemoryService and handle handover."""

    def __init__(self, runtime: APIRuntime, agent_id: str = "ledger") -> None:
        _assert_supported_version()
        self._assembly = runtime.resolve_memory_assembly(agent_id)
        self._service = self._assembly.service

    def sync_from_events(
        self,
        ledger_name: str,
        events: list[LedgerEvent],
        *,
        scope_override: str | None = None,
        skip_supersede: bool = False,
    ) -> dict[str, str]:
        """Mirror ordered ledger events into MemoryService using supersede_by_contradiction."""
        scope = scope_override or commitment_scope(ledger_name)
        latest_record_by_cid: dict[str, str] = {}

        for ev in events:
            if ev.op not in {"new", "move", "done", "drop"}:
                continue
            key = f"{ev.commitment_id}:{ev.event_id}"
            is_closure = ev.op in {"done", "drop"}
            rec_id = self._service.write_record(
                scope=scope,
                record_type="fact",
                key=key,
                title=f"{ev.commitment_id}: {ev.subject}",
                content=_format_record_content(
                    ev,
                    status_label="closed" if is_closure else "open",
                ),
            )
            prev_id = latest_record_by_cid.get(ev.commitment_id)
            if prev_id is not None and prev_id != rec_id:
                if is_closure:
                    # Retire closed commitments cleanly regardless of move-fault injection
                    self._service.supersede_by_contradiction(
                        prev_id,
                        rec_id,
                        reason=f"{ev.op} in {ev.note_id}",
                    )
                elif ev.op == "move" and not skip_supersede:
                    self._service.supersede_by_contradiction(
                        prev_id,
                        rec_id,
                        reason=f"moved in {ev.note_id}",
                    )
            latest_record_by_cid[ev.commitment_id] = rec_id

        return latest_record_by_cid

    def active_dues_by_commitment(
        self,
        ledger_name: str,
        *,
        scope_override: str | None = None,
    ) -> dict[str, list[date | None]]:
        """Read active (non-superseded, non-deleted, non-closed) dues from memory store."""
        records = (
            getattr(
                self.export_snapshot(ledger_name, scope_override=scope_override),
                "records",
                [],
            )
            or []
        )
        out: dict[str, list[date | None]] = {}
        for rec in records:
            if getattr(rec, "is_deleted", False) or getattr(rec, "superseded_by_id", None):
                continue
            content = str(getattr(rec, "content", ""))
            if "status=closed" in content:
                continue
            key = str(getattr(rec, "key", "") or "")
            cid = key.split(":", 1)[0] if ":" in key else key
            if not cid:
                continue
            due = _parse_due_from_content(content)
            out.setdefault(cid, []).append(due)
        return out

    def export_snapshot(
        self,
        ledger_name: str,
        *,
        scope_override: str | None = None,
    ) -> Any:
        export_cls, _ = _import_portability_models()
        scope = scope_override or commitment_scope(ledger_name)
        return self._service.export_bundle_snapshot(export_cls(scopes=[scope]))

    def import_snapshot_raw(
        self,
        snapshot: Any,
        *,
        conflict_mode: str = "skip",
        id_mode: str = "preserve",
    ) -> Any:
        _, import_cls = _import_portability_models()
        return self._service.import_bundle_snapshot(
            snapshot,
            import_cls(conflict_mode=conflict_mode, id_mode=id_mode),
        )


def handover_memory(
    *,
    source_runtime: APIRuntime,
    target_runtime: APIRuntime,
    store: LedgerStore,
    ledger_name: str,
    agent_id: str = "ledger",
) -> HandoverReport:
    """Export memory from source_runtime and import into target_runtime.

    On upstream SQLite FK IntegrityError (superseded record cycle), records any
    partial import count and rebuilds target_runtime deterministically from the ledger.
    """
    src_mirror = MemoryMirror(source_runtime, agent_id=agent_id)
    dst_mirror = MemoryMirror(target_runtime, agent_id=agent_id)
    snapshot = src_mirror.export_snapshot(ledger_name)
    exported_count = len(getattr(snapshot, "records", []) or [])
    events = store.list_events()
    open_count = sum(1 for c in store.fold().values() if c.status == "open")

    upstream_ok = False
    upstream_err: str | None = None
    rebuilt = False
    partial_count = 0

    try:
        dst_mirror.import_snapshot_raw(snapshot, conflict_mode="skip", id_mode="preserve")
        upstream_ok = True
    except sqlite3.IntegrityError as exc:
        upstream_err = f"{type(exc).__name__}: {exc}"
        pre_snap = dst_mirror.export_snapshot(ledger_name)
        partial_count = len(getattr(pre_snap, "records", []) or [])
        dst_mirror.sync_from_events(ledger_name, events)
        rebuilt = True

    active_map = dst_mirror.active_dues_by_commitment(ledger_name)
    target_active = sum(len(v) for v in active_map.values())
    return HandoverReport(
        scope=commitment_scope(ledger_name),
        exported_records=exported_count,
        upstream_import_succeeded=upstream_ok,
        upstream_error=upstream_err,
        rebuilt_from_ledger=rebuilt,
        target_active_count=target_active,
        open_count=open_count,
        partial_import_records=partial_count,
    )
