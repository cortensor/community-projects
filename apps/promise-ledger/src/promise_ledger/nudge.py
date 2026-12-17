"""Approval-gated nudge drafting using @tool(dangerous=True) write_nudge."""

from __future__ import annotations

import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from openminion import ProviderError

from promise_ledger.envelope import parse_reply
from promise_ledger.models import BoardItem
from promise_ledger.runtime import (
    RuntimeBundle,
    guarded_approval_callback,
    is_retryable_provider_error,
    make_session_id,
)
from promise_ledger.tools import ToolContext, build_nudge_tool, build_read_tools

_NUDGE_INSTRUCTIONS = """You draft a concise, neutral follow-up nudge for a flagged commitment.
Call write_nudge(commitment_id, text) using the commitment_id and a 2-4 line message
citing the exact evidence. Do not invent facts or call any other mutating tool."""


@dataclass
class NudgeResult:
    """Outcome of an approval-gated nudge run."""

    commitment_id: str
    final_text: str
    approval_events: list[dict[str, Any]]
    outbox_files: list[str]
    write_receipts: list[dict[str, Any]] = field(default_factory=list)


def draft_nudge(
    bundle: RuntimeBundle,
    item: BoardItem,
    ctx: ToolContext,
    *,
    allow: bool = False,
    prompt_fn: Callable[[str, dict[str, Any], str], bool] | None = None,
    human_gate: bool = False,
    ledger_name: str = "default",
) -> NudgeResult:
    """Run an OpenMinion Agent turn that proposes a dangerous write_nudge call."""
    tools = [*build_read_tools(ctx), build_nudge_tool(ctx)]
    quotes = "\n".join(
        f"- [{ev.note_id}] {ev.quote.replace(chr(34), chr(39))}"
        for ev in item.evidence
    )
    prompt = (
        f"Draft and save a nudge for {item.commitment_id} ({item.flag}) "
        f"owned by {item.owner_role}.\n"
        f"Headline: {item.headline}\n"
        f"Evidence:\n{quotes}"
    )
    before_files = (
        {p.name for p in ctx.outbox_dir.glob("*.md")}
        if ctx.outbox_dir.is_dir()
        else set()
    )

    before_receipt_count = len(ctx.write_receipts)
    audit_log: list[dict[str, Any]] = []
    final_text = ""
    outbox_files: list[str] = []
    run_receipts: list[dict[str, Any]] = []

    for attempt in range(1, 5):
        audit_log = []
        attempt_receipt_start = len(ctx.write_receipts)
        session_id = make_session_id(
            ledger_name,
            "nudge",
            f"{item.commitment_id}:{item.flag}:{allow}:{human_gate}:a{attempt}",
        )
        agent = bundle.build_agent(
            instructions=_NUDGE_INSTRUCTIONS,
            session_id=session_id,
            tools=tools,
            forced_tools=["write_nudge"],
        )
        try:
            res = agent.run(
                prompt,
                session_id=session_id,
                timeout_seconds=bundle.timeout_seconds,
                approval_callback=guarded_approval_callback(
                    allow_write_nudge=allow,
                    audit_log=audit_log,
                    prompt_fn=prompt_fn,
                ),
            )
            raw_text = str(getattr(res, "text", "") or getattr(res, "output", "") or "")
            parsed = parse_reply(raw_text)
            final_text = parsed.answer or parsed.unparsed_raw or raw_text

            run_receipts = list(ctx.write_receipts[attempt_receipt_start:])
            receipt_names = [f"{r['commitment_id']}.md" for r in run_receipts]
            after_files = (
                {p.name for p in ctx.outbox_dir.glob("*.md")}
                if ctx.outbox_dir.is_dir()
                else set()
            )
            outbox_files = sorted((after_files - before_files) | set(receipt_names))

            # A human denial decision is final: never re-prompt or retry.
            denied_by_gate = any(
                ev.get("tool_name") == "write_nudge" and ev.get("allowed") is False
                for ev in audit_log
            )
            approved_by_gate = any(
                ev.get("tool_name") == "write_nudge" and ev.get("allowed") is True
                for ev in audit_log
            )
            if human_gate and denied_by_gate:
                break
            if human_gate and approved_by_gate and not run_receipts and not outbox_files:
                raise RuntimeError("model did not request the write")

            if allow and not run_receipts and not outbox_files:
                if not human_gate and attempt < 4:
                    if bundle.preset != "offline-fake":
                        time.sleep(3.0 * attempt)
                    continue
                raise RuntimeError(
                    f"write_nudge did not write an outbox file for {item.commitment_id}"
                )
            if (
                not allow
                and not human_gate
                and not audit_log
                and "could not safely update" in final_text.lower()
                and attempt < 4
            ):
                if bundle.preset != "offline-fake":
                    time.sleep(2.0)
                continue
            break
        except ProviderError as exc:
            run_receipts = list(ctx.write_receipts[attempt_receipt_start:])
            receipt_names = [f"{r['commitment_id']}.md" for r in run_receipts]
            after_files = (
                {p.name for p in ctx.outbox_dir.glob("*.md")}
                if ctx.outbox_dir.is_dir()
                else set()
            )
            outbox_files = sorted((after_files - before_files) | set(receipt_names))
            if (allow or human_gate) and (run_receipts or outbox_files):
                final_text = (
                    "write_nudge saved to outbox "
                    "(post-tool summary interrupted by provider rate limit)"
                )
                break
            if human_gate and any(ev.get("tool_name") == "write_nudge" for ev in audit_log):
                raise
            if is_retryable_provider_error(exc) and attempt < 4:
                if bundle.preset != "offline-fake":
                    time.sleep(3.0 * attempt)
                continue
            raise

    _ = before_receipt_count
    return NudgeResult(
        commitment_id=item.commitment_id,
        final_text=final_text,
        approval_events=audit_log,
        outbox_files=outbox_files,
        write_receipts=run_receipts,
    )
