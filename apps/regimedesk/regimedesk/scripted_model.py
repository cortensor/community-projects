"""Deterministic scripted model endpoint for offline reproducibility.

OpenMinion talks to any OpenAI-compatible provider. This module serves a
tiny local ``/v1/chat/completions`` endpoint whose "brain" is a rule-based
state machine over the conversation: it drives the RegimeDesk tool
workflow (fetch -> classify -> recall -> save), answers OpenMinion's
internal structured calls (freshness routing, closure judgment), and plays
the skeptic subagent from the actual vote evidence.

It is a test double for the *model*, not for the SDK: every OpenMinion
building block (tools, approvals, sessions, typed output, delegation,
error handling) executes for real. Swap in a live model with
``regimedesk run --provider cortensor-portal`` (or openrouter / zai /
ollama) — the agent code does not change.

Why not OpenMinion's built-in StubProvider? In 0.1.25 it is registered
internally but rejected by config validation ("Unknown provider 'stub'"),
so it cannot drive a config-based Agent run. This endpoint fills that gap
through the documented OpenAI-compatible provider route.
"""

from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

MODEL_NAME = "regimedesk-scripted-1"
SKEPTIC_MARKER = "REGIMEDESK-SKEPTIC"
FINALIZE_MARKER = "REGIMEDESK-FINALIZE"


# --------------------------------------------------------------------------
# Conversation inspection helpers
# --------------------------------------------------------------------------

def _message_text(message: dict[str, Any]) -> str:
    content = message.get("content")
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for item in content:
            if isinstance(item, dict):
                parts.append(str(item.get("text") or ""))
        return "".join(parts)
    return ""


def _all_text(messages: list[dict[str, Any]]) -> str:
    return "\n".join(_message_text(m) for m in messages)


def _tool_results(messages: list[dict[str, Any]]) -> dict[str, str]:
    """Map tool name -> latest result text, from assistant tool_calls + tool msgs."""
    call_names: dict[str, str] = {}
    results: dict[str, str] = {}
    for message in messages:
        if message.get("role") == "assistant":
            for call in message.get("tool_calls") or []:
                fn = call.get("function") or {}
                if call.get("id") and fn.get("name"):
                    call_names[call["id"]] = fn["name"]
        elif message.get("role") == "tool":
            name = call_names.get(str(message.get("tool_call_id") or ""))
            if name:
                results[name] = _message_text(message)
    return results


def _unwrap_tool_result(raw: str) -> str:
    """OpenMinion wraps tool output as {"outputs": {"data": ...}, ...}."""
    try:
        parsed = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return raw
    if isinstance(parsed, dict):
        outputs = parsed.get("outputs")
        if isinstance(outputs, dict) and "data" in outputs:
            data = outputs["data"]
            return data if isinstance(data, str) else json.dumps(data)
    return raw


_REQUIRED_KEYS = {
    "fetch_global_metrics": {"btc_dominance_pct", "total_market_cap_usd"},
    "fetch_breadth": {"advancers_pct", "sample_size"},
    "classify_regime": {"regime", "votes"},
    "recall_briefings": {"previous_briefings"},
    "save_briefing": {"saved"},
}


def _parse_tool_json(results: dict[str, str], name: str) -> dict[str, Any] | None:
    """Parse a tool result, returning None for errors/incomplete payloads."""
    raw = results.get(name)
    if raw is None:
        return None
    try:
        parsed = json.loads(_unwrap_tool_result(raw))
    except (json.JSONDecodeError, TypeError):
        return None
    if not isinstance(parsed, dict):
        return None
    required = _REQUIRED_KEYS.get(name)
    if required and not required.issubset(parsed.keys()):
        return None
    return parsed


def _tool_attempts(messages: list[dict[str, Any]], name: str) -> int:
    attempts = 0
    for message in messages:
        if message.get("role") != "assistant":
            continue
        for call in message.get("tool_calls") or []:
            if (call.get("function") or {}).get("name") == name:
                attempts += 1
    return attempts


def _tool_names_offered(payload: dict[str, Any]) -> set[str]:
    names: set[str] = set()
    for tool_spec in payload.get("tools") or []:
        fn = (tool_spec or {}).get("function") or {}
        if fn.get("name"):
            names.add(str(fn["name"]))
    return names


# --------------------------------------------------------------------------
# Response builders (OpenAI chat-completions shapes)
# --------------------------------------------------------------------------

