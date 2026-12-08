"""Show exactly what OpenMinion sends to Ollama for one Agent turn.

Used to reproduce the findings in WHAT_WE_LEARNED.md. It wraps the Ollama
adapter's HTTP call, runs one tiny turn, and prints per-call facts:
model, think flag, options, tool count, message count and prompt size.

    python tools/probe_ollama_payload.py --model qwen3-4b-cpu
"""

from __future__ import annotations

import argparse
import json
import time

from openminion import Agent, tool
from openminion.modules.llm.providers.ollama import adapter

CALLS: list[dict] = []
_original_post = adapter._http_json_post


def _recording_post(*, url, payload, **kwargs):
    started = time.perf_counter()
    response = _original_post(url=url, payload=payload, **kwargs)
    message = (response or {}).get("message") or {}
    CALLS.append({
        "model": payload.get("model"),
        "think_sent": payload.get("think", "<not sent>"),
        "options": payload.get("options"),
        "tools": len(payload.get("tools") or []),
        "format": "schema" if isinstance(payload.get("format"), dict) else payload.get("format"),
        "messages": len(payload.get("messages") or []),
        "prompt_chars": sum(len(str(m.get("content", ""))) for m in payload.get("messages") or []),
        "prompt_eval_count": response.get("prompt_eval_count"),
        "eval_count": response.get("eval_count"),
        "thinking_chars": len(str(message.get("thinking") or "")),
        "timeout_seconds": kwargs.get("timeout_seconds"),
        "seconds": round(time.perf_counter() - started, 1),
    })
    return response


adapter._http_json_post = _recording_post


@tool(min_scope="READ_ONLY", idempotent=True)
def today_note() -> str:
    """Return a short note."""

    return "The library closes at 6 PM today."


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--agent", default=None)
    parser.add_argument("--model", default=None)
    parser.add_argument("--timeout", type=float, default=600)
    args = parser.parse_args()
    started = time.perf_counter()
    with Agent(agent_id=args.agent, model=args.model, tools=[today_note],
               forced_tools=["today_note"], session_id="probe-ollama-payload",
               instructions="Call today_note, then answer in one sentence.") as agent:
        result = agent.run("When does the library close?", timeout_seconds=args.timeout)
    meta = result.metadata or {}
    print(json.dumps({
        "answer": result.text,
        "turn_seconds": round(time.perf_counter() - started, 1),
        "llm_calls_count": meta.get("llm_calls_count"),
        "llm_call_counts_by_purpose": meta.get("llm_call_counts_by_purpose"),
        "tool_calls_count": meta.get("tool_calls_count"),
        "memory_capture_state": meta.get("memory_capture_state"),
        "ollama_calls": CALLS,
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
