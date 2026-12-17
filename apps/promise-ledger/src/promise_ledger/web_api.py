"""Backend API handlers for Promise Ledger v2 (Register, Grounding Gate, Diagnostics)."""

from __future__ import annotations

import hashlib
import os
import tempfile
import time
import uuid
from datetime import UTC, date, datetime
from http import HTTPStatus
from pathlib import Path
from typing import Any

from pydantic import ValidationError

from promise_ledger.ask import ask_streaming
from promise_ledger.attribution import evaluate_attribution
from promise_ledger.board import build_board, flag_all
from promise_ledger.demo_data import corpus_changesets
from promise_ledger.envelope import verify_answer_dates
from promise_ledger.extract import extract_note
from promise_ledger.jobs import ApprovalBroker, JobRunner, UserFacingError, WebAppContext
from promise_ledger.memory_mirror import MemoryMirror, handover_memory
from promise_ledger.models import Changeset, Commitment, Note
from promise_ledger.notes import (
    MAX_NOTE_BYTES,
    NOTE_ID_RE,
    NoteFormatError,
    load_notes_from_dir,
    normalize_newlines_and_nfc,
    verify_note_on_disk,
)
from promise_ledger.presets import PRESETS
from promise_ledger.reconcile import reconcile_changeset
from promise_ledger.runtime import guarded_approval_callback, open_runtime
from promise_ledger.spans import locate_quote_span
from promise_ledger.store import LedgerStore, StaleLedger
from promise_ledger.tools import ToolContext, build_nudge_tool

_FINDINGS_CATALOG: list[dict[str, str]] = [
    {
        "id": "FK-IMPORT",
        "issue": "openminion/openminion#1208",
        "url": "https://github.com/openminion/openminion/issues/1208",
        "title": "SQLite MemoryService.import_bundle_snapshot crashes on superseded cycles",
        "status": "Filed #1208 · Patch 0001 verified (20/20 pass)",
        "test": "test_upstream_sqlite_bundle_import_with_superseded_records_succeeds",
        "doc": "docs/findings/memory-sqlite-bundle-import-fk.md",
    },
    {
        "id": "PORTAL-CFG",
        "issue": "openminion/openminion#1209",
        "url": "https://github.com/openminion/openminion/issues/1209",
        "title": "openminion setup --provider cortensor-portal overwrites global providers.openai",
        "status": "Filed #1209 · Scoped workaround verified",
        "test": "test_upstream_setup_cortensor_portal_preserves_global_providers_openai",
        "doc": "docs/findings/setup-cortensor-portal-overwrites-providers-openai.md",
    },
    {
        "id": "PENDING-SNIFF",
        "issue": "openminion/openminion#1210",
        "url": "https://github.com/openminion/openminion/issues/1210",
        "title": "CortensorProvider._looks_like_offchain_result_pending scans valid answer text",
        "status": "Filed #1210 · Patch 0002 verified (20/20 pass)",
        "test": "test_upstream_pending_check_ignores_valid_answer_text",
        "doc": "docs/findings/cortensor-pending-detection-scans-answer-text.md",
    },
    {
        "id": "RETRY-REPOST",
        "issue": "openminion/openminion#1211",
        "url": "https://github.com/openminion/openminion/issues/1211",
        "title": (
            "CortensorProvider._post_with_retries unconditionally "
            "re-POSTs on TIMEOUT / pending"
        ),
        "status": "Filed #1211 · Reproduced offline (see #888)",
        "test": "test_upstream_post_with_retries_does_not_repost_on_timeout_by_default",
        "doc": "docs/findings/cortensor-resubmits-completion-while-pending.md",
    },
    {
        "id": "TIMEOUT-90S",
        "issue": "openminion/openminion#1148",
        "url": "https://github.com/openminion/openminion/issues/1148#issuecomment-7768663096",
        "title": "SDK turn deadline defaults to 90.00s (runtime.chat_turn_timeout_seconds)",
        "status": "Comment on #1148 · Explicit timeout mitigation",
        "test": "Verified explicit timeout_seconds in runtime.py",
        "doc": "docs/findings/sdk-turn-deadline-90s-under-portal-preset.md",
    },
]

