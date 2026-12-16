"""Lightweight stdlib HTTP server and JSON API for the Promise Ledger Web UI."""

from __future__ import annotations

import json
import os
import tempfile
import threading
import time
import uuid
import webbrowser
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from promise_ledger.ask import ask_streaming
from promise_ledger.attribution import classify_attribution, evaluate_attribution
from promise_ledger.board import build_board
from promise_ledger.demo_data import corpus_changesets
from promise_ledger.extract import extract_note
from promise_ledger.memory_mirror import MemoryMirror, handover_memory
from promise_ledger.models import AttributionRow, BoardItem, Commitment
from promise_ledger.notes import load_notes_from_dir
from promise_ledger.nudge import draft_nudge
from promise_ledger.presets import PRESETS
from promise_ledger.reconcile import reconcile_changeset
from promise_ledger.runtime import guarded_approval_callback, open_runtime
from promise_ledger.store import LedgerStore
from promise_ledger.tools import ToolContext, build_nudge_tool

_STATIC_DIR = Path(__file__).resolve().parent / "static"
_STATIC_TYPES: dict[str, str] = {
    "styles.css": "text/css; charset=utf-8",
    "app.js": "application/javascript; charset=utf-8",
}
_MAX_BODY_BYTES = 1_048_576

_FINDINGS_CATALOG: list[dict[str, str]] = [
    {
        "id": "FK-IMPORT",
        "title": "SQLite MemoryService.import_bundle_snapshot FK crash on superseded records",
        "status": "Filed openminion#1208 (0.1.27 + dev)",
        "test": "test_upstream_sqlite_bundle_import_with_superseded_records_succeeds",
        "patch": "0001-memory-import-two-pass-supersession-links.patch",
        "doc": "docs/findings/memory-sqlite-bundle-import-fk.md",
    },
    {
        "id": "F8-PORTAL",
        "title": "openminion setup --provider cortensor-portal overwrites global providers.openai",
        "status": "Filed openminion#1209 (0.1.27 + dev)",
        "test": "test_upstream_f8_setup_cortensor_portal_preserves_global_providers_openai",
        "patch": "Scoped workaround in presets.py (model_connections overrides)",
        "doc": "docs/findings/setup-cortensor-portal-overwrites-providers-openai.md",
    },
    {
        "id": "B-F2-SNIFF",
        "title": "CortensorProvider._looks_like_offchain_result_pending scans answer text",
        "status": "Filed openminion#1210 (0.1.27 + dev)",
        "test": "test_upstream_bf2_not_found_in_answer_text_is_not_pending",
        "patch": "0002-cortensor-pending-check-skip-answer-text.patch",
        "doc": "docs/findings/cortensor-pending-detection-scans-answer-text.md",
    },
    {
        "id": "B-F3-POLL",
        "title": "CortensorProvider._post_with_retries re-POSTs instead of polling offchain result",
        "status": "Filed openminion#1211 (0.1.27 + dev)",
        "test": "test_upstream_bf3_post_with_retries_polls_offchain_endpoint",
        "patch": "Proposed in issue report",
        "doc": "docs/findings/cortensor-resubmits-completion-while-pending.md",
    },
    {
        "id": "TIMEOUT-90S",
        "title": "SDK turn deadline defaults to 90.00s (runtime.chat_turn_timeout_seconds)",
        "status": "Comment on openminion#1148",
        "test": "Verified explicit timeout_seconds in runtime.py",
        "patch": "Mitigated with per-preset TURN_TIMEOUT_S (180s / 900s)",
        "doc": "docs/findings/sdk-turn-deadline-90s-under-portal-preset.md",
    },
]


@dataclass
class WebAppContext:
    """Shared state configuration and write lock for the Web UI server."""

    data_dir: Path
    outbox_dir: Path
    corpus_dir: Path
    ledger_name: str = "default"
    default_as_of: date = date(2026, 12, 16)
    lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def db_path(self) -> Path:
        return self.data_dir / f"{self.ledger_name}.db"


def _has_gemini_key() -> bool:
    return bool((os.environ.get("GEMINI_API_KEY") or "").strip())