def _text_response(text: str) -> dict[str, Any]:
    return {"role": "assistant", "content": text}


def _tool_call_response(name: str, arguments: dict[str, Any], call_id: str) -> dict[str, Any]:
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": call_id,
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
        ],
    }


def _submit_output(payload: dict[str, Any], fields: dict[str, Any]) -> dict[str, Any]:
    if "submit_output" in _tool_names_offered(payload):
        return _tool_call_response("submit_output", fields, "call_submit")
    return _text_response(json.dumps(fields))


# --------------------------------------------------------------------------
# Briefing composition (deterministic, from tool evidence only)
# --------------------------------------------------------------------------

def _fmt_usd(value: float) -> str:
    if abs(value) >= 1e12:
        return f"${value / 1e12:.3f}T"
    if abs(value) >= 1e9:
        return f"${value / 1e9:.1f}B"
    return f"${value:,.0f}"


def compose_briefing(
    metrics: dict[str, Any],
    breadth: dict[str, Any],
    verdict: dict[str, Any],
    previous: list[dict[str, Any]],
    *,
    skeptic: dict[str, Any] | None,
    saved: bool,
) -> dict[str, Any]:
    regime = str(verdict.get("regime") or "Neutral")
    confidence = str(verdict.get("confidence") or "low")
    votes = verdict.get("votes") or []
    vote_line = ", ".join(
        f"{v.get('signal')}={v.get('value')}{v.get('unit')} ({str(v.get('vote')).replace('_', '-')})"
        for v in votes
    )
    headline = (
        f"{regime} ({confidence} confidence): BTC dominance "
        f"{metrics.get('btc_dominance_pct')}%, market cap "
        f"{_fmt_usd(float(metrics.get('total_market_cap_usd') or 0))} "
        f"({metrics.get('market_cap_change_24h_pct')}% 24h), breadth "
        f"{breadth.get('advancers_pct')}% advancers."
    )
    evidence = [
        f"BTC dominance {metrics.get('btc_dominance_pct')}% "
        f"(ETH {metrics.get('eth_dominance_pct')}%).",
        f"Total market cap {_fmt_usd(float(metrics.get('total_market_cap_usd') or 0))}, "
        f"24h change {metrics.get('market_cap_change_24h_pct')}%.",
        f"Stablecoin share {metrics.get('stablecoin_share_pct')}% of total market cap.",
        f"Breadth: {breadth.get('advancers_pct')}% of top {breadth.get('sample_size')} "
        f"advancing; median 24h change {breadth.get('median_change_24h_pct')}%.",
        f"Signal votes: {vote_line}.",
    ]
    gainers = breadth.get("top_gainers") or []
    if gainers:
        top = gainers[0]
        evidence.append(
            f"Top gainer {top.get('symbol')} {top.get('percent_change_24h')}% (24h)."
        )

    if not previous:
        what_changed = "First briefing on record; no prior verdict to compare."
    else:
        last = previous[0]
        last_regime = str(last.get("regime") or "unknown")
        last_when = str(last.get("saved_at") or "earlier")
        if last_regime == regime:
            what_changed = (
                f"Regime unchanged versus the previous briefing "
                f"({last_regime}, {last_when})."
            )
        else:
            what_changed = (
                f"Regime changed: {last_regime} ({last_when}) -> {regime}. "
                "Treat the flip as provisional until the next run confirms it."
            )

    if skeptic is None:
        skeptic_summary = "Skeptic review pending."
        desk_response = "Desk response pending skeptic review."
    elif skeptic.get("unavailable"):
        skeptic_summary = "Skeptic unavailable this run; call stands on tool evidence alone."
        desk_response = (
            "Without a skeptic pass, the desk keeps the mechanical verdict and "
            "flags the missing challenge in the briefing."
        )
    else:
        skeptic_summary = (
            f"{skeptic.get('counter_case', '')} "
            f"Weakest signal: {skeptic.get('weakest_signal', '')} "
            f"Flip trigger: {skeptic.get('flip_trigger', '')}"
        ).strip()
        desk_response = (
            f"The desk keeps the {regime} call: it is the classifier's verdict "
            "over the four signals above, and the skeptic's counter-case is "
            "recorded here rather than hidden. The flip trigger above is the "
            "condition that would change the call."
        )

    watch_items = [
        "BTC dominance crossing the 48% / 55% band edges.",
        "Breadth advancers crossing 40% / 60%.",
        "Total market-cap 24h change beyond +/-2%.",
    ]
    if skeptic and skeptic.get("flip_trigger"):
        watch_items.append(f"Skeptic flip trigger: {skeptic['flip_trigger']}")

    signal_votes = [
        f"{v.get('signal')}={v.get('value')}{v.get('unit')} "
        f"({str(v.get('vote')).replace('_', '-')})"
        + (f" — {v.get('reading')}" if v.get("reading") else "")
        for v in votes
    ]
    return {
        "regime": regime,
        "confidence": confidence,
        "headline": headline,
        "evidence": evidence,
        "signal_votes": signal_votes,
        "what_changed": what_changed,
        "skeptic_summary": skeptic_summary,
        "desk_response": desk_response,
        "watch_items": watch_items,
        "saved": saved,
        "disclaimer": "Research aid only — not financial advice. Verify before acting.",
    }


