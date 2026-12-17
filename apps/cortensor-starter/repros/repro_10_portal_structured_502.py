"""Repro: Portal answers OpenMinion's forced `submit_output` call with HTTP 502, which
OpenMinion's structured-output retry never sees, so the closure judge voids the turn.

OpenMinion asks for every structured answer (closure judge, freshness classifier, fact
extraction) with one forced tool: `tools=[submit_output]`, `tool_choice` naming it, and the
schema as its parameters. On Dec 15 2026 (OpenMinion 0.1.26, Portal model `oss-20b`), two
`starter explain --profile portal` runs both read #603 with a working tool call, then:

- the closure judge got `HTTP 502: Model tool arguments do not match the advertised schema.`
  (89 s and 149 s after it started), and the run returned only "[act] closure judgment
  unavailable; turn marked unverified and stopped";
- the freshness classifier got the same 502, and fact extraction got
  `HTTP 502: Model response did not contain the required tool call.`

Neither message is in OpenMinion's code: they are Portal's. A 5xx is a provider error, so
`call_structured` raises at once (modules/brain/adapters/llm/runtime.py) and
`call_structured_with_retry` never reaches its retry ladder of simpler schemas, which only
runs on an answer it can parse and reject.

This sends the judge's real tool list (built by OpenMinion itself) to Portal with a short
judge-style conversation, a few times, and reports each answer. It calls Portal and needs a
key: CORTENSOR_API_KEY, for example from `.env` (free keys at portal.cortensor.network).

Run: uv run --env-file .env python repros/repro_10_portal_structured_502.py [tries] [model ...]
(default: 3 tries on oss-20b). Exit 0: at least one 502 with Portal's schema message
(reproduced). Exit 1: none. Exit 2: no key.
"""

from __future__ import annotations

import json
import os
import sys
import time

import httpx
from openminion.modules.brain.adapters.llm.request import _TOOL_SCHEMA_SERVICE
from openminion.modules.brain.schemas.closure import ClosureJudgment

PORTAL = "https://api.cortensor.app/v1/chat/completions"
TRIES = int(sys.argv[1]) if len(sys.argv) > 1 else 3
MODELS = sys.argv[2:] or ["oss-20b"]

key = os.environ.get("CORTENSOR_API_KEY", "").strip()
if not key:
    print("CORTENSOR_API_KEY is not set; get a free key at https://portal.cortensor.network")
    sys.exit(2)

bundle = _TOOL_SCHEMA_SERVICE.get_tools_for_purpose(
    purpose="judge",
    query="",
    caller_context="llm_request",
    execution_tools=[],
    structured_schema=ClosureJudgment,
    prompt_schemas_enabled=False,
)
tools = [{"type": "function", "function": dict(item)} for item in bundle.system_tools]
messages = [
    {
        "role": "system",
        "content": "You are the closure judge for one agent turn. Decide whether the user's task is "
        "complete, then call submit_output with your verdict.",
    },
    {
        "role": "user",
        "content": "Task: explain this error using OpenMinion's issue tracker, in six labeled lines.\n"
        "Error: ValueError: Session 'cli-run' belongs to target 'api-user', not 'cli-user'\n\n"
        "Action taken: read_issue(603) returned issue #603, which quotes this error.\n\n"
        "Candidate final answer:\nKnown: yes\nIssue: #603\nConfidence: high\n"
        "Summary: In-process runs fail after a daemon-routed turn took ownership of the session.\n"
        "Workaround: openminion run --session <new-id>\n"
        "Next step: Start a new session id and follow #603 for the fix.",
    },
]
print(f"OpenMinion's judge tool: {tools[0]['function']['name']}, schema {len(json.dumps(tools[0]['function']['parameters']))} chars")
reproduced = 0
with httpx.Client(timeout=480.0) as client:  # OpenMinion's Portal timeout
    for model in MODELS:
        body = {
            "model": model,
            "messages": messages,
            "tools": tools,
            "tool_choice": {"type": "function", "function": {"name": "submit_output"}},
            "max_tokens": 1200,  # the judge's own cap
            "temperature": 0,
        }
        rejected = 0
        for attempt in range(1, TRIES + 1):
            started = time.monotonic()
            try:
                resp = client.post(PORTAL, json=body, headers={"Authorization": f"Bearer {key}"})
            except httpx.HTTPError as exc:
                print(f"{model} try {attempt}: {type(exc).__name__} after {time.monotonic() - started:.0f} s")
                continue
            seconds = time.monotonic() - started
            rid = resp.headers.get("x-request-id", "") or "-"
            if resp.status_code != 200:
                text = resp.text[:300].replace("\n", " ")
                rejected += resp.status_code == 502 and "advertised schema" in text
                print(f"{model} try {attempt}: HTTP {resp.status_code} after {seconds:.0f} s (request {rid}): {text}")
                continue
            calls = ((resp.json().get("choices") or [{}])[0].get("message") or {}).get("tool_calls") or []
            args = calls[0]["function"]["arguments"] if calls else ""
            try:
                ClosureJudgment.model_validate(json.loads(args) if isinstance(args, str) else args)
                verdict = "valid ClosureJudgment"
            except Exception as exc:  # noqa: BLE001 - report any parse or validation failure
                verdict = f"not a valid ClosureJudgment ({type(exc).__name__})"
            print(f"{model} try {attempt}: HTTP 200 after {seconds:.0f} s (request {rid}): {len(calls)} tool call(s), {verdict}")
        print(f"{model}: {rejected} of {TRIES} tries got Portal's 502 schema rejection\n")
        reproduced += rejected

sys.exit(0 if reproduced else 1)
