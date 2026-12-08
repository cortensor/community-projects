"""Cassette storage: canonical request keys and JSONL record/replay files."""

from __future__ import annotations

import hashlib
import json
import re
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

# Fields that never change the model's answer and must not split a cassette key.
_VOLATILE_KEYS = {"stream", "keep_alive", "keepalive"}

CHAT_PATHS = ("/api/chat", "/v1/chat/completions", "/api/generate")


def canonical(value: Any) -> str:
    """Stable JSON for hashing: sorted keys, no whitespace, UTF-8 preserved."""
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


# OpenMinion stamps run ids, thread ids and timestamps into its own prompts, so two
# identical runs produce byte-different requests. Masking these keeps the cassette
# keyed on what actually decides the answer.
_VOLATILE_PATTERNS = (
    (re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"), "<uuid>"),
    (re.compile(r"\b[0-9a-f]{64}\b"), "<hex64>"),
    (re.compile(r"\b[0-9a-f]{40}\b"), "<hex40>"),
    (re.compile(r"\b[0-9a-f]{32}\b"), "<hex32>"),
    (re.compile(r"\b[0-9a-f]{16}\b"), "<hex16>"),
    (re.compile(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?"), "<timestamp>"),
    (re.compile(r"\b1[6-9]\d{8}(?:\d{3})?\b"), "<epoch>"),
)


# Runtime bookkeeping that the SDK injects into its own prompts. It describes the
# session, not the task, and it changes on every run.
_BLOCK_PATTERNS = (
    (re.compile(r"Active state: \{.*?\}", re.S), "Active state: <state>"),
    (re.compile(r'"decision_context_[a-z_]+"\s*:\s*(null|"(?:[^"\\]|\\.)*")'), '"decision_context_*":<ctx>'),
    (re.compile(r'"capture_[a-z_]+"\s*:\s*"[^"]*"'), '"capture_*":"<id>"'),
    (re.compile(r"Runtime Grounding facts:.*?(?=\n[A-Z][a-z]+:|\Z)", re.S), "Runtime Grounding facts: <grounding>"),
)


def mask_volatile(text: str) -> str:
    """Replace identifiers and clocks that change between otherwise identical runs."""
    for pattern, replacement in _BLOCK_PATTERNS:
        text = pattern.sub(replacement, text)
    for pattern, replacement in _VOLATILE_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def normalize(value: Any) -> Any:
    """Mask volatile text anywhere inside a request body before hashing."""
    if isinstance(value, str):
        return mask_volatile(value)
    if isinstance(value, dict):
        return {k: normalize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [normalize(v) for v in value]
    return value


def strip_volatile(body: Any) -> Any:
    if isinstance(body, dict):
        return {k: strip_volatile(v) for k, v in body.items() if k not in _VOLATILE_KEYS}
    if isinstance(body, list):
        return [strip_volatile(v) for v in body]
    return body


_MESSAGE_KEYS = ("role", "content", "name", "tool_calls")


def _clean_message(message: Any) -> Any:
    """Keep the conversational payload; drop transport ids the runtime regenerates."""
    if not isinstance(message, dict):
        return message
    cleaned = {k: message.get(k) for k in _MESSAGE_KEYS if k in message}
    if "tool_calls" in cleaned:
        cleaned["tool_calls"] = [
            {"name": (c.get("function") or {}).get("name"),
             "arguments": (c.get("function") or {}).get("arguments")}
            for c in cleaned["tool_calls"] or []
        ]
    return cleaned


def request_projection(body: Any) -> Any:
    """The part of a request the developer controls: the conversation and the tools.

    OpenMinion injects session state, clocks and run ids into *system* messages, and the
    number and order of those blocks changes between runs. Comparing them positionally
    would report drift on every replay, so they are left out of the comparison; the
    developer's own words are still checked inside the non-system messages, and a tool
    surface change still shows up as drift.
    """
    body = strip_volatile(body or {})
    messages = body.get("messages") if isinstance(body, dict) else None
    if messages is None:
        return body
    visible = [_clean_message(m) for m in messages if (m or {}).get("role") != "system"]
    tools = []
    for tool in body.get("tools") or []:
        fn = (tool or {}).get("function") or {}
        tools.append({"name": fn.get("name"), "parameters": fn.get("parameters")})
    return {"messages": visible, "tools": tools, "format": body.get("format")}


def request_key(path: str, body: Any, *, mask: bool = True, projection: bool = True) -> str:
    """Hash of everything that can change the model's response."""
    payload = {"path": path, "body": strip_volatile(body)}
    if projection:
        payload = {"path": path, "body": request_projection(body)}
    if mask:
        payload = normalize(payload)
    return hashlib.sha256(canonical(payload).encode("utf-8")).hexdigest()


def is_chat_path(path: str) -> bool:
    return any(path.rstrip("/").endswith(p) for p in CHAT_PATHS)


@dataclass
class Entry:
    key: str
    seq: int
    path: str
    request: Any
    response: Any
    status: int
    raw: str
    recorded_at: str = ""
    hits: int = 0

    def to_json(self) -> dict[str, Any]:
        return {
            "key": self.key,
            "seq": self.seq,
            "path": self.path,
            "request": self.request,
            "response": self.response,
            "status": self.status,
            "raw": self.raw,
            "recorded_at": self.recorded_at,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> "Entry":
        return cls(
            # Recompute the key with the current masking rules: a cassette recorded by
            # an older version still has to replay after the rules improve.
            key=request_key(data.get("path", "/api/chat"), data.get("request")),
            seq=int(data.get("seq", 0)),
            path=data.get("path", "/api/chat"),
            request=data.get("request"),
            response=data.get("response"),
            status=int(data.get("status", 200)),
            raw=data.get("raw", ""),
            recorded_at=data.get("recorded_at", ""),
        )


@dataclass
class Cassette:
    """Append-only recording of model traffic for one agent run."""

    path: Path
    entries: list[Entry] = field(default_factory=list)
    meta: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def open(cls, path: Path | str) -> "Cassette":
        path = Path(path)
        cassette = cls(path=path)
        if path.exists():
            with path.open("r", encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    data = json.loads(line)
                    if data.get("_meta"):
                        cassette.meta.update(data["_meta"])
                        continue
                    cassette.entries.append(Entry.from_json(data))
        return cassette

    def add(self, *, path: str, request: Any, response: Any, status: int, raw: str) -> Entry:
        entry = Entry(
            key=request_key(path, request),
            seq=len(self.entries),
            path=path,
            request=strip_volatile(request),
            response=response,
            status=status,
            raw=raw,
            recorded_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        )
        self.entries.append(entry)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(entry.to_json(), ensure_ascii=False) + "\n")
        return entry

    def write_meta(self, meta: dict[str, Any]) -> None:
        self.meta.update(meta)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"_meta": meta}, ensure_ascii=False) + "\n")

    def lookup(self, path: str, request: Any, *, mask: bool = True) -> Entry | None:
        key = request_key(path, request, mask=mask)
        for entry in self.entries:
            if entry.key == key:
                entry.hits += 1
                return entry
        return None

    def closest(self, path: str, request: Any) -> tuple[Entry | None, str]:
        """Best-effort explanation of a drift: which recorded message diverged, and how."""
        messages = (request_projection(request) or {}).get("messages") or []
        best: Entry | None = None
        best_score = -1
        for entry in self.entries:
            other = (request_projection(entry.request) or {}).get("messages") or []
            score = 0
            for a, b in zip(messages, other):
                if canonical(normalize(a)) != canonical(normalize(b)):
                    break
                score += 1
            if score > best_score:
                best_score, best = score, entry
        if best is None:
            return None, "cassette is empty"
        other = (request_projection(best.request) or {}).get("messages") or []
        idx = best_score
        if idx >= len(messages) and idx >= len(other):
            return best, "conversation matches; the tool surface or output format changed"
        if idx >= len(messages) or idx >= len(other):
            return best, f"message count differs: replay sent {len(messages)}, recorded {len(other)}"
        role = messages[idx].get("role", "?")
        return best, (
            f"first divergence at message[{idx}] ({role}):\n"
            f"    recorded: {_short(other[idx])}\n"
            f"    replay:   {_short(messages[idx])}"
        )

    def __len__(self) -> int:
        return len(self.entries)

    def keys(self) -> Iterable[str]:
        return (e.key for e in self.entries)


def _short(message: Any, limit: int = 220) -> str:
    text = message.get("content") if isinstance(message, dict) else message
    if isinstance(text, list):
        text = canonical(text)
    text = "" if text is None else str(text)
    text = " ".join(text.split())
    return text[:limit] + ("…" if len(text) > limit else "")
