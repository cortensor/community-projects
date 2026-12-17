"""Receipts: one JSON line per agent turn, built from what OpenMinion reports.

A receipt answers the questions a Cortensor builder asks after a run: which route
and model answered, how many model calls one turn really made and for what, how many
tokens went out, how long it took, and what failed. They are appended to
`.starter/receipts.jsonl` and shown with `starter receipts`.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from . import OPENMINION_PIN


@dataclass
class Receipt:
    command: str
    profile: str
    model: str
    outcome: str  # ok, turn_failed, provider_error, timeout, error
    step: str = ""  # explain: "check" (read and judge) or "draft" (write a report)
    attempt: int = 1
    ts: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat(timespec="seconds"))
    provider: str = ""
    run_id: str = ""
    request_id: str = ""
    provider_request_id: str = ""  # Portal's gateway id (gw-...), the one Cortensor can trace
    session_id: str = ""
    llm_calls: int = 0
    calls_by_purpose: dict[str, int] = field(default_factory=dict)
    tool_calls: int = 0  # calls the starter's tools saw (see runtime_tool_calls)
    runtime_tool_calls: int = 0  # what OpenMinion's run stats reported
    tool_errors: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    max_call_input_tokens: int = 0
    duration_ms: int = 0
    wall_seconds: float = 0.0
    structured_output: str = "n/a"  # valid, recovered (free text confirmed by evidence), invalid, n/a
    grounded: bool = False  # the answer only names issues the tools returned
    match: str = ""  # check turns: strong, possible or none (see workflows.match_strength)
    approvals: list[dict[str, Any]] = field(default_factory=list)
    tools_used: list[dict[str, Any]] = field(default_factory=list)
    error: str = ""
    cause: str = ""  # turn_failed: the closure judge's own error, from OpenMinion's session store
    openminion: str = OPENMINION_PIN

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False, sort_keys=True)


def _as_int(value: Any) -> int:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return 0


def from_result(receipt: Receipt, result: Any) -> Receipt:
    """Fill a receipt from an `AgentRunResult`'s stats and metadata."""
    stats = dict(getattr(result, "stats", {}) or {})
    meta = dict(getattr(result, "metadata", {}) or {})
    receipt.provider = str(meta.get("provider", ""))
    receipt.run_id = str(getattr(result, "run_id", "") or meta.get("run_id", ""))
    receipt.request_id = str(meta.get("request_id", ""))
    receipt.session_id = str(getattr(result, "session_id", "") or "")
    receipt.llm_calls = _as_int(stats.get("llm_calls", meta.get("llm_calls_count")))
    receipt.tool_calls = _as_int(stats.get("tool_calls", meta.get("tool_calls_count")))
    receipt.tool_errors = _as_int(stats.get("tool_errors"))
    receipt.input_tokens = _as_int(stats.get("input_tokens", meta.get("total_input_tokens_used")))
    receipt.output_tokens = _as_int(stats.get("output_tokens", meta.get("total_output_tokens_used")))
    receipt.max_call_input_tokens = _as_int(meta.get("max_single_call_input_tokens"))
    receipt.duration_ms = _as_int(stats.get("duration_ms", meta.get("turn_duration_ms")))
    raw_purposes = meta.get("llm_call_counts_by_purpose")
    if isinstance(raw_purposes, str):
        try:
            raw_purposes = json.loads(raw_purposes)
        except json.JSONDecodeError:
            raw_purposes = {}
    if isinstance(raw_purposes, dict):
        receipt.calls_by_purpose = {str(k): _as_int(v) for k, v in raw_purposes.items() if _as_int(v) > 0}
    return receipt


_GATEWAY_ID = re.compile(r"\bgw-[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}\b")


def from_exception(receipt: Receipt, exc: BaseException, turn_ids: tuple[str, str] | None = None) -> Receipt:
    """Keep the ids a failed run still has.

    OpenMinion's error puts the provider's request id in `details["request_id"]` (on Portal,
    the gw-... gateway id); its own run and request ids come from its log line, passed in as
    `turn_ids` (see diagnose.failed_turn_ids).
    """
    details = getattr(exc, "details", None)
    provider_id = str(details.get("request_id", "") or "") if isinstance(details, dict) else ""
    if not provider_id and (match := _GATEWAY_ID.search(f"{exc} {receipt.error}")):
        provider_id = match.group(0)
    receipt.provider_request_id = receipt.provider_request_id or provider_id
    if turn_ids:
        receipt.run_id = receipt.run_id or turn_ids[0]
        receipt.request_id = receipt.request_id or turn_ids[1]
    return receipt


def append(path: Path, receipt: Receipt) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(receipt.to_json() + "\n")


def load(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    records = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            records.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return records


def purposes_text(calls_by_purpose: dict[str, int]) -> str:
    if not calls_by_purpose:
        return ""
    ordered = sorted(calls_by_purpose.items(), key=lambda item: (-item[1], item[0]))
    return ", ".join(f"{name} {count}" for name, count in ordered)


def render(record: dict[str, Any]) -> str:
    """Two or three readable lines for one receipt."""
    seconds = record.get("wall_seconds") or (record.get("duration_ms", 0) / 1000)
    step = f"/{record['step']}" if record.get("step") else ""
    attempt = f" (attempt {record['attempt']})" if int(record.get("attempt", 1) or 1) > 1 else ""
    head = (
        f"{record.get('ts', '')}  {record.get('command', '')}{step}{attempt}  "
        f"{record.get('profile', '')}/{record.get('model', '')}  {record.get('outcome', '')}  {seconds:.1f} s"
    )
    calls = record.get("llm_calls", 0)
    body = (
        f"  {calls} model call(s)"
        + (f" ({purposes_text(record.get('calls_by_purpose', {}))})" if record.get("calls_by_purpose") else "")
        + f", {record.get('tool_calls', 0)} tool call(s), "
        f"{record.get('input_tokens', 0):,} tokens in, {record.get('output_tokens', 0):,} out"
    )
    ids = f"  run {record.get('run_id', '') or '-'}  request {record.get('request_id', '') or '-'}"
    if record.get("provider_request_id"):
        ids += f"  provider {record['provider_request_id']}"
    lines = [head, body, ids]
    if record.get("approvals"):
        decisions = ", ".join(
            f"{item.get('tool')}: {'approved' if item.get('approved') else 'declined'}" for item in record["approvals"]
        )
        lines.append(f"  approvals: {decisions}")
    if record.get("error"):
        lines.append(f"  error: {record['error']}")
    if record.get("cause"):
        lines.append(f"  cause: {record['cause']}")
    return "\n".join(lines)