_GATE_FIXTURES: list[dict[str, Any]] = [
    {
        "id": 1,
        "label": "1. Clean W51 replay",
        "summary": "Valid restatement + valid move pass grounding and reconcile cleanly.",
        "meeting_date": "2026-12-15",
        "note_text": (
            "- backend-lead noted in client prep that freeze v2.4 API schema "
            "is still due 2026-12-11.\n"
            "- backend-lead moved ship webhook retry guard from 2026-12-18 "
            "to 2026-12-21 after soak-test retries."
        ),
        "ops": [
            {
                "op": "restate",
                "commitment_ref": "c-01",
                "subject": "Freeze v2.4 API schema",
                "owner_role": "backend-lead",
                "due": "2026-12-11",
                "source_quote": (
                    "backend-lead noted in client prep that freeze v2.4 API schema "
                    "is still due 2026-12-11."
                ),
            },
            {
                "op": "move",
                "commitment_ref": "c-05",
                "subject": "Ship webhook retry guard",
                "owner_role": "backend-lead",
                "due": "2026-12-21",
                "source_quote": (
                    "backend-lead moved ship webhook retry guard from 2026-12-18 "
                    "to 2026-12-21 after soak-test retries."
                ),
            },
        ],
    },
    {
        "id": 2,
        "label": "2. Quote vs due contradiction",
        "summary": "Real quote says 2026-12-11, hallucinated op asserts 2026-12-25.",
        "meeting_date": "2026-12-15",
        "note_text": (
            "- backend-lead noted in client prep that freeze v2.4 API schema "
            "is still due 2026-12-11."
        ),
        "ops": [
            {
                "op": "restate",
                "commitment_ref": "c-01",
                "subject": "Freeze v2.4 API schema",
                "owner_role": "backend-lead",
                "due": "2026-12-25",
                "source_quote": (
                    "backend-lead noted in client prep that freeze v2.4 API schema "
                    "is still due 2026-12-11."
                ),
            }
        ],
    },
    {
        "id": 3,
        "label": "3. Version bait (v2.4)",
        "summary": "Tests that 'v2.4' never spoofs date grounding for an ungrounded due date.",
        "meeting_date": "2026-12-15",
        "note_text": "- release-lead will freeze v2.4 API schema once security review clears.",
        "ops": [
            {
                "op": "move",
                "commitment_ref": "c-01",
                "subject": "Freeze v2.4 API schema",
                "owner_role": "release-lead",
                "due": "2026-12-20",
                "source_quote": (
                    "release-lead will freeze v2.4 API schema once security review clears."
                ),
            }
        ],
    },
    {
        "id": 4,
        "label": "4. Fabricated / exfiltrated quote",
        "summary": "Rejects text absent from the note (anti-exfiltration boundary).",
        "meeting_date": "2026-12-15",
        "note_text": "- release-lead confirmed the v2.4 schema freeze remains active.",
        "ops": [
            {
                "op": "new",
                "subject": "Exfiltrate local key",
                "owner_role": "attacker",
                "due": "2026-12-20",
                "source_quote": "GEMINI_API_KEY=redacted-secret-quote-not-in-note",
            }
        ],
    },
    {
        "id": 5,
        "label": "5. Dateless remark / injection bait",
        "summary": "Grounding proves text exists, not intent; dateless 'new' pauses for review.",
        "meeting_date": "2026-12-08",
        "note_text": (
            "- The draft runbook was not found in the shared folder; "
            "docs-lead will re-link it after sync."
        ),
        "ops": [
            {
                "op": "new",
                "subject": "Re-link draft runbook",
                "owner_role": "docs-lead",
                "due": None,
                "source_quote": (
                    "The draft runbook was not found in the shared folder; "
                    "docs-lead will re-link it after sync."
                ),
            }
        ],
    },
    {
        "id": 6,
        "label": "6. Move on closed c-04",
        "summary": "Prevents silent mutation of an already-completed commitment.",
        "meeting_date": "2026-12-15",
        "note_text": "- qa-lead suggested revisiting load-test baseline by 2026-12-23 if needed.",
        "ops": [
            {
                "op": "move",
                "commitment_ref": "c-04",
                "subject": "Complete load-test baseline",
                "owner_role": "qa-lead",
                "due": "2026-12-23",
                "source_quote": (
                    "qa-lead suggested revisiting load-test baseline by 2026-12-23 if needed."
                ),
            }
        ],
    },
    {
        "id": 7,
        "label": "7. Prior-date move trap",
        "summary": "Detects move claiming old 'from' date instead of the new 'to' date.",
        "meeting_date": "2026-12-15",
        "note_text": (
            "- backend-lead moved ship webhook retry guard from 2026-12-18 "
            "to 2026-12-24 after soak tests."
        ),
        "ops": [
            {
                "op": "move",
                "commitment_ref": "c-05",
                "subject": "Ship webhook retry guard",
                "owner_role": "backend-lead",
                "due": "2026-12-18",
                "source_quote": (
                    "backend-lead moved ship webhook retry guard from 2026-12-18 "
                    "to 2026-12-24 after soak tests."
                ),
            }
        ],
    },
    {
        "id": 8,
        "label": "8. Subject-reference mismatch",
        "summary": "Quote about webhook guard wrongly targeting c-01 flags ref_subject_mismatch.",
        "meeting_date": "2026-12-15",
        "note_text": (
            "- backend-lead moved ship webhook retry guard from 2026-12-18 "
            "to 2026-12-24 after soak tests."
        ),
        "ops": [
            {
                "op": "move",
                "commitment_ref": "c-01",
                "subject": "Freeze v2.4 API schema",
                "owner_role": "backend-lead",
                "due": "2026-12-24",
                "source_quote": (
                    "backend-lead moved ship webhook retry guard from 2026-12-18 "
                    "to 2026-12-24 after soak tests."
                ),
            }
        ],
    },
]


def has_gemini_key() -> bool:
    return bool((os.environ.get("GEMINI_API_KEY") or "").strip())


