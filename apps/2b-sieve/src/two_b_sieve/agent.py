"""OpenMinion agent boundary: proposal turn + approval-gated commit turn."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from openminion import Agent, ProviderError, tool
from openminion import TurnTimeoutError
from openminion.api import AgentOutputValidationError

from .models import (
    AliasRule,
    ClaimSummary,
    Proposal,
    ProposalBatch,
    Reconciliation,
    ReviewResult,
    ValidatedProposal,
)


class AgentRunError(RuntimeError):
    """A model run failed in a way the CLI can report honestly."""


def build_decision_prompt(
    reconciliation: Reconciliation,
    aliases: list[AliasRule],
    *,
    include_aliases: bool = True,
    row_ids: list[int] | None = None,
) -> str:
    """Build a bounded, evidence-only prompt for the local model."""
    schema = json.dumps(ProposalBatch.model_json_schema(), separators=(",", ":"))
    selected = (
        reconciliation.exceptions
        if row_ids is None
        else [
            row
            for row in reconciliation.exceptions
            if row.row_id in set(row_ids)
        ]
    )
    exception_rows = [row.model_dump(mode="json") for row in selected]
    alias_rows = (
        [alias.model_dump(mode="json") for alias in aliases]
        if include_aliases
        else []
    )
    alias_note = (
        "Prior-month approved aliases are supplied. Use one only when its GSTIN, "
        "book invoice and portal invoice all match the row and candidate."
        if include_aliases
        else "Alias memory is disabled for this run. Escalate every invoice-number difference."
    )
    return f"""You are the exception clerk for a local GSTR-2B reconciliation.
Only the Python engine can lock an exact match. You may propose a reviewed match for a human.

HARD RULES
1. Return exactly one proposal for every exception row_id in this batch. Do not
   invent row ids and do not repeat a row.
2. Trust the candidate's evidence booleans. They already encode the checks:
   MATCH when same_date=true, itc_eligible=true, |delta_tax| and
   |delta_taxable| are within tolerance, and (same_number=true OR
   alias_used=true).
   alias_used=true is explicit proof that an approved alias links the two
   invoice numbers. Do not require same_number=true when alias_used=true.
   same_number=true with the other fields true is also enough when alias_used=false.
3. Same amount and same date alone is not enough. If same_number=false and
   alias_used=false, return ESCALATE even when the amounts match. This is the
   wrong-invoice trap.
4. If no candidate satisfies every rule, return ESCALATE with an empty portal_invoice.
5. Use the candidate's exact portal_invoice string in a MATCH.
6. Worked cases:
   - same_number=true, same_date=true, alias_used=false, delta_tax=2.50, tolerance=3.00: MATCH.
   - alias_used=true, same_date=true, itc_eligible=true, delta=0: MATCH, even though same_number=false.
   - same_date=true, amounts equal, same_number=false, alias_used=false: ESCALATE.
   - itc_eligible=false: ESCALATE.
{alias_note}

Currency: INR. Tolerance: {reconciliation.tolerance_paise / 100:.2f}.
Exception rows: {json.dumps(exception_rows, separators=(",", ":"))}
Approved aliases: {json.dumps(alias_rows, separators=(",", ":"))}

Return only one JSON object. It must validate against this exact schema:
{schema}

