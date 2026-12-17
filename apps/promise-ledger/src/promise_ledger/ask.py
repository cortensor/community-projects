"""Streaming Q&A over the ledger via APIRuntime.submit_turn."""

from __future__ import annotations

import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from promise_ledger.envelope import parse_reply, sanitize_status_event, verify_answer_dates
from promise_ledger.models import Commitment
from promise_ledger.runtime import ALLOWED_APPROVAL_TOOLS, RuntimeBundle, make_session_id


@dataclass
class StreamResult:
    """Collected output of a streaming APIRuntime.submit_turn call."""

    session_id: str
    final_text: str
    status_events: list[str] = field(default_factory=list)
    structured_status: list[dict[str, str]] = field(default_factory=list)
    approvals_seen: int = 0
    envelope_kind: str = "plain"
    unparsed_raw: str | None = None
    unverified_dates: list[dict[str, Any]] = field(default_factory=list)


def _chunk_field(chunk: Any, key: str) -> Any:
    data = getattr(chunk, "data", None)
    if isinstance(data, dict) and key in data:
        return data[key]
    return getattr(chunk, key, None)


def _format_ledger_context(commitments: dict[str, Commitment] | None) -> str:
    if not commitments:
        return ""
    lines = [
        "Answer commitment questions strictly using the authoritative ledger state below."
    ]
    for cid, comp in sorted(commitments.items()):
        due_s = comp.due.isoformat() if comp.due else "none"
        conflict_s = ""
        if comp.restated_dues:
            restated = ", ".join(d.isoformat() for d, _ in comp.restated_dues)
            conflict_s = f" | conflicted_restated_dues=[{restated}]"
        lines.append(
            f"- {cid} | {comp.subject} | owner={comp.owner_role} | "
            f"status={comp.status} | authoritative_due={due_s}{conflict_s}"
        )
    return "\n".join(lines)


def ask_streaming(
    bundle: RuntimeBundle,
    question: str,
    *,
    commitments: dict[str, Commitment] | None = None,
    ledger_name: str = "default",
    on_status: Callable[[str], None] | None = None,
    allow_write_nudge: bool = False,
) -> StreamResult:
    """Submit a ledger-grounded question via APIRuntime.submit_turn and stream TurnChunks."""
    ledger_prompt = _format_ledger_context(commitments)
    call_salt = uuid.uuid4().hex[:8]
    session_id = make_session_id(ledger_name, "ask", f"{question}:{call_salt}")
    status_events: list[str] = []
    structured_status: list[dict[str, str]] = []
    raw_final = ""
    approvals_seen = 0

    for attempt in range(1, 3):
        session_id = make_session_id(
            ledger_name,
            "ask",
            f"{question}:{call_salt}:a{attempt}",
        )
        payload: dict[str, object] = {
            "message": question,
            "agent_id": "ledger",
            "session_id": session_id,
            "allowed_tools": [],
            "timeout_seconds": bundle.timeout_seconds,
        }
        if ledger_prompt:
            payload["override_system_prompt"] = ledger_prompt
        handle = bundle.runtime.submit_turn(payload=payload)

        status_events = []
        structured_status = []
        final_parts: list[str] = []
        approvals_seen = 0

        for chunk in handle.stream(timeout_s=bundle.timeout_seconds):
            kind = str(getattr(chunk, "kind", "") or getattr(chunk, "type", ""))
            if kind == "status":
                key = str(_chunk_field(chunk, "status_key") or "")
                detail = str(
                    _chunk_field(chunk, "detail_text") or _chunk_field(chunk, "text") or ""
                )
                entry = sanitize_status_event(key, detail)
                structured_status.append(entry)
                msg = (
                    f"{entry['key']}: {entry['detail']}".strip(": ")
                    if entry["detail"]
                    else entry["label"]
                )
                if msg:
                    status_events.append(msg)
                    if on_status is not None:
                        on_status(msg)
            elif kind == "approval":
                approvals_seen += 1
                tool_name = str(_chunk_field(chunk, "tool_name") or "")
                approval_id = str(_chunk_field(chunk, "approval_id") or "")
                decision = (
                    "allow_once"
                    if allow_write_nudge and tool_name in ALLOWED_APPROVAL_TOOLS
                    else "deny"
                )
                if approval_id:
                    handle.resolve_approval(approval_id=approval_id, decision=decision)
            elif kind in {"final_text", "text", "delta"}:
                text = str(_chunk_field(chunk, "text") or _chunk_field(chunk, "content") or "")
                if text:
                    final_parts.append(text)

        raw_final = "".join(final_parts).strip()
        reply = parse_reply(raw_final)
        should_retry = (
            "could not safely update" in raw_final.lower()
            or reply.envelope_kind == "unparsed"
            or (bundle.preset != "offline-fake" and not reply.answer)
        )
        if should_retry and attempt < 3:
            if bundle.preset != "offline-fake":
                time.sleep(1.5)
            continue
        break

    unverified = verify_answer_dates(reply.answer, commitments or {})
    return StreamResult(
        session_id=session_id,
        final_text=reply.answer,
        status_events=status_events,
        structured_status=structured_status,
        approvals_seen=approvals_seen,
        envelope_kind=reply.envelope_kind,
        unparsed_raw=reply.unparsed_raw,
        unverified_dates=unverified,
    )