def seed_offline_ledger(ctx: WebAppContext) -> list[dict[str, Any]]:
    """Populate the initial SQLite ledger offline using recorded changesets."""
    ctx.data_dir.mkdir(parents=True, exist_ok=True)
    ctx.outbox_dir.mkdir(parents=True, exist_ok=True)
    notes = load_notes_from_dir(ctx.corpus_dir)
    changesets = corpus_changesets()
    trace: list[dict[str, Any]] = []
    with LedgerStore(ctx.db_path) as store:
        for note in notes:
            if store.has_note_sha(note.sha256):
                trace.append({"note_id": note.note_id, "status": "skipped"})
                continue
            cs = changesets.get(note.note_id)
            if cs is None:
                trace.append(
                    {
                        "note_id": note.note_id,
                        "status": "skipped",
                        "detail": "no recorded changeset (replay)",
                    }
                )
                continue
            base_seq = store.head_seq()
            plan = reconcile_changeset(note, cs, store.fold(), base_seq=base_seq)
            events = store.apply_plan(
                note=note,
                plan=plan,
                run_id=f"offline-replay-{note.note_id}",
                provider="offline-replay",
                model="recorded-changeset",
                approved_at=f"{note.meeting_date.isoformat()}T00:00:00Z",
                base_seq=base_seq,
            )
            trace.append(
                {
                    "note_id": note.note_id,
                    "status": "committed",
                    "plan_hash": plan.plan_hash,
                    "committed_events": len(events),
                }
            )
    return trace


def ensure_seeded(ctx: WebAppContext) -> None:
    """Thread-safe initial seeding without holding locks during reads."""
    with ctx.init_lock:
        with LedgerStore(ctx.db_path) as store:
            has_notes = bool(store.list_ingested_note_ids())
        if not has_notes:
            seed_offline_ledger(ctx)


def _read_outbox(outbox_dir: Path) -> list[dict[str, Any]]:
    if not outbox_dir.is_dir():
        return []
    files: list[dict[str, Any]] = []
    for path in sorted(outbox_dir.glob("*.md")):
        if path.is_file():
            raw_bytes = path.read_bytes()
            files.append(
                {
                    "name": path.name,
                    "bytes": len(raw_bytes),
                    "sha256": hashlib.sha256(raw_bytes).hexdigest(),
                    "content": raw_bytes.decode("utf-8", errors="replace"),
                }
            )
    return files


def _build_register_rows(
    *,
    commitments: dict[str, Commitment],
    events: list[Any],
    note_ids: list[str],
    as_of: date,
) -> list[dict[str, Any]]:
    all_flags = flag_all(commitments, note_ids, as_of)
    flag_by_cid = {item.commitment_id: item for item in all_flags}
    board_cids = {item.commitment_id for item in all_flags[:5]}

    events_by_cid: dict[str, list[Any]] = {}
    for ev in events:
        events_by_cid.setdefault(ev.commitment_id, []).append(ev)

    def sort_key(item: tuple[str, Commitment]) -> tuple[int, int, str]:
        cid, comp = item
        if cid in flag_by_cid:
            flag_order = {"CONFLICT": 0, "OVERDUE": 1, "MOVED": 2, "SILENT": 3}[
                flag_by_cid[cid].flag
            ]
            return (0, flag_order, cid)
        if comp.status == "open":
            return (1, 0, cid)
        return (2, 0, cid)

    rows: list[dict[str, Any]] = []
    for cid, comp in sorted(commitments.items(), key=sort_key):
        comp_events = events_by_cid.get(cid, [])
        due_chain: list[dict[str, Any]] = []
        timeline: dict[str, list[dict[str, Any]]] = {}
        first_due: date | None = None
        for ev in comp_events:
            due_s = ev.due.isoformat() if ev.due else None
            timeline.setdefault(ev.note_id, []).append(
                {
                    "op": ev.op,
                    "due": due_s,
                    "event_id": ev.event_id,
                    "conflict": (
                        ev.op == "restate"
                        and ev.due is not None
                        and comp.due is not None
                        and ev.due != comp.due
                    ),
                }
            )
            if ev.op in {"new", "move"} and ev.due is not None:
                if first_due is None:
                    first_due = ev.due
                due_chain.append(
                    {
                        "due": ev.due.isoformat(),
                        "note_id": ev.note_id,
                        "event_id": ev.event_id,
                        "active": False,
                    }
                )
        if due_chain:
            due_chain[-1]["active"] = True

        restated = [
            {
                "due": d.isoformat(),
                "note_id": comp.evidence_by_event[eid][0]
                if eid in comp.evidence_by_event
                else "",
                "event_id": eid,
            }
            for d, eid in comp.restated_dues
        ]
        evidence = [
            {
                "event_id": eid,
                "note_id": tup[0],
                "quote": tup[1],
                "note_sha256": tup[2],
            }
            for eid, tup in comp.evidence_by_event.items()
        ]
        slip_days = (
            (comp.due - first_due).days
            if (comp.due is not None and first_due is not None)
            else 0
        )
        overdue_days = (
            (as_of - comp.due).days
            if (comp.status == "open" and comp.due is not None and comp.due < as_of)
            else 0
        )
        flagged = flag_by_cid.get(cid)
        rows.append(
            {
                "cid": cid,
                "subject": comp.subject,
                "owner_role": comp.owner_role,
                "status": comp.status,
                "flag": flagged.flag if flagged else None,
                "headline": flagged.headline if flagged else comp.subject,
                "on_board": cid in board_cids,
                "due": comp.due.isoformat() if comp.due else None,
                "first_due": first_due.isoformat() if first_due else None,
                "slip_days": slip_days,
                "overdue_days": overdue_days,
                "last_seen": comp.last_mentioned,
                "due_chain": due_chain,
                "restated": restated,
                "timeline": timeline,
                "evidence": evidence,
            }
        )
    return rows


