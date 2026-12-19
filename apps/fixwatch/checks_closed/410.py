"""#410 Id-less tool calls reuse call_1 across model steps and fail the turn with an idempotency conflict.

Bug signal: two provider responses in one turn whose tool calls have no id both get "call_1", so the
tool transcript event ids collide.
Fixed: ids are unique across responses (call_<batch>_<n>) while still unique inside one batch.
Fix PR: #411 (merged 2026-10-26; client_call.llm_response_kwargs batch uuid).
Source: written from fix PR 411 tests/llm/test_tool_transcript_continuity_characterization.py.
"""
import os
import sys
import traceback

# An unexpected crash must not read as exit 1 (BUG): report it as "could not run".
sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))

from types import SimpleNamespace

from openminion.modules.llm.client_call import llm_response_kwargs
from openminion.modules.llm.providers.contracts import ProviderResponse
from openminion.modules.tool.contracts import ProviderToolCall


def ids(*names):
    payload = llm_response_kwargs(
        resp=ProviderResponse(text="", model="m", tool_calls=[
            ProviderToolCall(id="", name=n, arguments={"path": "a"}) for n in names]),
        req=SimpleNamespace(model="m"), client_name="adapter-neutral", structured_fields={}, trace_context={})
    return [c.id for c in payload["tool_calls"]]


step1 = ids("file.read", "file.read")
step2 = ids("file.list")
if len(set(step1)) != 2:
    print(f"control failed: ids not unique inside one batch: {step1}")
    sys.exit(3)
if set(step1) & set(step2):
    print(f"BUG: id-less calls in two model steps share ids: step1={step1} step2={step2}")
    sys.exit(1)
print(f"FIXED: step1={step1} step2={step2}")
sys.exit(0)