def _seed_offline_ledger(ctx: WebAppContext, *, reset: bool = False) -> list[dict[str, Any]]:
    ctx.data_dir.mkdir(parents=True, exist_ok=True)
    ctx.outbox_dir.mkdir(parents=True, exist_ok=True)
    if reset:
        for suffix in ("", "-wal", "-shm"):
            target = Path(f"{ctx.db_path}{suffix}")
            if target.exists():
                target.unlink()
        if ctx.outbox_dir.is_dir():
            for existing in ctx.outbox_dir.glob("*.md"):
                existing.unlink()

    notes = load_notes_from_dir(ctx.corpus_dir)
    changesets = corpus_changesets()
    trace: list[dict[str, Any]] = []
    with LedgerStore(ctx.db_path) as store:
        for note in notes:
            if store.has_note_sha(note.sha256):
                trace.append(
                    {
                        "note_id": note.note_id,
                        "status": "skipped",
                        "detail": "Already ingested (matching SHA-256)",
                    }
                )
                continue
            cs = changesets.get(note.note_id)
            if cs is None:
                continue
            plan = reconcile_changeset(note, cs, store.fold())
            events = store.apply_plan(
                note=note,
                plan=plan,
                run_id=f"offline-replay-{note.note_id}",
                provider="offline-replay",
                model="recorded-changeset",
                approved_at=f"{note.meeting_date.isoformat()}T00:00:00Z",
            )
            trace.append(
                {
                    "note_id": note.note_id,
                    "status": "committed",
                    "plan_hash": plan.plan_hash,
                    "committed_events": len(events),
                    "items": [
                        {
                            "disposition": it.disposition,
                            "reason": it.reason,
                            "op": it.op.op,
                            "commitment_id": it.resolved_commitment_id,
                            "due": it.op.due.isoformat() if it.op.due else None,
                            "quote": it.op.source_quote,
                        }
                        for it in plan.items
                    ],
                }
            )
    return trace


def ensure_seeded(ctx: WebAppContext) -> None:
    """Populate the initial SQLite ledger offline if it does not yet exist."""
    with ctx.lock:
        if not ctx.db_path.is_file():
            _seed_offline_ledger(ctx, reset=False)


def _read_outbox(outbox_dir: Path) -> list[dict[str, str]]:
    if not outbox_dir.is_dir():
        return []
    files: list[dict[str, str]] = []
    for path in sorted(outbox_dir.glob("*.md")):
        if path.is_file():
            files.append(
                {
                    "name": path.name,
                    "content": path.read_text(encoding="utf-8"),
                }
            )
    return files


def build_state_payload(ctx: WebAppContext, as_of: date) -> dict[str, Any]:
    """Read current board, ledger events, and outbox state without secrets."""
    ensure_seeded(ctx)
    with ctx.lock:
        with LedgerStore(ctx.db_path) as store:
            commitments = store.fold()
            note_ids = store.list_ingested_note_ids()
            events = store.list_events()
            board = build_board(commitments, note_ids, as_of)
            outbox_files = _read_outbox(ctx.outbox_dir)

    return {
        "as_of": as_of.isoformat(),
        "has_gemini_key": _has_gemini_key(),
        "board": board.model_dump(mode="json"),
        "commitments": {
            cid: comp.model_dump(mode="json")
            for cid, comp in sorted(commitments.items())
        },
        "events": [ev.model_dump(mode="json") for ev in events],
        "outbox_files": outbox_files,
        "findings": _FINDINGS_CATALOG,
    }


def _offline_answer(question: str, commitments: dict[str, Commitment]) -> str:
    q = question.strip().casefold()
    matched = [
        (cid, comp)
        for cid, comp in sorted(commitments.items())
        if cid.casefold() in q or any(w in comp.subject.casefold() for w in q.split() if len(w) > 3)
    ]
    if not matched:
        matched = sorted(commitments.items())

    lines = ["SQLite Ledger Lookup (offline mode):"]
    for cid, comp in matched:
        due_s = comp.due.isoformat() if comp.due else "unscheduled"
        line = (
            f"- {cid} ({comp.subject}, owner={comp.owner_role}, "
            f"status={comp.status}): authoritative due is {due_s}."
        )
        if comp.restated_dues:
            restated = ", ".join(d.isoformat() for d, _ in comp.restated_dues)
            line += f" Conflicting restatement(s): {restated}."
        lines.append(line)
    return "\n".join(lines)


