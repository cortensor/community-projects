"""Repro: on every provider except Cortensor Portal, an agent that answers in JSON can lose
its whole turn to "closure judgment unavailable".

The closure judge returns its verdict through the `submit_output` tool. The provider bridge
decodes every JSON-looking string inside tool arguments (`_decode_bridge_json_like`), so a
`final_answer` such as '{"known": true}' arrives as a dict, and the closure gate rejects it
("judge.final_answer must be string|null"). Only Portal keeps the arguments as sent
(`_preserve_provider_tool_arguments = is_cortensor_portal`).

Known upstream: openminion#1087 (bridge decoding) and #1050 (the OpenRouter case).
We hit it on Ollama with llama3.1:8b on Dec 14 2026: 8 model calls and 83.7 s, then no answer.

Run: uv run python repros/repro_6_json_final_answer.py   (exit 0 means it reproduced)
"""

from __future__ import annotations

from openminion.modules.brain.execution.runtime.closure.evaluator import _normalize_closure_judgment
from openminion.modules.llm.providers.bridge import _normalize_bridge_submit_output_arguments

judge_call = {
    "satisfied": True,
    "reason": "The agent read #603 and it matches.",
    "next_action": "close",
    "final_answer": '{"known": true, "issue": 603, "confidence": "high"}',
}

decoded = _normalize_bridge_submit_output_arguments("submit_output", dict(judge_call))
print("final_answer sent as:   ", type(judge_call["final_answer"]).__name__)
print("final_answer after bridge:", type(decoded["final_answer"]).__name__)
try:
    _normalize_closure_judgment(decoded)
except TypeError as exc:
    print("closure gate:", exc)
    print("REPRODUCED: a JSON final answer voids the closure verdict.")
    raise SystemExit(0)

print("Not reproduced: the closure gate accepted the decoded verdict.")
raise SystemExit(1)
