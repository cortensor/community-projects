"""Three-layer attribution: ledger vs memory store vs turn context vs model."""

from __future__ import annotations

import time
import uuid
from datetime import date
from typing import Any

from openminion import AgentOutputValidationError, ProviderError

from promise_ledger.memory_mirror import MemoryMirror
from promise_ledger.models import (
    AttributionRow,
    AttributionVerdict,
    Commitment,
    LedgerEvent,
    RecallAnswer,
)
from promise_ledger.runtime import (
    RuntimeBundle,
    guarded_approval_callback,
    is_retryable_provider_error,
    make_session_id,
)

_RECALL_INSTRUCTIONS = """Answer the authoritative due date using memory context.
Your FINAL reply MUST be raw JSON matching this exact object shape (no markdown fences,
no extra keys, no surrounding prose):

{"due": "YYYY-MM-DD"}

Use {"due": null} only if no due date is present in memory context."""


def classify_attribution(
    *,
    ledger_due: date | None,
    store_active_dues: list[date | None],
    turn_memory_record_count: int | None,
    model_due: date | None,
) -> AttributionVerdict:
    """Deterministically pinpoint which layer diverged from the authoritative ledger."""
    if set(store_active_dues) != {ledger_due}:
        return "store_divergent"
    if turn_memory_record_count is not None and turn_memory_record_count == 0:
        return "context_missing"
    if model_due != ledger_due:
        return "model_divergent"
    return "consistent"


def _parse_int_meta(meta: dict[str, Any], key: str) -> int | None:
    raw = meta.get(key)
    if raw is None or raw == "":
        return None
    try:
        return int(raw)
    except (TypeError, ValueError):
        return None


def _parse_bool_meta(meta: dict[str, Any], key: str) -> bool | None:
    raw = meta.get(key)
    if raw is None or raw == "":
        return None
    if isinstance(raw, bool):
        return raw
    return str(raw).strip().lower() == "true"


def evaluate_attribution(
    recall_bundle: RuntimeBundle,
    commitments: dict[str, Commitment],
    events: list[LedgerEvent],
    *,
    ledger_name: str = "default",
    agent_id: str = "ledger",
    inject_fault: str | None = None,
) -> list[AttributionRow]:
    """Run isolated layer-1/2/3 attribution across open commitments.

    Each commitment row is projected into its own fresh session scope so turns
    never contaminate each other or collide on task conditions (#870/#895).
    """
    mirror = MemoryMirror(recall_bundle.runtime, agent_id=agent_id)
    run_salt = uuid.uuid4().hex[:8]

    rows: list[AttributionRow] = []
    open_items = [(cid, comp) for cid, comp in sorted(commitments.items()) if comp.status == "open"]
    for idx, (cid, comp) in enumerate(open_items):
        if idx > 0 and recall_bundle.preset != "offline-fake":
            time.sleep(3.0)

        cid_events = [ev for ev in events if ev.commitment_id == cid]
        store_active: list[date | None] = []
        res = None
        validation_failed = False
        for attempt in range(1, 4):
            session_id = make_session_id(
                ledger_name,
                "recall",
                f"{cid}:{run_salt}:a{attempt}",
            )
            row_scope = f"session:{session_id}"
            mirror.sync_from_events(
                ledger_name,
                cid_events,
                scope_override=row_scope,
                skip_supersede=(inject_fault == "skip-supersede"),
            )
            store_dues_map = mirror.active_dues_by_commitment(
                ledger_name,
                scope_override=row_scope,
            )
            store_active = store_dues_map.get(cid, [])

            agent = recall_bundle.build_agent(
                instructions=_RECALL_INSTRUCTIONS,
                session_id=session_id,
                tools=[],
                output_type=RecallAnswer,
                agent_id=agent_id,
            )
            try:
                res = agent.run(
                    (
                        f"From saved session memory, what is the recorded due date for "
                        f"commitment {cid} ({comp.subject})?"
                    ),
                    session_id=session_id,
                    timeout_seconds=recall_bundle.timeout_seconds,
                    approval_callback=guarded_approval_callback(allow_write_nudge=False),
                )
                validation_failed = False
                break
            except AgentOutputValidationError:
                validation_failed = True
                if attempt < 2:
                    if recall_bundle.preset != "offline-fake":
                        time.sleep(2.0)
                    continue
                res = None
                break
            except ProviderError as exc:
                if is_retryable_provider_error(exc) and attempt < 3:
                    time.sleep(3.0 * attempt)
                    continue
                raise

        meta = dict(res.metadata or {}) if res is not None else {}
        rec_count = _parse_int_meta(meta, "memory_context_record_count")
        truncated = _parse_bool_meta(meta, "memory_envelope_truncated")
        out = res.output if res is not None else None
        model_due = (
            None
            if validation_failed
            else (out.due if isinstance(out, RecallAnswer) else None)
        )

        verdict = classify_attribution(
            ledger_due=comp.due,
            store_active_dues=store_active,
            turn_memory_record_count=rec_count,
            model_due=model_due,
        )
        rows.append(
            AttributionRow(
                commitment_id=cid,
                ledger_due=comp.due,
                store_active_dues=store_active,
                turn_memory_record_count=rec_count,
                turn_memory_truncated=truncated,
                model_due=model_due,
                verdict=verdict,
            )
        )
    return rows
