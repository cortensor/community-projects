"""Repro: every string in a tool result is cut at 1,200 characters before the model sees it.

`_compact_tool_message_value` (modules/brain/loop/tools/messages.py) cuts each string field
at TOOL_MESSAGE_STRING_LIMIT = 1,200 characters, keeps 16 items of any list or mapping
(TOOL_MESSAGE_SEQUENCE_LIMIT) and stops at depth 8. The limits are constants, and neither
the @tool docstring nor any file shipped in the 0.1.26 wheel mentions them.

How we hit it (Dec 14 2026, OpenMinion 0.1.26, llama3.1:8b): our read_issue tool returned an
issue body of 1,800 characters. openminion#603's results table starts after the cut, so the
model never saw it and twice suggested `--reset-session`, the row that table shows failing.

Run: uv run python repros/repro_8_tool_result_cut.py   (exit 0 means it reproduced)
"""

from __future__ import annotations

from openminion.modules.brain.constants import (
    TOOL_MESSAGE_DEPTH_LIMIT,
    TOOL_MESSAGE_SEQUENCE_LIMIT,
    TOOL_MESSAGE_STRING_LIMIT,
)
from openminion.modules.brain.loop.tools.messages import _compact_tool_message_value

body = "intro " * 200 + "| `run --session <new-id>` | rc=0 |"  # the useful row sits at the end
stats: dict = {"count": 0, "fields": []}  # the shape the runtime passes in
shown = _compact_tool_message_value({"title": "an issue", "body": body}, stats=stats)
print(f"limits: string {TOOL_MESSAGE_STRING_LIMIT}, items {TOOL_MESSAGE_SEQUENCE_LIMIT}, depth {TOOL_MESSAGE_DEPTH_LIMIT}")
print(f"body returned by the tool: {len(body):,} chars; body the model sees: {len(shown['body']):,} chars")
print("model's copy ends with:", repr(shown["body"][-40:]))
print("truncation record:", stats)

if "rc=0" not in shown["body"] and shown["body"].endswith("...[truncated]"):
    print("REPRODUCED: the end of a long string field never reaches the model.")
    raise SystemExit(0)
print("Not reproduced.")
raise SystemExit(1)