def _offline_nudge_text(item: BoardItem) -> str:
    quote_lines = "\n".join(f'- [{ev.note_id}] "{ev.quote}"' for ev in item.evidence)
    due_s = item.due.isoformat() if item.due else "unscheduled"
    return (
        f"Hi {item.owner_role},\n\n"
        f"Flag [{item.flag}] on {item.commitment_id} (current ledger due {due_s}):\n"
        f"{item.headline}\n\n"
        f"Evidence:\n{quote_lines}\n\n"
        f"Please confirm the authoritative target date."
    )


def handle_ingest(
    ctx: WebAppContext,
    *,
    mode: str,
    as_of: date,
    reset: bool,
) -> dict[str, Any]:
    with ctx.lock:
        if mode == "offline":
            trace = _seed_offline_ledger(ctx, reset=reset)
            return {
                "mode": "offline",
                "trace": trace,
                "state": _unsafe_read_state(ctx, as_of),
            }

        if not _has_gemini_key():
            raise ValueError(
                "GEMINI_API_KEY is not set in the environment. "
                "Switch to Offline Replay mode or set GEMINI_API_KEY and restart."
            )

        if reset:
            for suffix in ("", "-wal", "-shm"):
                target = Path(f"{ctx.db_path}{suffix}")
                if target.exists():
                    target.unlink()

        notes = load_notes_from_dir(ctx.corpus_dir)
        notes_by_id = {n.note_id: n for n in notes}
        trace = []
        with LedgerStore(ctx.db_path) as store:
            with open_runtime("gemini", data_dir=ctx.data_dir, memory_enabled=False) as bundle:
                tool_ctx = ToolContext(
                    store=store,
                    notes_by_id=notes_by_id,
                    outbox_dir=ctx.outbox_dir,
                )
                for idx, note in enumerate(notes):
                    if store.has_note_sha(note.sha256):
                        trace.append(
                            {
                                "note_id": note.note_id,
                                "status": "skipped",
                                "detail": "Already ingested (matching SHA-256)",
                            }
                        )
                        continue
                    if idx > 0:
                        time.sleep(4.0)
                    res = extract_note(bundle, note, tool_ctx, ledger_name=ctx.ledger_name)
                    now_iso = datetime.now(UTC).isoformat()
                    if res.changeset is None:
                        store.record_run_status(
                            run_id=f"run-{note.note_id}",
                            note_id=note.note_id,
                            note_sha256=note.sha256,
                            preset="gemini",
                            status=res.status,
                            detail=res.error or "no_changeset",
                            created_at=now_iso,
                        )
                        trace.append(
                            {
                                "note_id": note.note_id,
                                "status": res.status,
                                "detail": res.error or "Extraction failed",
                            }
                        )
                        continue

                    meta = res.metadata or {}
                    plan = reconcile_changeset(note, res.changeset, store.fold())
                    events = store.apply_plan(
                        note=note,
                        plan=plan,
                        run_id=f"run-{note.note_id}-{plan.plan_hash}",
                        provider="gemini",
                        model=str(meta.get("model") or PRESETS["gemini"].default_model),
                        approved_at=now_iso,
                    )
                    trace.append(
                        {
                            "note_id": note.note_id,
                            "status": "committed",
                            "plan_hash": plan.plan_hash,
                            "calls": meta.get("llm_calls_count"),
                            "in_tokens": meta.get("total_input_tokens_used"),
                            "ms": meta.get("turn_duration_ms"),
                            "committed_events": len(events),
                            "items": [
                                {
                                    "disposition": it.disposition,
                                    "reason": it.reason,
                                    "op": it.op.op,
                                    "commitment_id": it.resolved_commitment_id,
                                    "due": it.op.due.isoformat() if it.op.due else None,
                                    "quote": it.op.source_quote,
                                }
                                for it in plan.items
                            ],
                        }
                    )
        return {
            "mode": "gemini",
            "trace": trace,
            "state": _unsafe_read_state(ctx, as_of),
        }