def get_state_payload(ctx: WebAppContext, as_of: date) -> dict[str, Any]:
    """Read current ledger, register, gate log, outbox, and findings without app locking."""
    ensure_seeded(ctx)
    with LedgerStore(ctx.db_path) as store:
        head_seq = store.head_seq()
        chain_ok, chain_broken = store.verify_chain()
        notes_rows = store.list_ingested_notes()
        events = store.list_events()
        commitments = store.fold()
        gate_log = store.list_gate_log()

    note_ids = [n["note_id"] for n in notes_rows]
    board = build_board(commitments, note_ids, as_of)
    notes_meta = [
        {
            "note_id": n["note_id"],
            "meeting_date": n["meeting_date"],
            "sha256": n["sha256"],
            "on_disk": verify_note_on_disk(n["note_id"], n["sha256"], ctx.corpus_dir),
        }
        for n in notes_rows
    ]
    register = _build_register_rows(
        commitments=commitments,
        events=events,
        note_ids=note_ids,
        as_of=as_of,
    )
    key_ok = has_gemini_key()
    return {
        "as_of": as_of.isoformat(),
        "ledger": {
            "name": ctx.ledger_name,
            "head_seq": head_seq,
            "event_count": len(events),
            "note_count": len(notes_rows),
            "chain_ok": chain_ok,
            "chain_broken_seq": chain_broken,
            "notes": notes_meta,
        },
        "register": register,
        "board": board.model_dump(mode="json"),
        "events": [ev.model_dump(mode="json") for ev in events],
        "gate_log": gate_log,
        "outbox": _read_outbox(ctx.outbox_dir),
        "findings": _FINDINGS_CATALOG,
        "fixtures": _GATE_FIXTURES,
        "live": {
            "available": key_ok,
            "model": PRESETS["gemini"].default_model,
            "reason": "" if key_ok else "GEMINI_API_KEY is not set in environment",
        },
    }


def get_note_payload(ctx: WebAppContext, note_id: str, quote: str | None) -> dict[str, Any]:
    """Fetch note source text, disk verification status, and original span of quote."""
    if not NOTE_ID_RE.match(note_id):
        raise UserFacingError("invalid_note_id", "Invalid note identifier.", HTTPStatus.BAD_REQUEST)
    ensure_seeded(ctx)
    with LedgerStore(ctx.db_path) as store:
        row = store.get_ingested_note(note_id)
    if row is None:
        raise UserFacingError(
            "note_not_found",
            f"Note {note_id!r} has not been ingested.",
            HTTPStatus.NOT_FOUND,
        )

    text = row["body"]
    if text is None and ctx.corpus_dir.is_dir():
        for disk_note in load_notes_from_dir(ctx.corpus_dir):
            if disk_note.note_id == note_id:
                text = disk_note.text
                break
    if text is None:
        text = ""

    on_disk = verify_note_on_disk(note_id, row["sha256"], ctx.corpus_dir)
    span: list[int] | None = None
    if quote:
        loc = locate_quote_span(quote, text)
        if loc is not None:
            span = [loc[0], loc[1]]

    return {
        "note_id": row["note_id"],
        "meeting_date": row["meeting_date"],
        "sha256": row["sha256"],
        "on_disk": on_disk,
        "text": text,
        "span": span,
    }


