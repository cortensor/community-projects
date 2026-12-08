"""The OpenMinion part: one extraction turn per document, one filing turn per batch."""

from __future__ import annotations

import re
import shutil
import time
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel, Field

from openminion import Agent, AgentOutputValidationError, ProviderError, TurnTimeoutError, tool

from .ledger import CATEGORIES, Ledger, normalize_category

MAX_CHARS = 3500

EXTRACT_INSTRUCTIONS = """You are a careful paperwork clerk.
Reply with ONLY one JSON object with these keys:
  category: one of bill, notice, appointment, receipt, suspicious, other
  sender: the organisation or address exactly as written in the document
  due_date: the date the owner must pay by, attend or act on (deadline, appointment or event date) as YYYY-MM-DD, or null if no such date is written
  amount: the amount to pay exactly as written (for example "42,300 KRW"), or null
  action: one short imperative sentence telling the owner what to do
  quote: one line copied word for word from the document that states the deadline or amount, or null
Use null instead of guessing. A message that asks for passwords, gift cards or urgent payment
to an unknown link is suspicious."""

FILE_INSTRUCTIONS = """You file paperwork. For every line you are given, call file_document once
with exactly that file_name and category. Do not invent files. When done, reply 'done'."""


class DocCard(BaseModel):
    category: str = Field(description="bill, notice, appointment, receipt, suspicious or other")
    sender: str | None = None
    due_date: str | None = None
    amount: str | None = None
    action: str = ""
    quote: str | None = None


def read_document(path: Path) -> str:
    text = path.read_text(encoding="utf-8", errors="replace")
    return text[:MAX_CHARS]


ZWSP = "​"


def mask_tool_words(text: str) -> tuple[str, list[str]]:
    """Workaround for an OpenMinion 0.1.25 routing bug (WHAT_WE_LEARNED 0).

    Any lowercase word in the user message that is also a runtime tool name
    ("time", "location", "weather") is read as an explicit tool request and
    forces the turn onto the act path, even when the model chose to answer.
    A letter like "To change the time, reply..." then costs minutes and can
    fail. We split only those words with a zero-width space before sending;
    quotecheck removes it again. Disable with --no-mask to reproduce the bug.
    """

    try:
        from openminion.modules.brain.tools.parser.sequence import explicit_tool_name_sequence
    except ImportError:  # internal module moved: nothing to work around
        return text, []
    masked: list[str] = []
    for _ in range(5):
        names = [name for name in explicit_tool_name_sequence(text) if name.isalpha()]
        if not names:
            break
        for name in dict.fromkeys(names):
            text = re.sub(rf"\b{re.escape(name)}\b", name[0] + ZWSP + name[1:], text)
            masked.append(name)
    return text, sorted(set(masked))


def _unmask(value: Any) -> Any:
    return value.replace(ZWSP, "") if isinstance(value, str) else value


def _guess_sender(text: str) -> str:
    """The From: header of a mail, else the first non-empty line."""

    for line in text.splitlines():
        if line.lower().startswith("from:"):
            return line[5:].strip()
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return ""


def make_file_tool(inbox: Path, filed_root: Path, allowed: dict[str, str], moves: list[dict]):
    """A write tool. It has no min_scope, so OpenMinion asks before every call."""

    @tool
    def file_document(file_name: str, category: str) -> str:
        """Move one inbox document into filed/<category>/. Requires operator approval."""

        name = Path(file_name).name
        expected = allowed.get(name)
        if expected is None:
            return f"refused: {name} is not in this batch"
        if normalize_category(category) != expected:
            return f"refused: {name} belongs in {expected}, not {category}"
        source = inbox / name
        if not source.exists():
            return f"refused: {name} is no longer in the inbox"
        target_dir = filed_root / expected
        target_dir.mkdir(parents=True, exist_ok=True)
        target = target_dir / name
        shutil.move(str(source), str(target))
        moves.append({"file": name, "to": f"filed/{expected}/{name}"})
        return f"filed {name} -> filed/{expected}/"

    return file_document


def _metadata(result: Any) -> dict[str, Any]:
    meta = getattr(result, "metadata", None) or {}
    keep = ("respond_kind", "run_id", "request_id", "provider", "llm_calls_count",
            "tool_calls_count", "total_input_tokens_used", "total_output_tokens_used",
            "elapsed_ms", "tool_loop_termination_reason", "llm_call_counts_by_purpose",
            "memory_capture_state", "finish_reason")
    return {key: meta[key] for key in keep if key in meta}