def _unsafe_read_state(ctx: WebAppContext, as_of: date) -> dict[str, Any]:
    with LedgerStore(ctx.db_path) as store:
        commitments = store.fold()
        note_ids = store.list_ingested_note_ids()
        events = store.list_events()
        board = build_board(commitments, note_ids, as_of)
    return {
        "as_of": as_of.isoformat(),
        "has_gemini_key": _has_gemini_key(),
        "board": board.model_dump(mode="json"),
        "commitments": {
            cid: comp.model_dump(mode="json")
            for cid, comp in sorted(commitments.items())
        },
        "events": [ev.model_dump(mode="json") for ev in events],
        "outbox_files": _read_outbox(ctx.outbox_dir),
        "findings": _FINDINGS_CATALOG,
    }


def handle_nudge(
    ctx: WebAppContext,
    *,
    commitment_id: str,
    as_of: date,
    allow: bool,
    mode: str,
) -> dict[str, Any]:
    ensure_seeded(ctx)
    with ctx.lock:
        with LedgerStore(ctx.db_path) as store:
            board = build_board(store.fold(), store.list_ingested_note_ids(), as_of)
            target = next((i for i in board.items if i.commitment_id == commitment_id), None)
            if target is None:
                raise ValueError(f"Commitment {commitment_id!r} is not flagged on the board.")
            tool_ctx = ToolContext(store=store, notes_by_id={}, outbox_dir=ctx.outbox_dir)

            if mode == "gemini":
                if not _has_gemini_key():
                    raise ValueError(
                        "GEMINI_API_KEY is missing. Use Offline mode or set GEMINI_API_KEY."
                    )
                with open_runtime(
                    "gemini",
                    data_dir=ctx.data_dir,
                    memory_enabled=False,
                ) as bundle:
                    res = draft_nudge(
                        bundle,
                        target,
                        tool_ctx,
                        allow=allow,
                        ledger_name=ctx.ledger_name,
                    )
                    approval_events = res.approval_events
                    outbox_new = res.outbox_files
                    final_text = res.final_text
            else:
                before_files = (
                    {p.name for p in ctx.outbox_dir.glob("*.md")}
                    if ctx.outbox_dir.is_dir()
                    else set()
                )
                audit_log: list[dict[str, Any]] = []
                cb = guarded_approval_callback(allow_write_nudge=allow, audit_log=audit_log)
                nudge_tool = build_nudge_tool(tool_ctx)
                draft_text = _offline_nudge_text(target)
                approved = cb(
                    "write_nudge",
                    {"commitment_id": target.commitment_id, "text": draft_text},
                    f"offline-{target.commitment_id}-{uuid.uuid4().hex[:6]}",
                )
                if approved:
                    nudge_tool(target.commitment_id, draft_text)
                    final_text = f"Approved and wrote outbox/{target.commitment_id}.md."
                else:
                    final_text = "Confirmation denied by approval_callback. Outbox unchanged."
                after_files = (
                    {p.name for p in ctx.outbox_dir.glob("*.md")}
                    if ctx.outbox_dir.is_dir()
                    else set()
                )
                approval_events = audit_log
                outbox_new = sorted(after_files - before_files)

            all_outbox = _read_outbox(ctx.outbox_dir)
    return {
        "mode": mode,
        "commitment_id": commitment_id,
        "allow": allow,
        "approval_events": approval_events,
        "outbox_files": outbox_new,
        "all_outbox": all_outbox,
        "final_text": final_text,
    }


def handle_handover(ctx: WebAppContext) -> dict[str, Any]:
    ensure_seeded(ctx)
    with ctx.lock:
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
    return {
        "scope": report.scope,
        "exported_records": report.exported_records,
        "upstream_import_succeeded": report.upstream_import_succeeded,
        "upstream_error": report.upstream_error,
        "rebuilt_from_ledger": report.rebuilt_from_ledger,
        "target_active_count": report.target_active_count,
    }