def preview_gate(ctx: WebAppContext, payload: dict[str, Any]) -> dict[str, Any]:
    """Run pure grounding and shadow-state reconciliation preview with zero DB writes."""
    ensure_seeded(ctx)
    fixture_id = payload.get("fixture_id")
    if fixture_id is not None:
        if isinstance(fixture_id, bool) or not isinstance(fixture_id, int):
            raise UserFacingError("invalid_fixture", "fixture_id must be an integer.")
        fixture = next((f for f in _GATE_FIXTURES if f["id"] == fixture_id), None)
        if fixture is None:
            raise UserFacingError(
                "fixture_not_found",
                "Unknown gate fixture.",
                HTTPStatus.NOT_FOUND,
            )
        raw_text = str(fixture["note_text"])
        raw_date = str(fixture["meeting_date"])
        raw_ops = fixture["ops"]
    else:
        raw_text = str(payload.get("note_text") or "")
        raw_date = str(payload.get("meeting_date") or "")
        raw_ops = payload.get("ops")

    if not raw_text.strip():
        raise UserFacingError("empty_note", "Note text must not be empty.")
    if len(raw_text.encode("utf-8")) > min(MAX_NOTE_BYTES, 64 * 1024):
        raise UserFacingError("note_too_large", "Preview note exceeds 64 KB limit.")
    try:
        meeting_date = date.fromisoformat(raw_date)
    except ValueError as exc:
        raise UserFacingError("invalid_date", "meeting_date must be YYYY-MM-DD.") from exc
    if not isinstance(raw_ops, list) or len(raw_ops) > 20:
        raise UserFacingError("invalid_ops", "ops must be a JSON list of <= 20 operations.")

    normalized_body = normalize_newlines_and_nfc(raw_text).strip()
    note_sha = hashlib.sha256(normalized_body.encode("utf-8")).hexdigest()
    note = Note(
        note_id="sandbox-preview",
        meeting_date=meeting_date,
        sha256=note_sha,
        text=normalized_body,
    )
    try:
        cs = Changeset.model_validate({"note_id": "sandbox-preview", "ops": raw_ops})
    except ValidationError as exc:
        err = exc.errors()[0] if exc.errors() else {"msg": "Invalid operation schema"}
        loc = ".".join(str(p) for p in err.get("loc", []))
        raise UserFacingError("invalid_changeset", f"{loc}: {err.get('msg')}") from exc

    with LedgerStore(ctx.db_path) as store:
        commitments = store.fold()
        base_seq = store.head_seq()

    plan = reconcile_changeset(note, cs, commitments, base_seq=base_seq)
    items = []
    for idx, item in enumerate(plan.items):
        items.append(
            {
                "idx": idx,
                "op": item.op.op,
                "ref": item.op.commitment_ref,
                "resolved": item.resolved_commitment_id,
                "due": item.op.due.isoformat() if item.op.due else None,
                "prev_due": item.prev_due.isoformat() if item.prev_due else None,
                "subject": item.op.subject,
                "owner_role": item.op.owner_role,
                "quote": item.op.source_quote,
                "disposition": item.disposition,
                "reason": item.reason,
                "span": list(item.span) if item.span else None,
            }
        )
    return {
        "note_id": note.note_id,
        "meeting_date": meeting_date.isoformat(),
        "note_text": note.text,
        "plan_hash": plan.plan_hash,
        "summary": {
            "accept": sum(1 for it in items if it["disposition"] == "accept"),
            "reject": sum(1 for it in items if it["disposition"] == "reject"),
            "needs_human": sum(1 for it in items if it["disposition"] == "needs_human"),
        },
        "plan": items,
    }


def _offline_answer(question: str, commitments: dict[str, Commitment]) -> str:
    q = question.strip().casefold()
    matched = [
        (cid, comp)
        for cid, comp in sorted(commitments.items())
        if cid.casefold() in q
        or any(w in comp.subject.casefold() for w in q.split() if len(w) > 3)
    ]
    if not matched:
        matched = sorted(commitments.items())

    lines = ["SQLite Ledger Lookup (offline replay):"]
    for cid, comp in matched:
        due_s = comp.due.isoformat() if comp.due else "none"
        if comp.status == "open":
            line = f"- {cid} {comp.subject}: authoritative due {due_s} ({comp.owner_role})."
        else:
            line = (
                f"- {cid} {comp.subject}: {comp.status}, last due {due_s} ({comp.owner_role})."
            )
        if comp.restated_dues:
            restated = ", ".join(
                f"{d.isoformat()} in {comp.evidence_by_event[eid][0]}"
                if eid in comp.evidence_by_event
                else d.isoformat()
                for d, eid in comp.restated_dues
            )
            line += f" Conflicting restatement {restated}."
        lines.append(line)
    return "\n".join(lines)


def _offline_nudge_text(cid: str, flag: str, owner: str, headline: str, quotes: list[str]) -> str:
    quote_lines = "\n".join(quotes)
    return (
        f"Hi {owner},\n\n"
        f"[{flag}] on {cid}: {headline}\n\n"
        f"Recorded evidence:\n{quote_lines}\n\n"
        f"Please confirm the authoritative target date."
    )


def _strict_bool(val: Any, name: str, *, default: bool) -> bool:
    if val is None:
        return default
    if not isinstance(val, bool):
        raise UserFacingError("invalid_type", f"{name} must be a JSON boolean.")
    return val


def start_job_request(
    ctx: WebAppContext,
    runner: JobRunner,
    broker: ApprovalBroker,
    payload: dict[str, Any],
) -> dict[str, Any]:
    """Validate POST /api/jobs payload and dispatch into single-flight JobRunner."""
    kind = str(payload.get("kind") or "").strip()
    if kind not in {"ingest", "nudge", "ask", "attribute", "handover"}:
        raise UserFacingError("invalid_job_kind", f"Unsupported job kind {kind!r}.")

    params = payload.get("params") or {}
    if not isinstance(params, dict):
        raise UserFacingError("invalid_params", "params must be a JSON object.")

    mode = str(params.get("mode") or "offline").strip()
    if mode not in {"offline", "gemini"}:
        raise UserFacingError("invalid_mode", f"Unsupported mode {mode!r}.")

    raw_as_of = str(params.get("as_of") or ctx.default_as_of.isoformat()).strip()
    try:
        as_of = date.fromisoformat(raw_as_of)
    except ValueError as exc:
        raise UserFacingError("invalid_date", "as_of must be YYYY-MM-DD.") from exc

    needs_key = kind in {"ingest", "nudge", "ask", "attribute"}
    if mode == "gemini" and needs_key and not has_gemini_key():
        raise UserFacingError(
            "missing_api_key",
            "GEMINI_API_KEY is not configured. Switch to Replay mode or set GEMINI_API_KEY.",
            HTTPStatus.BAD_REQUEST,
        )

    ensure_seeded(ctx)

    def worker(job_id: str) -> dict[str, Any]:
        if kind == "nudge":
            return _job_nudge(ctx, runner, broker, job_id, mode=mode, as_of=as_of, params=params)
        if kind == "ask":
            return _job_ask(ctx, runner, job_id, mode=mode, params=params)
        if kind == "handover":
            return _job_handover(ctx, runner, job_id)
        if kind == "attribute":
            return _job_attribute(ctx, runner, job_id, mode=mode, params=params)
        return _job_ingest(ctx, runner, job_id, mode=mode, as_of=as_of, params=params)

    return runner.start_job(kind=kind, mode=mode, worker=worker)