def extract(
    path: Path,
    ledger: Ledger,
    *,
    session_id: str,
    agent_id: str | None,
    timeout: float,
    mask: bool = True,
) -> dict[str, Any]:
    """Run one OpenMinion turn for one document and return a raw outcome."""

    text = read_document(path)
    # Sender history comes from the application ledger (the record of truth),
    # computed here instead of through a forced tool call: on a CPU-only 4B model
    # a forced tool sends the turn down the act + closure-judge path (7 model
    # calls, ~6 minutes) instead of the respond path (2-3 calls).
    history = ledger.sender_history(_guess_sender(text))
    sent_text, masked = mask_tool_words(text) if mask else (text, [])
    prompt = (f"Document file: {path.name}\nSender history from earlier runs: {history}\n"
              f"-----\n{sent_text}\n-----\nReturn only the JSON object.")
    started = time.perf_counter()
    outcome: dict[str, Any] = {"file": path.name, "session_id": session_id, "history": history,
                               "masked_tool_words": masked}
    try:
        with Agent(
            agent_id=agent_id,
            instructions=EXTRACT_INSTRUCTIONS,
            tools=[],
            output_type=DocCard,
            session_id=session_id,
        ) as agent:
            try:
                result = agent.run(prompt, timeout_seconds=timeout)
            except AgentOutputValidationError as first:
                # One retry in the same session with the failure named explicitly.
                outcome["retried_after"] = str(getattr(first, "raw_text", ""))[:200]
                result = agent.run(
                    "Your last reply was not the JSON object. Read the document again and reply "
                    "with only the JSON object (keys: category, sender, due_date, amount, action, "
                    f"quote).\n-----\n{sent_text}\n-----",
                    timeout_seconds=timeout,
                )
        outcome["card"] = {k: _unmask(v) for k, v in result.output.model_dump().items()}
        outcome["agent_metadata"] = _metadata(result)
        outcome["result"] = "ok"
    except AgentOutputValidationError as exc:
        outcome["result"] = "invalid_output"
        outcome["raw_text"] = str(getattr(exc, "raw_text", ""))[:600]
    except TurnTimeoutError as exc:
        outcome["result"] = "timeout"
        outcome["error"] = str(exc)[:300]
    except ProviderError as exc:
        outcome["result"] = "provider_error"
        outcome["error"] = f"{getattr(exc, 'code', '')}: {getattr(exc, 'message', exc)}"[:300]
    outcome["seconds"] = round(time.perf_counter() - started, 1)
    outcome["text"] = text
    return outcome


def file_batch(
    batch: dict[str, str],
    inbox: Path,
    filed_root: Path,
    *,
    session_id: str,
    agent_id: str | None,
    timeout: float,
    decide: Callable[[str, dict, str], bool],
) -> dict[str, Any]:
    """One turn: the model proposes file_document calls, the operator approves each."""

    moves: list[dict] = []
    approvals: list[dict] = []

    def approval(tool_name: str, args: dict, approval_id: str) -> bool:
        allowed = decide(tool_name, args, approval_id)
        approvals.append({"tool": tool_name, "args": args, "approved": allowed})
        return allowed

    lines = "\n".join(f"- file_name: {name} | category: {cat}" for name, cat in batch.items())
    started = time.perf_counter()
    outcome: dict[str, Any] = {"session_id": session_id, "requested": batch}
    try:
        with Agent(
            agent_id=agent_id,
            instructions=FILE_INSTRUCTIONS,
            tools=[make_file_tool(inbox, filed_root, batch, moves)],
            session_id=session_id,
        ) as agent:
            result = agent.run(f"File these documents:\n{lines}", timeout_seconds=timeout,
                               approval_callback=approval)
        outcome["result"] = "ok"
        outcome["final_text"] = (result.text or "")[:300]
        outcome["agent_metadata"] = _metadata(result)
    except TurnTimeoutError as exc:
        outcome["result"] = "timeout"
        outcome["error"] = str(exc)[:300]
    except ProviderError as exc:
        outcome["result"] = "provider_error"
        outcome["error"] = f"{getattr(exc, 'code', '')}: {getattr(exc, 'message', exc)}"[:300]
    outcome["seconds"] = round(time.perf_counter() - started, 1)
    outcome["approvals"] = approvals
    # Success is read back from the filesystem, not from the model's prose.
    outcome["moves"] = moves
    outcome["still_in_inbox"] = sorted(n for n in batch if (inbox / n).exists())
    return outcome


__all__ = ["CATEGORIES", "DocCard", "extract", "file_batch"]