def compose_skeptic_note(verdict: dict[str, Any]) -> dict[str, Any]:
    """Rule-based skepticism over the actual vote evidence."""
    votes = verdict.get("votes") or []
    regime = str(verdict.get("regime") or "Neutral")
    dissent = [
        v for v in votes
        if (regime == "Risk-Off" and v.get("vote") == "risk_on")
        or (regime == "Risk-On" and v.get("vote") == "risk_off")
    ]
    neutral = [v for v in votes if v.get("vote") == "neutral"]

    if dissent:
        names = ", ".join(str(v.get("signal")) for v in dissent)
        counter = (
            f"The {regime} call ignores dissenting evidence: {names} voted the "
            "other way. A regime call that needs to explain away its own inputs "
            "is weaker than the headline confidence suggests."
        )
        strength = "medium"
    elif neutral:
        names = ", ".join(str(v.get("signal")) for v in neutral)
        counter = (
            f"No signal actively dissents, but {names} sat in the neutral band. "
            "The call leans on the remaining signals; one band-edge crossing "
            "reshapes the vote."
        )
        strength = "low"
    else:
        counter = (
            "All four signals agree, so the counter-case is thin: agreement can "
            "reflect a single macro driver moving every input at once rather "
            "than four independent confirmations."
        )
        strength = "low"

    # Weakest signal = closest to a band edge (most likely to flip first).
    edges = {
        "btc_dominance": (48.0, 55.0),
        "market_cap_change_24h": (-2.0, 2.0),
        "stablecoin_share": (10.0, 15.0),
        "breadth_advancers": (40.0, 60.0),
    }
    weakest = "breadth_advancers"
    weakest_gap = float("inf")
    for vote in votes:
        signal = str(vote.get("signal"))
        if signal not in edges:
            continue
        value = float(vote.get("value") or 0.0)
        gap = min(abs(value - edge) for edge in edges[signal])
        if gap < weakest_gap:
            weakest_gap = gap
            weakest = signal
    weakest_text = (
        f"{weakest} sits closest to its band edge ({weakest_gap:.2f} away), "
        "so it is the signal most likely to flip on the next run."
    )

    flip = {
        "Risk-Off": "Breadth advancers rising above 60% while BTC dominance falls under 55%.",
        "Risk-On": "Breadth advancers falling under 40% while total market cap drops more than 2% in 24h.",
        "Neutral": "Any two neutral-band signals crossing into the same directional band.",
    }.get(regime, "Two signals crossing their band edges in the same direction.")

    return {
        "counter_case": counter,
        "weakest_signal": weakest_text,
        "flip_trigger": flip,
        "skeptic_confidence": strength,
    }


def _data_unavailable_briefing(
    metrics: dict[str, Any] | None,
    breadth: dict[str, Any] | None,
    verdict: dict[str, Any] | None,
) -> dict[str, Any]:
    missing = []
    if metrics is None:
        missing.append("global metrics")
    if breadth is None:
        missing.append("breadth")
    if verdict is None:
        missing.append("regime classification")
    return {
        "regime": "Neutral",
        "confidence": "low",
        "headline": (
            "Data unavailable: could not complete "
            + ", ".join(missing)
            + " after retries; no verdict issued."
        ),
        "evidence": [
            f"Missing after retries: {', '.join(missing)}.",
            "The desk does not fabricate a regime call without live data.",
        ],
        "signal_votes": [],
        "what_changed": "No comparison possible without a complete data pull.",
        "skeptic_summary": "Skeptic review skipped: no verdict to challenge.",
        "desk_response": "Retry the briefing once the data source recovers.",
        "watch_items": ["CoinMarketCap keyless API availability."],
        "saved": False,
        "disclaimer": "Research aid only — not financial advice. Verify before acting.",
    }


