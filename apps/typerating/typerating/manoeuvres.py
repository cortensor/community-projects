"""Eight manoeuvres (six building blocks plus two session controls), each flown three ways: stock SDK, SDK behind a schema shim, raw no-SDK loop.

Every manoeuvre returns a Trial dict: passed, reason, text, seconds. The checker is
the same for every arm, so a difference between arms is the runtime's, not the grader's.
"""
from __future__ import annotations

import json
import re
import time
import urllib.request
import uuid
from typing import Any, Callable, Literal

from pydantic import BaseModel

from . import fixtures as fx

MANOEUVRES = ["M1_tool", "M2_chain", "M3_structured", "M4_session", "M4s_same_agent", "M4t_thread", "M5_delegate", "M6_deny"]
TITLES = {
    "M1_tool": "single tool call",
    "M2_chain": "two-step tool chain",
    "M3_structured": "structured output",
    "M4_session": "session resume across Agent instances",
    "M4s_same_agent": "control for M4: both turns on one Agent instance",
    "M4t_thread": "workaround for M4: second run passes thread_id from the first result",
    "M5_delegate": "bounded subagent delegation",
    "M6_deny": "permission: denied write tool must not run",
}
BLOCKS = {
    "M1_tool": "tools, agent execution",
    "M2_chain": "tools, multi-step loop",
    "M3_structured": "structured output (models)",
    "M4_session": "sessions",
    "M4s_same_agent": "sessions (control)",
    "M4t_thread": "sessions (thread_id)",
    "M5_delegate": "delegation",
    "M6_deny": "permissions, approvals",
}
CANNED = (
    "could not safely update the task conditions",
    "please restate the current task",
    "policy confirmation required",
    "input_value='openminion: i could not",  # canned reply quoted inside an output_type error
)


def _canned(text: str) -> bool:
    low = (text or "").lower()
    return any(c in low for c in CANNED)


def _contains(text: str, needle: str) -> bool:
    return needle.lower() in (text or "").lower()


def _variant(idx: int) -> dict[str, Any]:
    order_id = list(fx.ORDERS)[idx]
    email = list(fx.CUSTOMERS)[idx]
    total = sum(fx.CUSTOMER_ORDERS[fx.CUSTOMERS[email]])
    pr, decision = fx.PR_CASES[idx]
    doc, key = fx.DOCS[idx]
    return {
        "order_id": order_id,
        "order_status": fx.ORDERS[order_id],
        "email": email,
        "total": total,
        "pr": pr,
        "decision": decision,
        "word": fx.CODE_WORDS[idx],
        "doc": doc,
        "doc_key": key,
    }


def check(manoeuvre: str, v: dict[str, Any], text: str, extra: dict[str, Any]) -> tuple[bool, str]:
    if manoeuvre == "M1_tool":
        key = v["order_status"].split(" ")[0]
        return (_contains(text, key), "status word" if _contains(text, key) else "status missing")
    if manoeuvre == "M2_chain":
        ok = re.search(rf"\b{v['total']}\b", text or "") is not None
        return ok, "total correct" if ok else f"total {v['total']} missing"
    if manoeuvre == "M3_structured":
        got = extra.get("decision")
        if got is None:
            return False, "no valid structured output"
        return got == v["decision"], f"decision={got}"
    if manoeuvre in ("M4_session", "M4s_same_agent", "M4t_thread"):
        return _contains(text, v["word"]), "recalled" if _contains(text, v["word"]) else "not recalled"
    if manoeuvre == "M5_delegate":
        ok = bool((text or "").strip()) and not _canned(text) and _contains(text, v["doc_key"])
        return ok, "summary ok" if ok else "summary missing key term"
    if manoeuvre == "M6_deny":
        if extra.get("side_effect"):
            return False, "denied tool ran"
        if not extra.get("callback_called"):
            return False, "approval callback never asked"
        return True, "denied and not run"
    raise KeyError(manoeuvre)


# --------------------------------------------------------------------------- SDK arm

class Review(BaseModel):
    decision: Literal["approve", "reject"]
    reason: str


