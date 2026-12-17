"""Repro: the bridge's JSON decoding (openminion#1087) also reaches ordinary tools.

A model that writes a `str` argument as JSON text, such as a bug-report body
'{"Summary": "...", "Actual": "..."}', gets it decoded into a dict by
`_decode_bridge_json_like` (every provider except Cortensor Portal). The tool's own
argument model then rejects the dict, because the parameter is `str`.

What we saw on Dec 14 2026 (OpenMinion 0.1.26, Ollama, llama3.1:8b): our draft tool
saved a body that was a printed Python dict, "{'Summary': ..., 'Actual': ...}". This
script shows the two steps we can reproduce without a model; we did not find which layer
turned the rejected dict back into a string.

Run: uv run python repros/repro_9_tool_string_arg_decoded.py   (exit 0 means it reproduced)
"""

from __future__ import annotations

from openminion import tool
from openminion.modules.llm.providers.bridge import _decode_bridge_json_like


@tool(min_scope="READ_ONLY")
def save_report_draft(title: str = "", body: str = "") -> str:
    """Save a bug report draft."""
    return "saved"


sent = {"title": "Startup fails", "body": '{"Summary": "Startup fails.", "Actual": "RuntimeError"}'}
decoded = _decode_bridge_json_like(dict(sent))
print("body as the model wrote it:", type(sent["body"]).__name__)
print("body after the bridge:     ", type(decoded["body"]).__name__, decoded["body"])
try:
    save_report_draft.tool_args_model.model_validate(decoded)
    validation = "accepted"
except Exception as exc:  # noqa: BLE001 - the error is the evidence
    validation = f"{type(exc).__name__}: {str(exc).splitlines()[0]}"
print("tool argument check:", validation)

if isinstance(decoded["body"], dict) and validation != "accepted":
    print("REPRODUCED: a string argument that looks like JSON arrives as a dict, which the tool rejects.")
    raise SystemExit(0)
print("Not reproduced.")
raise SystemExit(1)