# --------------------------------------------------------------------------
# The brain
# --------------------------------------------------------------------------

class ScriptedBrain:
    """Deterministic chat-completions brain for RegimeDesk."""

    def __init__(self) -> None:
        self._call_counter = 0
        self.unknown_markers: list[str] = []

    def _next_call_id(self) -> str:
        self._call_counter += 1
        return f"call_{self._call_counter}"

    def respond(self, payload: dict[str, Any]) -> dict[str, Any]:
        messages = payload.get("messages") or []
        text_all = _all_text(messages)
        offered = _tool_names_offered(payload)

        # 1) OpenMinion internal: freshness routing classifier.
        if "freshness-routing classifier" in text_all:
            if SKEPTIC_MARKER in text_all:
                # The skeptic reasons over evidence already in the prompt;
                # it has no tools, so browse_then_answer would strand it.
                return _submit_output(
                    payload,
                    {
                        "intent": "challenge_regime_call",
                        "domain": "crypto_markets",
                        "time_sensitive": False,
                        "needs_live_data": False,
                        "needs_sources": False,
                        "needs_exact_date": False,
                        "answer_mode": "direct_answer",
                        "reason": "The skeptic challenges a draft using evidence "
                        "already supplied in the prompt; no fetching needed.",
                        "confidence": 0.9,
                    },
                )
            return _submit_output(
                payload,
                {
                    "intent": "market_regime_briefing",
                    "domain": "crypto_markets",
                    "time_sensitive": True,
                    "needs_live_data": True,
                    "needs_sources": True,
                    "needs_exact_date": True,
                    "answer_mode": "browse_then_answer",
                    "reason": "Regime verdict depends on current market data; "
                    "the agent's tools fetch it live from CoinMarketCap.",
                    "confidence": 0.95,
                },
            )

        # 2) OpenMinion internal: closure judge.
        if "purpose: judge" in text_all or "ClosureJudgment" in text_all:
            final_answer = self._judge_final_answer(messages)
            return _submit_output(
                payload,
                {
                    "satisfied": True,
                    "reason": "Tool evidence supports the completed workflow.",
                    "next_action": "close",
                    "final_answer": final_answer,
                },
            )

        # 3) Skeptic subagent turn.
        if SKEPTIC_MARKER in text_all:
            verdict = self._extract_verdict(messages)
            note = compose_skeptic_note(verdict)
            return _submit_output(payload, note)

        # 4) Main agent loop (RegimeDesk tools offered).
        if "fetch_global_metrics" in offered:
            return self._main_loop(payload, messages, text_all)

        # 5) Anything else: structured-output calls get an empty submit;
        #    plain calls get a short acknowledgement. Log for diagnostics.
        if "submit_output" in offered:
            self.unknown_markers.append(text_all[:120])
            return _submit_output(payload, {})
        self.unknown_markers.append(text_all[:120])
        return _text_response("Acknowledged.")

    # -- main loop ---------------------------------------------------------

    def _main_loop(
        self,
        payload: dict[str, Any],
        messages: list[dict[str, Any]],
        text_all: str,
    ) -> dict[str, Any]:
        results = _tool_results(messages)
        finalize = FINALIZE_MARKER in text_all

        metrics = _parse_tool_json(results, "fetch_global_metrics")
        breadth = _parse_tool_json(results, "fetch_breadth")
        verdict = _parse_tool_json(results, "classify_regime")
        recall = _parse_tool_json(results, "recall_briefings")
        previous = (recall or {}).get("previous_briefings") or []

        # Retry a failed step at most twice; then compose honestly with the
        # gap stated instead of looping forever.
        max_attempts = 3
        if metrics is None and _tool_attempts(messages, "fetch_global_metrics") < max_attempts:
            return _tool_call_response(
                "fetch_global_metrics", {}, self._next_call_id()
            )
        if breadth is None and _tool_attempts(messages, "fetch_breadth") < max_attempts:
            return _tool_call_response(
                "fetch_breadth", {"limit": 100}, self._next_call_id()
            )
        if (
            verdict is None
            and metrics is not None
            and breadth is not None
            and _tool_attempts(messages, "classify_regime") < max_attempts
        ):
            return _tool_call_response(
                "classify_regime",
                {
                    "global_metrics_json": _unwrap_tool_result(
                        results["fetch_global_metrics"]
                    ),
                    "breadth_json": _unwrap_tool_result(results["fetch_breadth"]),
                },
                self._next_call_id(),
            )
        if recall is None and _tool_attempts(messages, "recall_briefings") < max_attempts:
            return _tool_call_response(
                "recall_briefings", {"limit": 3}, self._next_call_id()
            )
        if metrics is None or breadth is None or verdict is None:
            return _text_response(
                json.dumps(
                    _data_unavailable_briefing(metrics, breadth, verdict)
                )
            )

        if not finalize:
            # Draft phase: emit the typed draft (skeptic fields pending).
            draft = compose_briefing(
                metrics, breadth, verdict, previous, skeptic=None, saved=False
            )
            return _text_response(json.dumps(draft))

        # Finalize phase: skeptic note rides in the user message.
        skeptic = self._extract_skeptic(text_all)
        saved_result = _parse_tool_json(results, "save_briefing")
        save_attempted = "save_briefing" in results or self._save_was_called(messages)
        if saved_result and saved_result.get("saved"):
            final = compose_briefing(
                metrics, breadth, verdict, previous, skeptic=skeptic, saved=True
            )
            return _text_response(json.dumps(final))
        if save_attempted:
            # Save was denied or failed: report honestly, do not retry blindly.
            final = compose_briefing(
                metrics, breadth, verdict, previous, skeptic=skeptic, saved=False
            )
            final["what_changed"] = (
                final["what_changed"]
                + " Note: saving was not approved/completed, so this briefing "
                "was not persisted."
            )
            return _text_response(json.dumps(final))

        final = compose_briefing(
            metrics, breadth, verdict, previous, skeptic=skeptic, saved=True
        )
        return _tool_call_response(
            "save_briefing",
            {"briefing_json": json.dumps(final)},
            self._next_call_id(),
        )

    def _save_was_called(self, messages: list[dict[str, Any]]) -> bool:
        for message in messages:
            if message.get("role") != "assistant":
                continue
            for call in message.get("tool_calls") or []:
                if (call.get("function") or {}).get("name") == "save_briefing":
                    return True
        return False

    # -- extraction helpers --------------------------------------------------

    def _extract_verdict(self, messages: list[dict[str, Any]]) -> dict[str, Any]:
        """Recover the verdict (regime + votes) from the skeptic prompt.

        The prompt carries the draft briefing JSON, whose ``signal_votes``
        entries look like ``btc_dominance=55.26% (risk-off)``.
        """
        import re

        text_all = _all_text(messages)
        draft: dict[str, Any] | None = None
        start = text_all.find('"signal_votes"')
        if start >= 0:
            brace = text_all.rfind("{", 0, start)
            if brace >= 0:
                try:
                    parsed, _ = json.JSONDecoder().raw_decode(text_all[brace:])
                    if isinstance(parsed, dict):
                        draft = parsed
                except json.JSONDecodeError:
                    draft = None
        if draft is not None:
            votes = []
            pattern = re.compile(
                r"^([\w]+)=(-?[\d.]+)%?\s*\(([\w-]+)\)(?:\s+—\s+(.*))?$"
            )
            for entry in draft.get("signal_votes") or []:
                match = pattern.match(str(entry).strip())
                if match:
                    votes.append(
                        {
                            "signal": match.group(1),
                            "value": float(match.group(2)),
                            "unit": "%",
                            "vote": match.group(3).replace("-", "_"),
                            "reading": match.group(4) or "",
                        }
                    )
            return {"regime": draft.get("regime") or "Neutral", "votes": votes}
        results = _tool_results(messages)
        verdict = _parse_tool_json(results, "classify_regime")
        return verdict or {"regime": "Neutral", "votes": []}

    def _extract_skeptic(self, text_all: str) -> dict[str, Any]:
        """Recover the skeptic note embedded after FINALIZE_MARKER.

        The runtime repeats the user prompt in several forms: verbatim in
        the user message, and JSON-escaped inside its CURRENT TASK
        envelope. The escaped copy appears first in the concatenated text
        and does not parse as JSON, so try every marker occurrence and
        also an unescaped variant before giving up.
        """
        decoder = json.JSONDecoder()
        starts = []
        at = text_all.find(FINALIZE_MARKER)
        while at >= 0:
            starts.append(at)
            at = text_all.find(FINALIZE_MARKER, at + 1)
        if not starts:
            starts = [0]
        for start in starts:
            segment = text_all[start:]
            brace = segment.find("{")
            if brace < 0:
                continue
            candidate = segment[brace:]
            for text in (candidate, candidate.replace('\\"', '"')):
                try:
                    parsed, _ = decoder.raw_decode(text)
                except json.JSONDecodeError:
                    continue
                if isinstance(parsed, dict) and "counter_case" in parsed:
                    return parsed
        return {"unavailable": True}

    def _judge_final_answer(self, messages: list[dict[str, Any]]) -> str:
        results = _tool_results(messages)
        verdict = _parse_tool_json(results, "classify_regime")
        if verdict:
            return str(verdict.get("summary") or "Regime briefing complete.")
        return "Task complete."