A valid shape is:
{{"proposals":[{{"row_id":1,"decision":"ESCALATE","portal_invoice":"","reason":"why"}}]}}
"""


def _extract_result_details(result: Any) -> dict[str, Any]:
    metadata = result.metadata if isinstance(result.metadata, dict) else {}
    stats = result.stats if isinstance(result.stats, dict) else {}
    raw = result.raw if isinstance(result.raw, dict) else {}
    return {
        "run_id": result.run_id,
        "session_id": result.session_id,
        "thread_id": result.thread_id,
        "run_state": result.run_state,
        "stats": stats,
        "provider_measured": metadata.get("provider", ""),
        "model_role_measured": metadata.get("model", ""),
        "provider_model": raw.get("model")
        or metadata.get("model")
        or metadata.get("provider_model")
        or "",
    }


def ask_for_proposals(
    reconciliation: Reconciliation,
    aliases: list[AliasRule],
    *,
    include_aliases: bool = True,
    config_path: str | None = None,
    model: str | None = None,
    agent_id: str | None = None,
    session_id: str = "2bsieve-demo",
    timeout_seconds: float = 300.0,
) -> tuple[ProposalBatch, dict[str, Any]]:
    """Review bounded batches until every exception has a proposal.

    qwen2.5:3b reliably returns two rows but sometimes copies only the first
    row when handed all eight. The application therefore keeps the model on a
    small batch and retries only the rows it omitted. The model never receives
    more than four rows in one call.
    """
    # Rows with no same-GSTIN candidate cannot be helped by the model. They are
    # escalated by the caller and never spend a model call.
    row_ids = [
        row.row_id for row in reconciliation.exceptions if row.candidates
    ]
    seen: set[int] = set()
    proposals = []
    calls: list[dict[str, Any]] = []
    blockers: list[str] = []
    aggregate_stats: dict[str, int] = {}
    attempts = 0
    kwargs: dict[str, Any] = {
        "instructions": (
            "You are a cautious GST reconciliation clerk. "
            "Return only the requested JSON. Never invent a match without evidence."
        ),
        "output_type": ProposalBatch,
        "tools": [],
        "session_id": session_id,
        "config_path": config_path,
    }
    if model:
        kwargs["model"] = model
    if agent_id:
        kwargs["agent_id"] = agent_id

    def run_batch(batch: list[int]) -> tuple[ProposalBatch, dict[str, Any]]:
        nonlocal attempts
        base_prompt = build_decision_prompt(
            reconciliation,
            aliases,
            include_aliases=include_aliases,
            row_ids=batch,
        )
        last_error: Exception | None = None
        for attempt in range(2):
            attempts += 1
            try:
                with Agent(**kwargs) as agent:
                    message = base_prompt
                    if attempt:
                        message += (
                            "\nYour previous reply did not validate. Return only one JSON "
                            "object with the exact top-level field proposals."
                        )
                    result = agent.run(message, timeout_seconds=timeout_seconds)
                details = _extract_result_details(result)
                details["batch_rows"] = list(batch)
                details["attempts"] = attempt + 1
                details["prompt"] = message
                return result.output, details
            except AgentOutputValidationError as exc:
                last_error = exc
                continue
            except (ProviderError, TurnTimeoutError) as exc:
                raise AgentRunError(f"{type(exc).__name__}: {exc}") from exc
        raise AgentRunError(
            f"model output for rows {batch} did not validate after 2 attempts: {last_error}"
        )

    def collect(batch: list[int], batch_proposals: ProposalBatch) -> None:
        for proposal in batch_proposals.proposals:
            if proposal.row_id in batch and proposal.row_id not in seen:
                proposals.append(proposal)
                seen.add(proposal.row_id)

    # Two rows per call is the reliable shape for a 3B model. There are at most
    # five candidate rows in the fixture, so the bounded cost is predictable.
    for start in range(0, len(row_ids), 2):
        batch = row_ids[start : start + 2]
        if len(calls) >= 8:
            break
        try:
            batch_proposals, details = run_batch(batch)
        except AgentRunError as exc:
            blockers.append(str(exc))
        else:
            calls.append(details)
            collect(batch, batch_proposals)
        missing = [row_id for row_id in batch if row_id not in seen]
        if missing and len(calls) < 8:
            try:
                batch_proposals, details = run_batch(missing)
            except AgentRunError as exc:
                blockers.append(str(exc))
            else:
                calls.append(details)
                collect(batch, batch_proposals)

    for row_id in row_ids:
        if row_id in seen or len(calls) >= 10:
            continue
        try:
            batch_proposals, details = run_batch([row_id])
        except AgentRunError as exc:
            blockers.append(str(exc))
        else:
            calls.append(details)
            collect([row_id], batch_proposals)

    for call in calls:
        for key in ("input_tokens", "output_tokens", "cache_read_tokens", "llm_calls", "tool_calls", "tool_errors", "duration_ms"):
            value = (call.get("stats") or {}).get(key)
            if isinstance(value, int):
                aggregate_stats[key] = aggregate_stats.get(key, 0) + value
    details = {
        "run_id": calls[0].get("run_id") if calls else None,
        "session_id": session_id,
        "thread_id": calls[0].get("thread_id") if calls else None,
        "run_state": "completed" if calls else "not_run",
        "stats": aggregate_stats,
        "provider_measured": calls[0].get("provider_measured") if calls else "",
        "model_role_measured": calls[0].get("model_role_measured") if calls else "",
        "provider_model": calls[0].get("provider_model") if calls else "",
        "attempts": attempts,
        "calls": calls,
        "completed_rows": len(seen),
        "missing_row_ids": [row_id for row_id in row_ids if row_id not in seen],
        "blockers": blockers,
    }
    return ProposalBatch(proposals=proposals), details


def apply_reviewed_matches(
    pending: dict[str, Any],
    *,
    batch_id: str,
) -> dict[str, Any]:
    """Pure helper behind the approval-gated tool (also unit-testable)."""
    if not isinstance(pending, dict) or pending.get("batch_id") != batch_id:
        raise ValueError("batch id does not match the pending reviewed set")
    accepted = list(pending.get("accepted") or [])
    if not accepted:
        raise ValueError("no validated reviewed matches to commit")
    exact_itc = pending.get("exact_itc")
    reviewed_itc = pending.get("reviewed_itc")
    eligible_itc = pending.get("eligible_itc")
    if not all(value is not None for value in (exact_itc, reviewed_itc, eligible_itc)):
        raise ValueError("pending set is missing its ITC recheck")
    from decimal import Decimal

    claimed = Decimal(str(exact_itc)) + Decimal(str(reviewed_itc))
    eligible = Decimal(str(eligible_itc))
    if claimed > eligible:
        raise ValueError("claimed ITC would exceed GSTR-2B eligible ITC")
    return {
        "batch_id": batch_id,
        "approved_at": datetime.now(timezone.utc).isoformat(),
        "exact_itc": str(exact_itc),
        "reviewed_itc": str(reviewed_itc),
        "claimed_itc": str(claimed),
        "eligible_itc": str(eligible),
        "accepted": accepted,
    }


def make_commit_tool(
    pending_path: Path,
    output_path: Path,
    *,
    batch_id: str,
) -> Callable[..., str]:
    """Create the only write tool; it accepts a batch id, not invoice values."""

    @tool(min_scope="WRITE_SAFE", idempotent=False)
    def commit_reviewed_matches(batch_id: str) -> str:
        """Write the validated, human-approved reviewed matches to the ledger."""
        try:
            pending = json.loads(pending_path.read_text(encoding="utf-8"))
            payload = commit_reviewed_matches_impl(pending, batch_id=batch_id)
        except (OSError, json.JSONDecodeError, ValueError) as exc:
            return f"NOT COMMITTED: {exc}"
        output_path.write_text(
            json.dumps(payload, indent=2, ensure_ascii=True) + "\n",
            encoding="utf-8",
        )
        return (
            f"COMMITTED: {len(payload['accepted'])} reviewed match(es); "
            f"claimed ITC INR {payload['claimed_itc']} <= eligible {payload['eligible_itc']}"
        )

    return commit_reviewed_matches


# A module-level alias used by tests and by the decorated function.
commit_reviewed_matches_impl = apply_reviewed_matches


def approval_callback(
    mode: str,
    *,
    expected_batch_id: str,
    expected_tool: str = "commit_reviewed_matches",
    log: list[dict[str, Any]] | None = None,
) -> Callable[[str, dict[str, Any], str], bool]:
    """Return a callback that can only allow the one expected write."""
    already_allowed = False
    log = log if log is not None else []

    def decide(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        nonlocal already_allowed
        allowed = (
            tool_name == expected_tool
            and str(args.get("batch_id", "")) == expected_batch_id
            and not already_allowed
            and mode in {"allow", "prompt"}
        )
        if mode == "prompt":
            print(
                f"[approval] {tool_name} batch={args.get('batch_id')} "
                f"id={approval_id}; type yes to allow once"
            )
            answer = input("approve? [yes/no] ").strip().lower()
            allowed = allowed and answer in {"yes", "y"}
        if not allowed:
            log.append(
                {
                    "tool_name": tool_name,
                    "args": dict(args),
                    "approval_id": approval_id,
                    "decision": "deny",
                    "mode": mode,
                }
            )
            print(
                f"[approval] {tool_name} batch={args.get('batch_id')} -> DENY"
            )
            return False
        already_allowed = True
        log.append(
            {
                "tool_name": tool_name,
                "args": dict(args),
                "approval_id": approval_id,
                "decision": "allow_once",
                "mode": mode,
            }
        )
        if mode == "allow":
            print(
                f"[approval] {tool_name} batch={args.get('batch_id')} -> "
                "AUTO-ALLOW (unattended --approval allow)"
            )
        else:
            print(
                f"[approval] {tool_name} batch={args.get('batch_id')} -> ALLOW ONCE"
            )
        return True

    return decide


def run_commit_turn(
    *,
    pending_path: Path,
    output_path: Path,
    batch_id: str,
    mode: str,
    config_path: str | None = None,
    model: str | None = None,
    agent_id: str | None = None,
    session_id: str = "2bsieve-demo",
    timeout_seconds: float = 300.0,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Ask the Agent to call the approval-gated commit tool."""
    if output_path.exists():
        # Never let a previous run's ledger make a denied or failed turn look
        # committed.
        output_path.unlink()
    commit_tool = make_commit_tool(pending_path, output_path, batch_id=batch_id)
    log: list[dict[str, Any]] = []
    callback = approval_callback(
        mode,
        expected_batch_id=batch_id,
        expected_tool="commit_reviewed_matches",
        log=log,
    )
    kwargs: dict[str, Any] = {
        "instructions": (
            "You are finishing a completed reconciliation. Call "
            "commit_reviewed_matches exactly once with the supplied batch id. "
            "Do not invent invoice values or row ids. Then reply COMMITTED."
        ),
        "tools": [commit_tool],
        "forced_tools": ["commit_reviewed_matches"],
        "session_id": session_id,
        "config_path": config_path,
    }
    if model:
        kwargs["model"] = model
    if agent_id:
        kwargs["agent_id"] = agent_id
    try:
        with Agent(**kwargs) as agent:
            result = agent.run(
                f"Commit the reviewed matches for batch {batch_id}.",
                approval_callback=callback,
                timeout_seconds=timeout_seconds,
            )
    except (ProviderError, TurnTimeoutError) as exc:
        raise AgentRunError(f"{type(exc).__name__}: {exc}") from exc
    details = _extract_result_details(result)
    committed = False
    if output_path.exists():
        try:
            payload = json.loads(output_path.read_text(encoding="utf-8"))
            committed = payload.get("batch_id") == batch_id
        except (OSError, json.JSONDecodeError):
            committed = False
    details["committed"] = committed
    return details, log