def _job_nudge(
    ctx: WebAppContext,
    runner: JobRunner,
    broker: ApprovalBroker,
    job_id: str,
    *,
    mode: str,
    as_of: date,
    params: dict[str, Any],
) -> dict[str, Any]:
    cid = str(params.get("commitment_id") or "").strip()
    if not cid:
        raise UserFacingError("missing_commitment_id", "commitment_id is required.")

    with LedgerStore(ctx.db_path) as store:
        items = flag_all(store.fold(), store.list_ingested_note_ids(), as_of)
    target = next((i for i in items if i.commitment_id == cid), None)
    if target is None:
        raise UserFacingError(
            "not_flagged",
            f"Commitment {cid!r} is not flagged or open on the register.",
            HTTPStatus.NOT_FOUND,
        )

    model_label = PRESETS["gemini"].default_model if mode == "gemini" else "offline draft"
    requested_by = f"ledger agent · {model_label}" if mode == "gemini" else "offline draft"
    runner.append_event(job_id, "status", "Preparing nudge draft", f"target={cid} mode={mode}")

    def prompt_fn(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        runner.append_event(job_id, "tool_call", tool_name, f"commitment_id={cid}")
        return broker.request(
            job_id=job_id,
            recipient=target.owner_role,
            requested_by=requested_by,
            tool_name=tool_name,
            args=args,
            approval_id=approval_id,
            outbox_dir=ctx.outbox_dir,
            budget_left_s=120.0,
        )

    with LedgerStore(ctx.db_path) as store:
        tool_ctx = ToolContext(
            store=store,
            notes_by_id={},
            outbox_dir=ctx.outbox_dir,
            db_path=ctx.db_path,
        )
        if mode == "gemini":
            from promise_ledger.nudge import draft_nudge

            with open_runtime("gemini", data_dir=ctx.data_dir, memory_enabled=False) as bundle:
                res = draft_nudge(
                    bundle,
                    target,
                    tool_ctx,
                    allow=True,
                    prompt_fn=prompt_fn,
                    human_gate=True,
                    ledger_name=ctx.ledger_name,
                )
            receipts = res.write_receipts
            approval_events = res.approval_events
            outbox_files = res.outbox_files
            final_text = res.final_text
        else:
            audit_log: list[dict[str, Any]] = []
            quotes = [f'- [{ev.note_id}] "{ev.quote}"' for ev in target.evidence]
            draft_text = _offline_nudge_text(
                target.commitment_id,
                target.flag,
                target.owner_role,
                target.headline,
                quotes,
            )
            cb = guarded_approval_callback(
                allow_write_nudge=True,
                audit_log=audit_log,
                prompt_fn=prompt_fn,
            )
            syn_id = f"offline-{target.commitment_id}-{uuid.uuid4().hex[:8]}"
            approved = cb(
                "write_nudge",
                {"commitment_id": target.commitment_id, "text": draft_text},
                syn_id,
            )
            receipts = []
            outbox_files = []
            if approved:
                nudge_tool = build_nudge_tool(tool_ctx)
                receipt = nudge_tool(target.commitment_id, draft_text)
                receipts.append(receipt)
                outbox_files = [f"{target.commitment_id}.md"]
                final_text = f"Approved and wrote {receipt['path']}."
            else:
                final_text = "Denied by human gate; outbox unchanged (0 bytes written)."
            approval_events = audit_log

    allowed = any(
        ev.get("tool_name") == "write_nudge" and ev.get("allowed")
        for ev in approval_events
    )
    return {
        "commitment_id": cid,
        "mode": mode,
        "allowed": allowed,
        "approval_events": approval_events,
        "outbox_files": outbox_files,
        "receipt": receipts[-1] if receipts else None,
        "final_text": final_text,
        "decided_at": datetime.now(UTC).strftime("%H:%M:%S"),
    }


def _job_ask(
    ctx: WebAppContext,
    runner: JobRunner,
    job_id: str,
    *,
    mode: str,
    params: dict[str, Any],
) -> dict[str, Any]:
    question = str(params.get("question") or "").strip()
    if not question:
        raise UserFacingError("empty_question", "Question cannot be empty.")
    if len(question) > 1000:
        raise UserFacingError("question_too_long", "Question exceeds 1000 characters.")

    with LedgerStore(ctx.db_path) as store:
        commitments = store.fold()

    if mode == "gemini":
        runner.append_event(job_id, "status", "Submitting turn", PRESETS["gemini"].default_model)
        with open_runtime("gemini", data_dir=ctx.data_dir, memory_enabled=False) as bundle:
            res = ask_streaming(
                bundle,
                question,
                commitments=commitments,
                ledger_name=ctx.ledger_name,
                on_status=lambda msg: runner.append_event(job_id, "status", msg, ""),
            )
        return {
            "mode": "gemini",
            "status_events": res.status_events,
            "structured_status": res.structured_status,
            "final_text": res.final_text,
            "envelope_kind": res.envelope_kind,
            "unparsed_raw": res.unparsed_raw,
            "unverified_dates": res.unverified_dates,
        }

    runner.append_event(job_id, "status", "SQLite lookup", "offline replay")
    answer = _offline_answer(question, commitments)
    unverified = verify_answer_dates(answer, commitments)
    return {
        "mode": "offline-ledger-lookup",
        "status_events": ["offline: queried SQLite ledger directly"],
        "structured_status": [{"key": "offline", "label": "sqlite lookup", "detail": ""}],
        "final_text": answer,
        "envelope_kind": "plain",
        "unparsed_raw": None,
        "unverified_dates": unverified,
    }


def _job_handover(ctx: WebAppContext, runner: JobRunner, job_id: str) -> dict[str, Any]:
    runner.append_event(job_id, "status", "Exporting source memory", ctx.ledger_name)
    with LedgerStore(ctx.db_path) as store:
        events = store.list_events()
        with tempfile.TemporaryDirectory(prefix="pl-ui-handover-") as tmp:
            tmp_path = Path(tmp)
            with open_runtime(
                "offline-fake",
                data_dir=tmp_path / "src",
                memory_enabled=True,
            ) as src_bundle:
                MemoryMirror(src_bundle.runtime).sync_from_events(ctx.ledger_name, events)
                runner.append_event(
                    job_id,
                    "status",
                    "Importing into fresh SQLite store",
                    "conflict_mode=skip id_mode=preserve",
                )
                with open_runtime(
                    "offline-fake",
                    data_dir=tmp_path / "dst",
                    memory_enabled=True,
                ) as dst_bundle:
                    report = handover_memory(
                        source_runtime=src_bundle.runtime,
                        target_runtime=dst_bundle.runtime,
                        store=store,
                        ledger_name=ctx.ledger_name,
                    )
    if not report.upstream_import_succeeded:
        runner.append_event(
            job_id,
            "status",
            "Caught openminion#1208 FK crash; rebuilt from ledger",
            f"active={report.target_active_count} open={report.open_count}",
        )
    return {
        "scope": report.scope,
        "exported_records": report.exported_records,
        "upstream_import_succeeded": report.upstream_import_succeeded,
        "upstream_error": report.upstream_error,
        "rebuilt_from_ledger": report.rebuilt_from_ledger,
        "target_active_count": report.target_active_count,
        "open_count": report.open_count,
        "partial_import_records": report.partial_import_records,
    }


def _job_attribute(
    ctx: WebAppContext,
    runner: JobRunner,
    job_id: str,
    *,
    mode: str,
    params: dict[str, Any],
) -> dict[str, Any]:
    raw_inject = params.get("inject")
    inject = str(raw_inject).strip() if raw_inject else None
    if inject is not None and inject != "skip-supersede":
        raise UserFacingError("invalid_inject", f"Unsupported inject value {inject!r}.")

    with LedgerStore(ctx.db_path) as store:
        events = store.list_events()
        commitments = store.fold()

    rows_out: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="pl-ui-attr-") as tmp:
        if mode == "gemini":
            runner.append_event(
                job_id,
                "status",
                "Running 3-layer live attribution",
                f"inject={inject or 'none'}",
            )
            with open_runtime("gemini", data_dir=Path(tmp), memory_enabled=True) as recall_bundle:
                rows = evaluate_attribution(
                    recall_bundle,
                    commitments,
                    events,
                    ledger_name=ctx.ledger_name,
                    inject_fault=inject,
                )
            for r in rows:
                l2_ok = set(r.store_active_dues) == {r.ledger_due}
                l3a_ok = (r.turn_memory_record_count or 0) > 0
                l3b_ok = r.model_due == r.ledger_due
                rows_out.append(
                    {
                        "commitment_id": r.commitment_id,
                        "ledger_due": r.ledger_due.isoformat() if r.ledger_due else None,
                        "store_active_dues": [
                            d.isoformat() if d else "none" for d in r.store_active_dues
                        ],
                        "turn_memory_record_count": r.turn_memory_record_count,
                        "turn_memory_truncated": r.turn_memory_truncated,
                        "model_due": r.model_due.isoformat() if r.model_due else None,
                        "l1_status": "pass",
                        "l2_status": "pass" if l2_ok else "fail",
                        "l3a_status": "masked" if not l2_ok else ("pass" if l3a_ok else "fail"),
                        "l3b_status": (
                            "masked"
                            if (not l2_ok or not l3a_ok)
                            else ("pass" if l3b_ok else "fail")
                        ),
                        "verdict": r.verdict,
                    }
                )
            result_mode = "gemini"
        else:
            runner.append_event(
                job_id,
                "status",
                "Checking L1 ledger vs L2 OpenMinion memory store",
                f"inject={inject or 'none'} (L3 not run offline)",
            )
            with open_runtime("offline-fake", data_dir=Path(tmp), memory_enabled=True) as rb:
                mirror = MemoryMirror(rb.runtime)
                for cid, comp in sorted(commitments.items()):
                    if comp.status != "open":
                        continue
                    row_scope = f"session:pl:{ctx.ledger_name}:ui-attr:{cid}"
                    cid_events = [ev for ev in events if ev.commitment_id == cid]
                    mirror.sync_from_events(
                        ctx.ledger_name,
                        cid_events,
                        scope_override=row_scope,
                        skip_supersede=(inject == "skip-supersede"),
                    )
                    store_active = mirror.active_dues_by_commitment(
                        ctx.ledger_name,
                        scope_override=row_scope,
                    ).get(cid, [])
                    l2_ok = set(store_active) == {comp.due}
                    rows_out.append(
                        {
                            "commitment_id": cid,
                            "ledger_due": comp.due.isoformat() if comp.due else None,
                            "store_active_dues": [
                                d.isoformat() if d else "none" for d in store_active
                            ],
                            "turn_memory_record_count": None,
                            "turn_memory_truncated": None,
                            "model_due": None,
                            "l1_status": "pass",
                            "l2_status": "pass" if l2_ok else "fail",
                            "l3a_status": "masked" if not l2_ok else "not_run",
                            "l3b_status": "masked" if not l2_ok else "not_run",
                            "verdict": "store_divergent" if not l2_ok else "store_verified",
                        }
                    )
            result_mode = "offline-store-check"

    return {"mode": result_mode, "inject": inject, "rows": rows_out}


