"""The OpenMinion runtime path: one delegated triage run, fully logged.

Building blocks exercised here, all from the public 0.1.25 surface:
Agent with instructions, @tool decorated functions with scope metadata,
forced_tools, explicit session_id, run_stream progress deltas,
approval_callback, output_type typed output (optional, with a labelled
fallback), subagent delegation (optional), ProviderError and
TurnTimeoutError handling, and AgentRunResult stats.
"""
from __future__ import annotations

import ipaddress
import re
import socket
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

from .ledger import Ledger
from .providers import ROUTES, write_config
from .signals import extract_signals, suggested_priority

EVIDENCE_INSTRUCTIONS = """You gather evidence for one internal operations
ticket. Call search_ledger with plain keywords from the ticket, then call
extract_signals with the ticket text. If the ticket contains a URL, call
fetch_reference on it. Then return JSON matching the schema, summarising
only what the tools returned. This is not a request for current external
information."""

BRIEF_INSTRUCTIONS = """You write the triage brief for one internal
operations ticket, using the ticket, the gathered evidence, and the
deterministic signals you are given. This is not a request for current
external information. Reply in exactly this shape, plain lines, no markdown:

Verdict: accept, needs-info, or reject
Priority: low, normal, high, or urgent
Summary: two sentences at most
Next steps:
- first concrete step
- second concrete step
- third concrete step
Risks:
- one risk if this waits

Keep the whole brief under 180 words. If the evidence says the ledger already holds the same task, say so in
the summary and choose needs-info."""


def _is_public_host(host: str) -> bool:
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return False
    for info in infos:
        ip = ipaddress.ip_address(info[4][0])
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            return False
    return True