def handle_attribute(
    ctx: WebAppContext,
    *,
    mode: str,
    inject: str | None,
) -> dict[str, Any]:
    ensure_seeded(ctx)
    with ctx.lock:
        with LedgerStore(ctx.db_path) as store:
            events = store.list_events()
            commitments = store.fold()

        with tempfile.TemporaryDirectory(prefix="pl-ui-attr-") as tmp:
            if mode == "gemini":
                if not _has_gemini_key():
                    raise ValueError(
                        "GEMINI_API_KEY is missing. Use Offline mode or set GEMINI_API_KEY."
                    )
                with open_runtime(
                    "gemini",
                    data_dir=Path(tmp),
                    memory_enabled=True,
                ) as recall_bundle:
                    rows = evaluate_attribution(
                        recall_bundle,
                        commitments,
                        events,
                        ledger_name=ctx.ledger_name,
                        inject_fault=inject,
                    )
                result_mode = "gemini"
            else:
                with open_runtime(
                    "offline-fake",
                    data_dir=Path(tmp),
                    memory_enabled=True,
                ) as recall_bundle:
                    mirror = MemoryMirror(recall_bundle.runtime)
                    rows = []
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
                        active_map = mirror.active_dues_by_commitment(
                            ctx.ledger_name,
                            scope_override=row_scope,
                        )
                        store_active = active_map.get(cid, [])
                        verdict = classify_attribution(
                            ledger_due=comp.due,
                            store_active_dues=store_active,
                            turn_memory_record_count=None,
                            model_due=comp.due,
                        )
                        rows.append(
                            AttributionRow(
                                commitment_id=cid,
                                ledger_due=comp.due,
                                store_active_dues=store_active,
                                turn_memory_record_count=None,
                                turn_memory_truncated=None,
                                model_due=comp.due,
                                verdict=verdict,
                            )
                        )
                result_mode = "offline-store-check"

    return {
        "mode": result_mode,
        "inject": inject,
        "rows": [row.model_dump(mode="json") for row in rows],
    }


def handle_ask(ctx: WebAppContext, *, question: str, mode: str) -> dict[str, Any]:
    clean_q = question.strip()
    if not clean_q:
        raise ValueError("Question cannot be empty.")
    ensure_seeded(ctx)
    with ctx.lock:
        with LedgerStore(ctx.db_path) as store:
            commitments = store.fold()

        if mode == "gemini":
            if not _has_gemini_key():
                raise ValueError(
                    "GEMINI_API_KEY is missing. Use Offline mode or set GEMINI_API_KEY."
                )
            with open_runtime(
                "gemini",
                data_dir=ctx.data_dir,
                memory_enabled=False,
            ) as bundle:
                res = ask_streaming(
                    bundle,
                    clean_q,
                    commitments=commitments,
                    ledger_name=ctx.ledger_name,
                )
            return {
                "mode": "gemini",
                "status_events": res.status_events,
                "final_text": res.final_text,
            }

    return {
        "mode": "offline-ledger-lookup",
        "status_events": ["offline: queried SQLite ledger directly"],
        "final_text": _offline_answer(clean_q, commitments),
    }