# --------------------------------------------------------------------------
# HTTP server (OpenAI-compatible surface)
# --------------------------------------------------------------------------

def _completion_payload(model: str, message: dict[str, Any]) -> dict[str, Any]:
    finish = "tool_calls" if message.get("tool_calls") else "stop"
    return {
        "id": "chatcmpl-regimedesk-scripted",
        "object": "chat.completion",
        "model": model,
        "choices": [{"index": 0, "message": message, "finish_reason": finish}],
        "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }


def _stream_chunks(model: str, message: dict[str, Any]) -> list[dict[str, Any]]:
    base = {"id": "chatcmpl-regimedesk-scripted", "object": "chat.completion.chunk", "model": model}
    chunks: list[dict[str, Any]] = []
    tool_calls = message.get("tool_calls") or []
    if tool_calls:
        for index, call in enumerate(tool_calls):
            chunks.append(
                {
                    **base,
                    "choices": [
                        {
                            "index": 0,
                            "delta": {
                                "role": "assistant",
                                "tool_calls": [
                                    {
                                        "index": index,
                                        "id": call.get("id"),
                                        "type": "function",
                                        "function": {
                                            "name": (call.get("function") or {}).get("name"),
                                            "arguments": (call.get("function") or {}).get(
                                                "arguments", ""
                                            ),
                                        },
                                    }
                                ],
                            },
                            "finish_reason": None,
                        }
                    ],
                }
            )
        chunks.append(
            {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}]}
        )
        return chunks
    text = str(message.get("content") or "")
    step = 120
    for start in range(0, max(len(text), 1), step):
        chunks.append(
            {
                **base,
                "choices": [
                    {
                        "index": 0,
                        "delta": {"role": "assistant", "content": text[start : start + step]},
                        "finish_reason": None,
                    }
                ],
            }
        )
    chunks.append(
        {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}
    )
    return chunks