def fetch_reference_text(url: str, timeout: float = 10.0, limit: int = 4000) -> str:
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        return "Refused: only http and https URLs can be fetched."
    if not _is_public_host(parsed.hostname):
        return "Refused: that host resolves to a non-public address."
    request = urllib.request.Request(url, headers={"User-Agent": "delegation-ledger/0.1"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(200_000)
    except Exception as exc:  # network errors are data for the brief
        return f"Fetch failed: {type(exc).__name__}: {exc}"
    text = raw.decode("utf-8", errors="replace")
    text = re.sub(r"(?is)<(script|style).*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit] or "Fetched, but the page held no readable text."


def parse_brief(text: str, signals: dict) -> dict:
    """Read the headed brief shape; fall back to signal-based fields.

    The fallback is labelled in the receipt (brief_source), never hidden.
    """
    clean = re.sub(r"^openminion:\s*", "", (text or "").strip())
    brief = {"verdict": "", "priority": "", "summary": "",
             "next_steps": [], "risks": [], "raw_text": clean}
    section = None
    for line in clean.splitlines():
        stripped = line.strip().lstrip("#* ").strip()
        low = stripped.lower()
        if low.startswith("verdict:"):
            brief["verdict"] = re.split(r"[\s.,;:-]", stripped.split(":", 1)[1].strip().lower())[0] if stripped.split(":",1)[1].strip() else ""
            section = None
        elif low.startswith("priority:"):
            brief["priority"] = re.split(r"[\s.,;:-]", stripped.split(":", 1)[1].strip().lower())[0] if stripped.split(":",1)[1].strip() else ""
            section = None
        elif low.startswith("summary:"):
            brief["summary"] = stripped.split(":", 1)[1].strip()
            section = "summary"
        elif low.startswith("next steps"):
            section = "next_steps"
            rest = stripped.split(":", 1)[1].strip() if ":" in stripped else ""
            for item in re.split(r"\s*\d+[.)]\s*", rest):
                if item.strip():
                    brief["next_steps"].append(item.strip())
        elif low.startswith("risks"):
            section = "risks"
        elif stripped.startswith(("-", "•")) or re.match(r"^\d+[.)]\s", stripped):
            item = re.sub(r"^(-|•|\d+[.)])\s*", "", stripped)
            if section in ("next_steps", "risks") and item:
                brief[section].append(item)
        elif section == "summary" and stripped:
            brief["summary"] = (brief["summary"] + " " + stripped).strip()
    if brief["verdict"] not in ("accept", "needs-info", "reject"):
        brief["verdict"] = "needs-info" if signals.get("word_count", 0) < 12 else "accept"
        brief["verdict_source"] = "fallback: model verdict missing or unreadable"
    if brief["priority"] not in ("low", "normal", "high", "urgent"):
        from .signals import Signals
        brief["priority"] = suggested_priority(Signals(**{
            k: signals[k] for k in Signals.__dataclass_fields__ if k in signals}))
        brief["priority_source"] = "fallback: from deterministic urgency signals"
    if len(brief["summary"]) < 40 or brief["summary"].lower().startswith("triage brief"):
        sentences = [re.sub(r"^[#*\-\d.)\s]+", "", line).replace("**", "").strip()
                     for line in clean.splitlines()]
        substantive = [line for line in sentences
                       if len(line) > 60 and not line.lower().startswith(
                           ("verdict", "priority", "summary", "next steps", "risks"))]
        if substantive:
            brief["summary"] = substantive[0]
    if not brief["next_steps"]:
        items = []
        for line in clean.splitlines():
            stripped = line.strip()
            if stripped.startswith(("-", "•")):
                item = re.sub(r"^(-|•)\s*", "", stripped).replace("**", "").strip()
                if len(item) > 12 and not item.endswith(":"):
                    items.append(item)
        brief["next_steps"] = items[:6]
    if not brief["summary"]:
        brief["summary"] = clean[:280] or "The model returned no readable brief."
    summary = re.sub(r"#{1,6}\s*", "", brief["summary"])
    summary = summary.replace("**", "")
    summary = re.split(r"\s*-\s+\w[^:]{0,40}:", summary)[0]
    summary = summary.strip()
    brief["summary"] = summary[:420].rsplit(" ", 1)[0] + ("..." if len(summary) > 420 else "")
    brief["next_steps"] = [step.replace("**", "").strip() for step in brief["next_steps"] if step.replace("*", "").strip()][:6]
    brief["risks"] = brief["risks"][:4]
    if not brief["next_steps"]:
        brief["next_steps"] = ["Read the raw model text on this receipt and assign an owner."]
    brief["brief_source"] = "headed text parsed from the model reply"
    return brief


def run_task(task: str, route_id: str, ledger: Ledger, workdir: str | Path,
             session_id: str | None = None, typed_output: bool = False,
             subagent_review: bool = False, timeout_seconds: float = 600,
             on_event=None) -> dict:
    """Run one delegated task through OpenMinion and return a draft receipt.

    The draft is not filed. Filing needs a human decision, see Ledger.
    """
    from openminion import (Agent, AgentOutputValidationError, ProviderError,
                           TurnTimeoutError, subagent, tool)

    route = ROUTES[route_id]
    config_path = write_config(route, Path(workdir) / "config")
    signals = extract_signals(task).to_dict()
    events: list[dict] = []
    tool_log: list[dict] = []
    started = time.time()

    def emit(kind: str, detail: str):
        event = {"t": round(time.time() - started, 1), "kind": kind, "detail": detail}
        events.append(event)
        if on_event:
            on_event(event)

    def logged(name, fn):
        def wrapper(*args, **kwargs):
            t0 = time.time()
            result = fn(*args, **kwargs)
            entry = {"tool": name, "args": [str(a)[:200] for a in args],
                     "result_preview": str(result)[:300],
                     "seconds": round(time.time() - t0, 2)}
            tool_log.append(entry)
            emit("tool", f"{name}({entry['args'][0] if entry['args'] else ''}) "
                         f"returned in {entry['seconds']}s")
            return result
        wrapper.__name__ = name
        return wrapper

    @tool(min_scope="READ_ONLY", idempotent=True)
    def search_ledger(query: str) -> str:
        """Search prior delegation receipts for related tasks. Plain keywords."""
        def _search(q):
            rows = ledger.search_text(q)
            if not rows:
                return f"No prior receipts match. The ledger holds {ledger.count()} entries."
            lines = [f"{len(rows)} related receipt(s):"]
            for r in rows:
                lines.append(f"- {r['id']} [{r['decision']}] {r['task'][:120]}")
            return "\n".join(lines)
        return logged("search_ledger", _search)(query)

    @tool(name="extract_signals", min_scope="READ_ONLY", idempotent=True)
    def extract_signals_tool(text: str) -> str:
        """Extract error codes, dates, money, URLs, and urgency from task text."""
        def _extract(t):
            s = extract_signals(t)
            return (f"error_codes={s.error_codes} dates={s.dates} money={s.money} "
                    f"urls={s.urls} urgency={s.urgency_score} hits={s.urgency_hits}")
        return logged("extract_signals", _extract)(text)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def fetch_reference(url: str) -> str:
        """Fetch a public http or https URL and return readable text."""
        return logged("fetch_reference", fetch_reference_text)(url)

    approvals: list[dict] = []

    def approval_callback(tool_name, args, approval_id):
        # Read-only tools are pre-approved by policy; anything else is
        # denied here and the denial is written into the receipt.
        allowed = tool_name in ("search_ledger", "extract_signals", "fetch_reference")
        approvals.append({"tool": tool_name, "approval_id": str(approval_id),
                          "allowed": allowed})
        emit("approval", f"{tool_name}: {'allowed' if allowed else 'denied'}")
        return allowed

    def on_delta(delta):
        label = getattr(delta, "label", None)
        if label:
            emit("phase", str(label))
        elif isinstance(delta, dict) and delta.get("kind"):
            emit("runtime", str(delta["kind"]))

    from pydantic import BaseModel

    class Evidence(BaseModel):
        ledger_findings: str
        signal_findings: str
        reference_findings: str

    class Brief(BaseModel):
        verdict: str
        priority: str
        summary: str
        next_steps: list[str]
        risks: list[str]

    session = session_id or f"ledger-{int(started)}"
    emit("run", f"route {route.id}, model {route.model}, session {session}")
    stats_total: dict = {}
    run_ids: list[str] = []

    def add_stats(result):
        for key, value in dict(getattr(result, "stats", {}) or {}).items():
            if isinstance(value, (int, float)):
                stats_total[key] = stats_total.get(key, 0) + value
        if getattr(result, "run_id", None):
            run_ids.append(result.run_id)

    # Phase A, evidence. output_type is load-bearing here, not cosmetic:
    # measured on 0.1.25 with a local 1.5B model, the same agent without
    # output_type takes a respond route and forced_tools never fire,
    # while with output_type the act route runs and the tools execute.
    # See docs/BUILDING-BLOCKS.md, finding 2.
    evidence_text = ""
    try:
        emit("phase-a", "gathering evidence with forced tools")
        with Agent(instructions=EVIDENCE_INSTRUCTIONS,
                   tools=[search_ledger, extract_signals_tool, fetch_reference],
                   forced_tools=["search_ledger", "extract_signals"],
                   output_type=Evidence, session_id=session,
                   config_path=str(config_path)) as agent:
            try:
                evidence = agent.run_stream(
                    "Check the ledger and extract signals for this internal "
                    f"operations ticket, then return the evidence JSON.\nTicket: {task}",
                    timeout_seconds=timeout_seconds, on_delta=on_delta,
                    approval_callback=approval_callback)
                add_stats(evidence)
                if getattr(evidence, "output", None) is not None:
                    out = evidence.output
                    evidence_text = (f"Ledger: {out.ledger_findings}\n"
                                     f"Signals: {out.signal_findings}\n"
                                     f"Reference: {out.reference_findings}")
                    emit("phase-a", "typed evidence validated by the SDK")
                else:
                    evidence_text = evidence.text
            except AgentOutputValidationError as exc:
                # Small models miss the schema. The raw text is preserved
                # on the exception and the tool log already holds the
                # evidence, so the run continues, labelled.
                evidence_text = exc.raw_text or ""
                emit("phase-a", "typed evidence missed the schema, raw text "
                                "kept as evidence (labelled fallback)")

        # Phase B, brief. Same session, so the model keeps continuity.
        emit("phase-b", "writing the brief from ticket, evidence, and signals")
        brief_kwargs = dict(instructions=BRIEF_INSTRUCTIONS, session_id=session,
                            config_path=str(config_path))
        if typed_output:
            brief_kwargs["output_type"] = Brief
        brief = None
        review_text = ""
        with Agent(**brief_kwargs) as agent:
            message = ("Internal operations ticket, not a request for current "
                       "external information. Use only the ticket, evidence, "
                       f"and signals below.\nTicket: {task}\n\nEvidence gathered:\n{evidence_text}\n\n"
                       f"Deterministic signals: {signals}\n\n"
                       "Write the triage brief now.")
            try:
                result = agent.run_stream(
                    message, timeout_seconds=timeout_seconds, on_delta=on_delta,
                    approval_callback=approval_callback)
                add_stats(result)
                if typed_output and getattr(result, "output", None) is not None:
                    out = result.output
                    brief = {"verdict": out.verdict, "priority": out.priority,
                             "summary": out.summary, "next_steps": out.next_steps,
                             "risks": out.risks, "raw_text": result.text,
                             "brief_source": "typed output validated by the SDK"}
                elif "grounded current" in result.text and "live-data" in result.text:
                    emit("phase-b", "freshness guardrail refused the brief, "
                                    "retrying once with explicit internal framing")
                    retry = agent.run_stream(
                        "Brief writing task for the operations team. The "
                        f"ticket is: {task}\nEvidence: {evidence_text}\n"
                        f"Signals: {signals}\nWrite Verdict, Priority, "
                        "Summary, Next steps, Risks from that ticket only.",
                        timeout_seconds=timeout_seconds, on_delta=on_delta,
                        approval_callback=approval_callback)
                    add_stats(retry)
                    brief = parse_brief(retry.text, signals)
                    brief["brief_source"] = ("headed text parsed after one "
                                             "freshness-guardrail retry")
                else:
                    brief = parse_brief(result.text, signals)
            except AgentOutputValidationError as exc:
                emit("phase-b", "typed brief missed the schema, raw text "
                                "parsed instead (labelled fallback)")
                brief = parse_brief(exc.raw_text or "", signals)
                brief["brief_source"] = ("fallback: typed output validation "
                                         "failed, raw model text parsed")
            if subagent_review:
                emit("delegation", "handing the brief to a bounded review subagent")
                child = subagent(
                    agent, name="risk-reviewer",
                    instructions="You review triage briefs. Reply with one "
                                 "sentence naming the biggest risk if the "
                                 "brief is wrong.")
                review = child.run(
                    f"Ticket: {task}\nBrief summary: {brief['summary']}",
                    timeout_seconds=timeout_seconds)
                add_stats(review)
                review_text = re.sub(r"^openminion:\s*", "", review.text.strip())
                emit("delegation", "review subagent replied")
    except ProviderError as exc:
        emit("error", f"provider failed: {exc.code}")
        raise RunFailure("provider", f"{exc.code}: {exc.message}", events) from exc
    except TurnTimeoutError as exc:
        emit("error", "turn timed out")
        raise RunFailure("timeout", str(exc), events) from exc

    if review_text:
        brief["risks"] = brief.get("risks", []) + [f"Review subagent: {review_text}"]
    brief["evidence"] = evidence_text[:2000]
    emit("done", f"brief ready in {round(time.time() - started, 1)}s, "
                 f"{len(tool_log)} tool call(s) on record")
    return _draft(task, route, signals, brief, tool_log, events, approvals,
                  session_id=session,
                  run_id=run_ids[-1] if run_ids else None,
                  stats=stats_total, seconds=time.time() - started,
                  review_text=review_text)

class RunFailure(Exception):
    def __init__(self, kind: str, message: str, events: list):
        super().__init__(message)
        self.kind = kind
        self.message = message
        self.events = events


def _draft(task, route, signals, brief, tool_log, events, approvals,
           session_id, run_id, stats, seconds, review_text) -> dict:
    return {
        "task": task, "route": route.id, "model": route.model,
        "session_id": session_id, "run_id": run_id, "brief": brief,
        "tool_log": tool_log, "signals": signals, "stats": stats,
        "events": events, "approvals": approvals,
        "seconds": round(seconds, 1), "review_text": review_text,
    }