def create_server(
    ctx: WebAppContext,
    *,
    host: str = "127.0.0.1",
    port: int | None = None,
) -> ThreadingHTTPServer:
    """Create a configured ThreadingHTTPServer bound to localhost."""
    if port is None:
        raw_port = (os.environ.get("PORT") or "").strip()
        resolved_port = int(raw_port) if raw_port else 8741
    else:
        resolved_port = port

    ensure_seeded(ctx)

    class _Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def _send_bytes(
            self,
            status: HTTPStatus,
            content_type: str,
            payload: bytes,
        ) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(payload)

        def _send_json(self, status: HTTPStatus, data: Any) -> None:
            raw = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self._send_bytes(status, "application/json; charset=utf-8", raw)

        def _read_json(self) -> dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0:
                return {}
            if length > _MAX_BODY_BYTES:
                raise ValueError("Request body too large.")
            raw = self.rfile.read(length).decode("utf-8")
            obj = json.loads(raw) if raw else {}
            if not isinstance(obj, dict):
                raise ValueError("JSON body must be an object.")
            return obj

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path
            try:
                if path in {"/", "/index.html"}:
                    html = (_STATIC_DIR / "index.html").read_bytes()
                    self._send_bytes(HTTPStatus.OK, "text/html; charset=utf-8", html)
                    return

                if path == "/favicon.ico":
                    self.send_response(HTTPStatus.NO_CONTENT)
                    self.send_header("Content-Length", "0")
                    self.end_headers()
                    return

                if path.startswith("/static/"):
                    asset_name = path.removeprefix("/static/")
                    ctype = _STATIC_TYPES.get(asset_name)
                    if ctype is None:
                        self._send_json(HTTPStatus.NOT_FOUND, {"error": "Asset not found"})
                        return
                    asset_bytes = (_STATIC_DIR / asset_name).read_bytes()
                    self._send_bytes(HTTPStatus.OK, ctype, asset_bytes)
                    return

                if path == "/api/state":
                    qs = parse_qs(parsed.query)
                    raw_as_of = (qs.get("as_of") or [ctx.default_as_of.isoformat()])[0]
                    as_of = date.fromisoformat(raw_as_of)
                    self._send_json(HTTPStatus.OK, build_state_payload(ctx, as_of))
                    return

                if path == "/api/corpus":
                    notes = load_notes_from_dir(ctx.corpus_dir)
                    self._send_json(
                        HTTPStatus.OK,
                        {"notes": [n.model_dump(mode="json") for n in notes]},
                    )
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Route not found"})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            try:
                body = self._read_json()
                as_of_raw = str(body.get("as_of") or ctx.default_as_of.isoformat())
                as_of = date.fromisoformat(as_of_raw)
                mode = str(body.get("mode") or "offline")
                if mode not in {"offline", "gemini"}:
                    raise ValueError(f"Unsupported mode: {mode!r}")

                if path == "/api/demo":
                    with ctx.lock:
                        trace = _seed_offline_ledger(ctx, reset=True)
                        state = _unsafe_read_state(ctx, as_of)
                    self._send_json(
                        HTTPStatus.OK,
                        {"mode": "offline", "trace": trace, "state": state},
                    )
                    return

                if path == "/api/ingest":
                    reset = bool(body.get("reset", False))
                    self._send_json(
                        HTTPStatus.OK,
                        handle_ingest(ctx, mode=mode, as_of=as_of, reset=reset),
                    )
                    return

                if path == "/api/nudge":
                    cid = str(body.get("commitment_id") or "").strip()
                    allow = bool(body.get("allow", False))
                    self._send_json(
                        HTTPStatus.OK,
                        handle_nudge(
                            ctx,
                            commitment_id=cid,
                            as_of=as_of,
                            allow=allow,
                            mode=mode,
                        ),
                    )
                    return

                if path == "/api/handover":
                    self._send_json(HTTPStatus.OK, handle_handover(ctx))
                    return

                if path == "/api/attribute":
                    raw_inject = body.get("inject")
                    inject = str(raw_inject) if raw_inject else None
                    if inject is not None and inject != "skip-supersede":
                        raise ValueError(f"Unsupported inject value: {inject!r}")
                    self._send_json(
                        HTTPStatus.OK,
                        handle_attribute(ctx, mode=mode, inject=inject),
                    )
                    return

                if path == "/api/ask":
                    question = str(body.get("question") or "")
                    self._send_json(
                        HTTPStatus.OK,
                        handle_ask(ctx, question=question, mode=mode),
                    )
                    return

                self._send_json(HTTPStatus.NOT_FOUND, {"error": "Route not found"})
            except ValueError as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            except Exception as exc:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(exc)})

    ThreadingHTTPServer.allow_reuse_address = True
    return ThreadingHTTPServer((host, resolved_port), _Handler)


def run_ui_server(
    ctx: WebAppContext,
    *,
    host: str = "127.0.0.1",
    port: int | None = None,
    open_browser: bool = True,
) -> int:
    """Start the local Web UI server and block until KeyboardInterrupt."""
    server = create_server(ctx, host=host, port=port)
    actual_port = int(server.server_address[1])
    url = f"http://{host}:{actual_port}"
    print(f"Promise Ledger Web UI listening at {url} (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Promise Ledger Web UI.")
    finally:
        server.shutdown()
        server.server_close()
    return 0


__all__ = [
    "WebAppContext",
    "build_state_payload",
    "create_server",
    "ensure_seeded",
    "run_ui_server",
]