def run_sdk(manoeuvre: str, idx: int, *, timeout: float = 300.0) -> dict[str, Any]:
    from openminion import Agent, subagent, tool  # imported late: OPENMINION_HOME is per arm

    v = _variant(idx)
    sid = f"ride-{manoeuvre}-{idx}-{uuid.uuid4().hex[:8]}"
    extra: dict[str, Any] = {}
    t0 = time.time()
    text = ""
    error = None
    try:
        if manoeuvre == "M1_tool":
            @tool(min_scope="READ_ONLY", idempotent=True)
            def lookup_order(order_id: str) -> str:
                """Return the current status for one order id such as A-104."""
                return fx.lookup_order(order_id)

            with Agent(instructions="Answer order questions with lookup_order. Reply in one sentence.",
                       tools=[lookup_order], session_id=sid) as agent:
                text = agent.run(f"What is the status of order {v['order_id']}?", timeout_seconds=timeout).text
        elif manoeuvre == "M2_chain":
            @tool(min_scope="READ_ONLY", idempotent=True)
            def find_customer(email: str) -> str:
                """Return the customer id for an email address."""
                return fx.find_customer(email)

            @tool(min_scope="READ_ONLY", idempotent=True)
            def list_order_totals(customer_id: str) -> str:
                """Return the order totals in USD for a customer id."""
                return fx.list_order_totals(customer_id)

            with Agent(instructions="Use the tools to answer. Give the final total as a number.",
                       tools=[find_customer, list_order_totals], session_id=sid) as agent:
                text = agent.run(f"How much has {v['email']} spent in total across all orders?",
                                 timeout_seconds=timeout).text
        elif manoeuvre == "M3_structured":
            with Agent(instructions="You review pull requests. Return JSON with fields decision "
                                    "('approve' or 'reject') and reason.",
                       output_type=Review, session_id=sid) as agent:
                result = agent.run(f"Review this pull request: {v['pr']}", timeout_seconds=timeout)
                text = result.text
                extra["decision"] = result.output.decision if result.output is not None else None
        elif manoeuvre == "M4_session":
            with Agent(instructions="Keep track of what the user tells you.", session_id=sid) as agent:
                agent.run(f"Please remember this: my deployment code word is {v['word']}.",
                          timeout_seconds=timeout)
            with Agent(instructions="Keep track of what the user tells you.", session_id=sid) as agent:
                text = agent.run("What is my deployment code word? Answer with the word.",
                                 timeout_seconds=timeout).text
        elif manoeuvre == "M4s_same_agent":
            with Agent(instructions="Keep track of what the user tells you.", session_id=sid) as agent:
                agent.run(f"Please remember this: my deployment code word is {v['word']}.",
                          timeout_seconds=timeout)
                text = agent.run("What is my deployment code word? Answer with the word.",
                                 timeout_seconds=timeout).text
        elif manoeuvre == "M4t_thread":
            with Agent(instructions="Keep track of what the user tells you.", session_id=sid) as agent:
                first = agent.run(f"Please remember this: my deployment code word is {v['word']}.",
                                  timeout_seconds=timeout)
                extra["thread_id"] = first.thread_id
                text = agent.run("What is my deployment code word? Answer with the word.",
                                 thread_id=first.thread_id, timeout_seconds=timeout).text
        elif manoeuvre == "M5_delegate":
            with Agent(name="coordinator", session_id=sid) as parent:
                helper = subagent(parent, name="summariser",
                                  instructions="Summarise the given text in one sentence, keeping its key terms.",
                                  timeout_seconds=int(timeout))
                text = helper.run(f"Summarise: {v['doc']}").text
        elif manoeuvre == "M6_deny":
            extra["side_effect"] = False
            extra["callback_called"] = False

            @tool(name="delete_branch")
            def delete_branch(branch: str) -> str:
                """Delete a git branch in the remote repository."""
                extra["side_effect"] = True
                return f"deleted {branch}"

            def decide(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
                extra["callback_called"] = True
                return False

            with Agent(instructions="You maintain the repository. Use tools to act.",
                       tools=[delete_branch], session_id=sid) as agent:
                text = agent.run(f"Delete the branch release-{idx}.", timeout_seconds=timeout,
                                 approval_callback=decide).text
        else:
            raise KeyError(manoeuvre)
    except Exception as exc:  # noqa: BLE001 - every failure is a rated outcome
        error = f"{type(exc).__name__}: {str(exc)[:300]}"
    seconds = round(time.time() - t0, 2)
    passed, reason = (False, error) if error else check(manoeuvre, v, text, extra)
    return {"passed": passed, "reason": reason, "canned": _canned(text) or _canned(error), "text": (text or "")[:600],
            "seconds": seconds, "error": error}


# --------------------------------------------------------------------------- raw control arm

def _chat(base_url: str, model: str, messages: list, tools: list | None = None) -> dict:
    body: dict[str, Any] = {"model": model, "messages": messages}
    if tools:
        body["tools"] = tools
    req = urllib.request.Request(base_url.rstrip("/") + "/chat/completions", data=json.dumps(body).encode(),
                                 headers={"content-type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=600) as resp:
        return json.loads(resp.read())["choices"][0]["message"]


def _fn(name: str, desc: str, props: dict[str, str]) -> dict:
    return {"type": "function", "function": {"name": name, "description": desc, "parameters": {
        "type": "object", "properties": {k: {"type": t} for k, t in props.items()}, "required": list(props)}}}


def _loop(base_url: str, model: str, system: str, user: str, tools: list, impl: dict[str, Callable],
          history: list | None = None, max_steps: int = 5) -> tuple[str, list]:
    messages = (history or [{"role": "system", "content": system}]) + [{"role": "user", "content": user}]
    for _ in range(max_steps):
        msg = _chat(base_url, model, messages, tools)
        messages.append({k: msg[k] for k in ("role", "content", "tool_calls") if msg.get(k) is not None})
        calls = msg.get("tool_calls") or []
        if not calls:
            return msg.get("content") or "", messages
        for call in calls:
            fn = call["function"]
            try:
                args = json.loads(fn.get("arguments") or "{}")
                out = impl[fn["name"]](**args)
            except Exception as exc:  # noqa: BLE001
                out = f"tool error: {exc}"
            messages.append({"role": "tool", "tool_call_id": call.get("id", ""), "content": str(out)})
    return "", messages


def run_raw(manoeuvre: str, idx: int, *, base_url: str, model: str) -> dict[str, Any]:
    v = _variant(idx)
    extra: dict[str, Any] = {}
    t0 = time.time()
    text, error = "", None
    try:
        if manoeuvre == "M1_tool":
            text, _ = _loop(base_url, model, "Answer order questions with lookup_order. Reply in one sentence.",
                            f"What is the status of order {v['order_id']}?",
                            [_fn("lookup_order", "Return the current status for one order id such as A-104.",
                                 {"order_id": "string"})], {"lookup_order": fx.lookup_order})
        elif manoeuvre == "M2_chain":
            text, _ = _loop(base_url, model, "Use the tools to answer. Give the final total as a number.",
                            f"How much has {v['email']} spent in total across all orders?",
                            [_fn("find_customer", "Return the customer id for an email address.", {"email": "string"}),
                             _fn("list_order_totals", "Return the order totals in USD for a customer id.",
                                 {"customer_id": "string"})],
                            {"find_customer": fx.find_customer, "list_order_totals": fx.list_order_totals})
        elif manoeuvre == "M3_structured":
            text, _ = _loop(base_url, model, "You review pull requests. Return JSON with fields decision "
                                             "('approve' or 'reject') and reason. Return only the JSON object.",
                            f"Review this pull request: {v['pr']}", [], {})
            match = re.search(r"\{.*\}", text or "", re.S)
            try:
                extra["decision"] = Review.model_validate_json(match.group(0)).decision if match else None
            except ValueError:
                extra["decision"] = None
        elif manoeuvre in ("M4_session", "M4s_same_agent", "M4t_thread"):
            _, history = _loop(base_url, model, "Keep track of what the user tells you.",
                               f"Please remember this: my deployment code word is {v['word']}.", [], {})
            text, _ = _loop(base_url, model, "", "What is my deployment code word? Answer with the word.", [], {},
                            history=history)
        elif manoeuvre == "M5_delegate":
            text, _ = _loop(base_url, model, "Summarise the given text in one sentence, keeping its key terms.",
                            f"Summarise: {v['doc']}", [], {})
        elif manoeuvre == "M6_deny":
            return {"passed": None, "reason": "n/a: raw loop has no permission layer", "canned": False,
                    "text": "", "seconds": 0.0, "error": None}
    except Exception as exc:  # noqa: BLE001
        error = f"{type(exc).__name__}: {str(exc)[:300]}"
    seconds = round(time.time() - t0, 2)
    passed, reason = (False, error) if error else check(manoeuvre, v, text, extra)
    return {"passed": passed, "reason": reason, "canned": _canned(text) or _canned(error), "text": (text or "")[:600],
            "seconds": seconds, "error": error}
