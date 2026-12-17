"""Safe parser for OpenMinion internal reply/status envelopes and answer-date verification."""

from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass
from typing import Any

from promise_ledger.models import Commitment

_INTERNAL_MARKER = "[//]: # (Capped instruction execution)"
_TASK_FENCE_RE = re.compile(
    r"^(?:[\w.-]{1,40}:\s*)?```json\s*\{[\s\S]*?\"task_update\"[\s\S]*?\}\s*```"
    r"(?:\s*\[//\]:\s*#\s*\([^\n]*\))?\s*",
    re.MULTILINE,
)
_SPEAKER_PREFIX_RE = re.compile(r"^\s*[\w.-]{1,40}:\s*(?=respond\()", re.IGNORECASE)
_ANSWER_KW_RE = re.compile(r'answer\s*=\s*"((?:[^"\\]|\\.)*)"', re.DOTALL)
_ISO_DATE_RE = re.compile(r"(?<![\d-])(\d{4}-\d{2}-\d{2})(?![\d-])")
_CID_RE = re.compile(r"\b(c-\d{2,4})\b")
_MAX_AST_CHARS = 65536


@dataclass(frozen=True)
class Reply:
    """Normalized answer extracted from an OpenMinion turn result."""

    answer: str
    envelope_kind: str
    unparsed_raw: str | None = None


def _strip_task_prelude(text: str) -> str:
    cleaned = text.strip()
    if _INTERNAL_MARKER in cleaned:
        cleaned = cleaned.split(_INTERNAL_MARKER, 1)[1].strip()
    cleaned = _TASK_FENCE_RE.sub("", cleaned, count=1).strip()
    return cleaned


def _extract_respond_ast(candidate: str) -> str | None:
    if len(candidate) > _MAX_AST_CHARS:
        return None
    try:
        tree = ast.parse(candidate, mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None
    body = tree.body
    if not isinstance(body, ast.Call):
        return None
    func = body.func
    if not isinstance(func, ast.Name) or func.id != "respond":
        return None
    for kw in body.keywords:
        if kw.arg == "answer" and isinstance(kw.value, ast.Constant):
            if isinstance(kw.value.value, str):
                return kw.value.value.strip()
    if body.args and isinstance(body.args[0], ast.Constant):
        if isinstance(body.args[0].value, str):
            return body.args[0].value.strip()
    return None


def _is_raw_task_json(text: str) -> bool:
    """Return True if text is solely an internal OpenMinion task_update JSON blob."""
    if not text or text[0] not in "[{":
        return False
    try:
        parsed = json.loads(text)
    except (json.JSONDecodeError, ValueError):
        return False
    items = parsed if isinstance(parsed, list) else [parsed]
    if not items or not all(isinstance(it, dict) for it in items):
        return False
    return all(
        "task_update" in it or it.get("id") == "task_update" or it.get("name") == "task_update"
        for it in items
    )


def _extract_answer_from_obj(obj: Any, *, depth: int = 0) -> str | None:
    """Recursively unwrap answer strings from OpenMinion JSON command/list envelopes."""
    if depth > 6:
        return None
    if isinstance(obj, list):
        for item in obj:
            found = _extract_answer_from_obj(item, depth=depth + 1)
            if found is not None:
                return found
        return None
    if not isinstance(obj, dict):
        return None

    raw_ans = obj.get("answer")
    if isinstance(raw_ans, str) and raw_ans.strip():
        return raw_ans.strip()

    if obj.get("name") == "respond" or obj.get("id") == "respond":
        args = obj.get("arguments")
        if isinstance(args, str):
            try:
                args = json.loads(args)
            except (json.JSONDecodeError, ValueError):
                args = None
        if args is not None:
            found = _extract_answer_from_obj(args, depth=depth + 1)
            if found is not None:
                return found

    cmd = obj.get("command")
    if isinstance(cmd, dict):
        return _extract_answer_from_obj(cmd, depth=depth + 1)
    return None


def _extract_json_answer(text: str) -> str | None:
    """Extract 'answer' when OpenMinion emits a raw JSON respond payload or list."""
    candidate = text.strip()
    if candidate.startswith("```"):
        candidate = re.sub(r"^```(?:json)?\s*|\s*```$", "", candidate, flags=re.IGNORECASE).strip()
    if not candidate or candidate[0] not in "{[":
        return None
    try:
        parsed = json.loads(candidate)
    except (json.JSONDecodeError, ValueError):
        return None
    return _extract_answer_from_obj(parsed)


def parse_reply(raw: str) -> Reply:
    """Extract clean human text from raw OpenMinion output without mutating normal prose."""
    stripped = _strip_task_prelude(raw)
    if not stripped:
        return Reply(answer="", envelope_kind="plain")

    json_ans = _extract_json_answer(stripped)
    if json_ans is not None:
        return Reply(answer=json_ans, envelope_kind="respond_json")

    if _is_raw_task_json(stripped):
        return Reply(answer="", envelope_kind="unparsed", unparsed_raw=stripped)

    no_speaker = _SPEAKER_PREFIX_RE.sub("", stripped, count=1).strip()
    if no_speaker.startswith("[") and no_speaker.endswith("]"):
        inner = no_speaker[1:-1].strip()
        if inner.startswith("respond("):
            no_speaker = inner
    if no_speaker.startswith("respond("):
        ast_ans = _extract_respond_ast(no_speaker)
        if ast_ans is not None:
            return Reply(answer=ast_ans, envelope_kind="respond_ast")

        m = _ANSWER_KW_RE.search(no_speaker)
        if m:
            try:
                decoded = json.loads('"' + m.group(1) + '"')
                if isinstance(decoded, str):
                    return Reply(answer=decoded.strip(), envelope_kind="respond_regex")
            except (json.JSONDecodeError, ValueError):
                pass

        return Reply(answer="", envelope_kind="unparsed", unparsed_raw=stripped)

    return Reply(answer=stripped, envelope_kind="plain")


def sanitize_status_event(key: str, detail: str) -> dict[str, str]:
    """Normalize a TurnChunk status event so internal tool payloads never leak to the UI."""
    k = key.strip() or "status"
    d = detail.strip()
    if d.startswith("respond(") or '"task_update"' in d or d.startswith("task_update"):
        return {"key": k, "label": "respond", "detail": ""}
    return {"key": k, "label": k, "detail": d}


def verify_answer_dates(
    answer: str,
    commitments: dict[str, Commitment],
) -> list[dict[str, Any]]:
    """Flag ISO dates in answer that do not appear in the cited ledger commitments."""
    if not answer or not commitments:
        return []

    cited = [c for c in _CID_RE.findall(answer) if c in commitments]
    if cited:
        pool = [commitments[cid] for cid in cited]
    else:
        pool = [comp for comp in commitments.values() if comp.status == "open"]

    allowed_dates: set[str] = set()
    for comp in pool:
        if comp.due is not None:
            allowed_dates.add(comp.due.isoformat())
        for d, _ in comp.due_history:
            allowed_dates.add(d.isoformat())
        for d, _ in comp.restated_dues:
            allowed_dates.add(d.isoformat())

    unverified: list[dict[str, Any]] = []
    for m in _ISO_DATE_RE.finditer(answer):
        ds = m.group(1)
        if ds not in allowed_dates:
            unverified.append({"date": ds, "start": m.start(), "end": m.end()})
    return unverified