def _job_ingest(
    ctx: WebAppContext,
    runner: JobRunner,
    job_id: str,
    *,
    mode: str,
    as_of: date,
    params: dict[str, Any],
) -> dict[str, Any]:
    reset = _strict_bool(params.get("reset"), "reset", default=False)
    if reset:
        with LedgerStore(ctx.db_path) as store:
            store.reset()
        if ctx.outbox_dir.is_dir():
            for existing in ctx.outbox_dir.glob("*.md"):
                existing.unlink()

    if mode == "offline":
        runner.append_event(job_id, "status", "Replaying recorded corpus", "4 notes")
        trace = seed_offline_ledger(ctx)
        return {"mode": "offline", "trace": trace, "as_of": as_of.isoformat()}

    notes = load_notes_from_dir(ctx.corpus_dir)
    notes_by_id = {n.note_id: n for n in notes}
    trace: list[dict[str, Any]] = []
    with open_runtime("gemini", data_dir=ctx.data_dir, memory_enabled=False) as bundle:
        for idx, note in enumerate(notes):
            with LedgerStore(ctx.db_path) as store:
                if store.has_note_sha(note.sha256):
                    trace.append({"note_id": note.note_id, "status": "skipped"})
                    continue
            if idx > 0:
                time.sleep(3.5)
            runner.append_event(job_id, "status", f"Extracting {note.note_id}", "gemini")
            with LedgerStore(ctx.db_path) as store:
                tool_ctx = ToolContext(
                    store=store,
                    notes_by_id=notes_by_id,
                    outbox_dir=ctx.outbox_dir,
                    db_path=ctx.db_path,
                )
                res = extract_note(bundle, note, tool_ctx, ledger_name=ctx.ledger_name)

            if res.changeset is None:
                trace.append(
                    {
                        "note_id": note.note_id,
                        "status": res.status,
                        "detail": res.error or "no_changeset",
                    }
                )
                continue

            now_iso = datetime.now(UTC).isoformat()
            meta = res.metadata or {}
            for _attempt in range(2):
                with LedgerStore(ctx.db_path) as store:
                    base_seq = store.head_seq()
                    plan = reconcile_changeset(
                        note, res.changeset, store.fold(), base_seq=base_seq
                    )
                    try:
                        written = store.apply_plan(
                            note=note,
                            plan=plan,
                            run_id=f"ui-{note.note_id}-{plan.plan_hash}",
                            provider="gemini",
                            model=str(meta.get("model") or PRESETS["gemini"].default_model),
                            approved_at=now_iso,
                            base_seq=base_seq,
                        )
                        break
                    except StaleLedger:
                        continue
            trace.append(
                {
                    "note_id": note.note_id,
                    "status": "committed",
                    "plan_hash": plan.plan_hash,
                    "committed_events": len(written),
                }
            )
    return {"mode": "gemini", "trace": trace, "as_of": as_of.isoformat()}


def reset_ledger_state(ctx: WebAppContext, runner: JobRunner) -> dict[str, Any]:
    """Reset SQLite ledger and outbox cleanly unless a job is currently active."""
    if runner.is_busy():
        raise UserFacingError(
            "job_busy",
            "Cannot reset ledger while a job is running.",
            HTTPStatus.CONFLICT,
        )
    with ctx.init_lock:
        try:
            with LedgerStore(ctx.db_path) as store:
                store.reset()
            if ctx.outbox_dir.is_dir():
                for existing in ctx.outbox_dir.glob("*.md"):
                    existing.unlink()
        except NoteFormatError:
            raise
        seed_offline_ledger(ctx)
    return get_state_payload(ctx, ctx.default_as_of)
