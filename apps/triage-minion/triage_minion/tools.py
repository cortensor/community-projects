"""OpenMinion tools. Every capability the agent has is declared here with its
risk scope, so the runtime's action policy and the approval gate can see it.
"""
from __future__ import annotations

import json
from pathlib import Path

from openminion import tool

from .policy import decide

_STORE = None
_REGISTRY: dict[str, dict] = {}
_DATA = Path(__file__).resolve().parent.parent / "data"


def bind(store) -> None:
    """Attach the store the tools operate on (called once by the CLI)."""
    global _STORE, _REGISTRY
    _STORE = store
    reg_path = _DATA / "registry.json"
    _REGISTRY = json.loads(reg_path.read_text(encoding="utf-8")) if reg_path.exists() else {}


def _need_store():
    if _STORE is None:
        raise RuntimeError("tools.bind(store) must be called before the agent runs")
    return _STORE


@tool(min_scope="READ_ONLY", idempotent=True)
def list_tickets(limit: int = 10) -> str:
    """List incoming request ids with subject, newest first (max 10)."""
    store = _need_store()
    tickets = store.load_tickets()[: max(1, min(limit, 10))]
    return "\n".join(f"{t.id}|{t.subject}|{t.received}" for t in tickets)


@tool(min_scope="READ_ONLY", idempotent=True)
def read_ticket(ticket_id: str) -> str:
    """Read one request body by id."""
    store = _need_store()
    t = store.get_ticket(ticket_id)
    if t is None:
        return f"ERROR: no ticket {ticket_id}"
    return f"{t.id}|{t.requester}|{t.received}|{t.subject}\n{t.body}"


@tool(min_scope="READ_ONLY", idempotent=True)
def classify_ticket(ticket_id: str) -> str:
    """Return the deterministic triage decision for one request as JSON."""
    store = _need_store()
    t = store.get_ticket(ticket_id)
    if t is None:
        return f"ERROR: no ticket {ticket_id}"
    return json.dumps(decide(t).as_dict(), ensure_ascii=False)


@tool(min_scope="READ_ONLY", idempotent=True)
def lookup_registry(key: str) -> str:
    """Look up a vendor or order in the local registry (name, status, contact)."""
    hit = _REGISTRY.get(key.strip())
    if not hit:
        near = [k for k in _REGISTRY if key.strip()[:2] and key.strip()[:2] in k]
        return json.dumps({"found": False, "candidates": near[:3]}, ensure_ascii=False)
    return json.dumps({"found": True, **hit}, ensure_ascii=False)


@tool(idempotent=True)
def save_draft(ticket_id: str, text: str) -> str:
    """Save a reply draft for one request (local write, no send)."""
    store = _need_store()
    path = store.save_draft(ticket_id, text)
    return f"draft saved for {ticket_id} -> {path}"


@tool(dangerous=True)
def queue_reply(ticket_id: str, text: str) -> str:
    """Queue a reply for sending. Irreversible: goes to a person first."""
    store = _need_store()
    path = store.queue_reply(ticket_id, text, approved_by="approval_gate")
    return f"queued {ticket_id} -> {path}"


ALL_TOOLS = [list_tickets, read_ticket, classify_ticket, lookup_registry, save_draft, queue_reply]
