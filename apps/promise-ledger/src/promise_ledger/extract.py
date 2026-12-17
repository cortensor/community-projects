"""Extraction workflow using OpenMinion Agent(output_type=Changeset)."""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

from openminion import AgentOutputValidationError, ProviderError, TurnTimeoutError

from promise_ledger.models import Changeset, Note
from promise_ledger.runtime import (
    RuntimeBundle,
    guarded_approval_callback,
    is_retryable_provider_error,
    make_session_id,
)
from promise_ledger.tools import ToolContext, build_read_tools

_EXTRACT_INSTRUCTIONS = """You extract structured commitment operations from a single meeting note.
Your FINAL reply MUST be raw JSON matching this exact object shape (no markdown fences,
no extra wrapper keys like `changeset` or `task_update`, no surrounding prose):

{
  "note_id": "<note_id>",
  "ops": [
    {
      "op": "new" | "move" | "done" | "drop" | "restate",
      "commitment_ref": null or existing "c-XX" ID for move/done/drop/restate,
      "subject": "<concise commitment title, <= 120 chars>",
      "owner_role": "<role handle only, e.g. release-lead>",
      "due": "YYYY-MM-DD" or null,
      "source_quote": "<exact verbatim substring from NOTE TEXT>"
    }
  ]
}

Rules:
- Use "move" when an existing commitment's due date is rescheduled; use the new due date.
- Use "restate" when an existing commitment is confirmed or cited with a date
  (even if the cited date contradicts the current due date).
- Use "done" when a commitment is completed (due can be null).
- Extract only concrete commitments with an explicit owner and deliverable
  (skip incidental remarks without a deliverable, such as missing folder links).
- When `due` is non-null, `source_quote` MUST contain the exact date string from NOTE TEXT.
- Never invent dates or text not present verbatim in NOTE TEXT."""

_MAX_PROVIDER_ATTEMPTS = 4


@dataclass
class ExtractionResult:
    """Outcome of extracting a single note through OpenMinion."""

    note_id: str
    changeset: Changeset | None
    status: str
    error: str | None = None
    metadata: dict[str, Any] | None = None


def extract_note(
    bundle: RuntimeBundle,
    note: Note,
    ctx: ToolContext,
    *,
    ledger_name: str = "default",
) -> ExtractionResult:
    """Run one isolated OpenMinion Agent turn to extract a Changeset for a note."""
    read_tools = build_read_tools(ctx)
    open_items = [
        f"- {cid} | {comp.subject} | owner={comp.owner_role} | "
        f"due={comp.due.isoformat() if comp.due else 'none'}"
        for cid, comp in sorted(ctx.store.fold().items())
        if comp.status == "open"
    ]
    existing_block = "\n".join(open_items) if open_items else "None"
    prompt = (
        f"Extract all commitment operations from note {note.note_id} "
        f"(meeting_date={note.meeting_date.isoformat()}).\n\n"
        f"EXISTING OPEN COMMITMENTS:\n{existing_block}\n\n"
        f"NOTE TEXT:\n{note.text}"
    )

    last_err: str | None = None
    validation_failures = 0
    for attempt in range(1, _MAX_PROVIDER_ATTEMPTS + 1):
        session_id = make_session_id(
            ledger_name,
            "extract",
            f"{note.sha256}:a{attempt}",
        )
        agent = bundle.build_agent(
            instructions=_EXTRACT_INSTRUCTIONS,
            session_id=session_id,
            tools=read_tools,
            output_type=Changeset,
        )
        try:
            res = agent.run(
                prompt,
                session_id=session_id,
                timeout_seconds=bundle.timeout_seconds,
                approval_callback=guarded_approval_callback(allow_write_nudge=False),
            )
            output = res.output
            if isinstance(output, Changeset):
                return ExtractionResult(
                    note_id=note.note_id,
                    changeset=output,
                    status="ok",
                    metadata=dict(res.metadata or {}),
                )
            return ExtractionResult(
                note_id=note.note_id,
                changeset=None,
                status="needs_human",
                error=f"Unexpected output type: {type(output).__name__}",
                metadata=dict(res.metadata or {}),
            )
        except AgentOutputValidationError as exc:
            last_err = f"AgentOutputValidationError: {exc}"
            validation_failures += 1
            if validation_failures < 2:
                if bundle.preset != "offline-fake":
                    time.sleep(2.0)
                continue
            return ExtractionResult(
                note_id=note.note_id,
                changeset=None,
                status="needs_human",
                error=last_err,
            )
        except TurnTimeoutError as exc:
            return ExtractionResult(
                note_id=note.note_id,
                changeset=None,
                status="needs_retry",
                error=f"TurnTimeoutError: {exc}",
            )
        except ProviderError as exc:
            last_err = f"ProviderError: {exc}"
            if is_retryable_provider_error(exc) and attempt < _MAX_PROVIDER_ATTEMPTS:
                time.sleep(min(15.0, 3.0 * attempt))
                continue
            return ExtractionResult(
                note_id=note.note_id,
                changeset=None,
                status="needs_retry",
                error=last_err,
            )

    return ExtractionResult(
        note_id=note.note_id,
        changeset=None,
        status="needs_retry",
        error=last_err or "extraction_failed",
    )