class _Handler(BaseHTTPRequestHandler):
    brain: ScriptedBrain = ScriptedBrain()

    def log_message(self, *args: Any) -> None:  # keep test output clean
        pass

    def do_GET(self) -> None:  # noqa: N802 (http.server API)
        if self.path.rstrip("/").endswith("/models"):
            body = json.dumps(
                {"object": "list", "data": [{"id": MODEL_NAME, "object": "model"}]}
            ).encode()
            self._send(200, body, "application/json")
            return
        self._send(404, b'{"error":"not found"}', "application/json")

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._send(400, b'{"error":"bad json"}', "application/json")
            return
        model = str(payload.get("model") or MODEL_NAME)
        message = self.brain.respond(payload)
        debug_log = os.environ.get("REGIMEDESK_DEBUG_LOG")
        if debug_log:
            with open(debug_log, "a", encoding="utf-8") as handle:
                handle.write(
                    json.dumps({"request": payload, "response": message}) + "\n"
                )
        if payload.get("stream"):
            lines = [
                f"data: {json.dumps(chunk)}\n\n" for chunk in _stream_chunks(model, message)
            ]
            lines.append("data: [DONE]\n\n")
            self._send(200, "".join(lines).encode(), "text/event-stream")
            return
        self._send(200, json.dumps(_completion_payload(model, message)).encode(), "application/json")

    def _send(self, code: int, body: bytes, content_type: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def start_server(port: int = 0) -> tuple[ThreadingHTTPServer, int]:
    """Start the scripted endpoint on 127.0.0.1; returns (server, port)."""
    server = ThreadingHTTPServer(("127.0.0.1", port), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, int(server.server_address[1])
