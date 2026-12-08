# Building blocks tested

Everything below was exercised while building `cassette` and the `opsbrief` agent on
**openminion 0.1.25**, Python 3.12, a local **Qwen3-0.6B (Q5_K_M)** behind Ollama 0.40.21 on a
4-core / 3.8 GB CPU-only machine. Cassettes for every claim are under `runs/`.

| # | Building block | How this project uses it | Result |
|---|---|---|---|
| 1 | `Agent(...)` facade | `agent/opsbrief.py` — instructions, four tools, approval callback, typed output | works; one full turn costs 8 model calls |
| 2 | `@tool(min_scope="READ_ONLY", idempotent=True)` | `get_alert`, `read_logs`, `get_runbook` | executed without confirmation, as documented |
| 3 | `@tool(dangerous=True)` | `page_oncall` | routed to the turn's `approval_callback`, which received `(action, payload, reason)` |
| 4 | Typed output (`output_type=BaseModel`) | `Briefing` (alert_id, cause, first_action, severity, needs_human) | works, but see finding 2 — the final-answer phase and the structured-output contract disagree |
| 5 | Fallback tool-call strategy | Ollama provider with `tool_call_strategy: "fallback"` | works with a 0.6B model; see finding 4 for the envelope format |
| 6 | Sessions / threads | one session per run; cassette records the session's whole turn | works; session ids appear in prompts (finding 3) |
| 7 | Action policy + approvals | `default_action: require_confirm`, read-only bypass | works; a dangerous tool reached the callback and was approved by the harness |
| 8 | Runtime prompt injection | system prompts carry runtime grounding, active state, ids and clocks | works for the agent, hostile to reproducibility (finding 3) |
| 9 | Provider configuration | per-run `agents.json` with `providers.ollama.base_url` pointed at the proxy | works; a base_url swap is enough to intercept everything |
| 10 | Errors and diagnostics | `TurnTimeoutError`, `AgentOutputValidationError`, `ProviderError` | all three surfaced with useful text (findings 1, 2, 4) |

## What worked cleanly

* Tool registration from decorated functions, including strict argument validation — the model's
  arguments arrived typed (`alert_id="A-1042"`).
* Read-only tools ran without prompting while `page_oncall` stopped at the approval callback; the
  classification from `min_scope` / `dangerous` matches the documented behaviour exactly.
* A `base_url` override in the provider config was enough to put a proxy in front of the runtime;
  no monkey-patching, no SDK changes.
* The gateway is resilient: a 409 from the proxy surfaced as `PROVIDER_ERROR` with the proxy's
  message intact, and the run failed instead of silently continuing.
* `openminion run` produced the same final answer twice on the same cassette, byte for byte
  (`output_sha256` in `runs/demo/meta.json` and `runs/demo-replay/meta.json`).

## What did not

### F1 — the default 90 s turn timeout is too short for a local model

`Agent.run()` times out at 90 s when no `timeout_seconds` is given. The same agent turn on a
0.6B CPU model took **100.5 s** with an explicit 250 s budget (`runs/triage-c/meta.json`) and
**exceeded 250 s** on a second attempt. A builder following the quickstart on a laptop without a
GPU hits `TurnTimeoutError` before they see any output, and the message does not suggest a
timeout parameter.

Evidence: `runs/triage-a/stdout.txt` (timeout at 90 s), `runs/triage-c/meta.json` (100.5 s).

### F2 — the final-answer phase contradicts structured output

With `output_type=Briefing`, the runtime's final phase instructs: *"Return only a concise
user-facing final_answer … Do not emit tool JSON, internal reasoning, or null."* The structured
output contract asked for the opposite (a JSON object matching the schema). The model obeyed the
later instruction, returned prose, and `Agent._coerce_output` raised:

```
AgentOutputValidationError: Reply did not validate against Briefing:
  Invalid JSON: expected value at line 1 column 1 [input_value='openminion: The service …']
```

Restating the exact JSON shape in the agent instructions made it pass, but the two system
prompts should not be fighting over the same reply.

### F3 — prompts are not reproducible; record/replay needs masking

Every request carries `run_id`, `request_id`, `capture_event_id` (64-hex), `current_datetime`
with microseconds, and an `Active state` blob that changes as the session advances. Two
identical runs therefore produce *different* prompts, and a cassette keyed on the raw request
misses 100% of the time — measured 12 misses for a 3-request run (`runs/ask-a-replay` before
masking). `cassette` masks ids, hashes and clocks and compares the conversation + tool surface
instead; after that the same replay has **0 misses** and an identical output hash.

This is the single most useful finding of the project: any record/replay, snapshot test or
prompt-cache feature built on OpenMinion 0.1.25 has to solve it first.

### F4 — the fallback tool strategy can concatenate envelopes

With `tool_call_strategy: "fallback"`, one reply contained two tool calls as two JSON documents
in a single string:

```
{"tool_calls":[{"name":"get_alert","arguments":{"alert_id":"A-1042"}}]}

{"tool_calls":[{"name":"read_logs","arguments":{"service":"checkout-api"}}]}
```

The runtime handled it, but any tool that inspects or scores model output must scan for several
JSON documents rather than `json.loads` the content. `cassette inspect` does exactly that
(`cassette/cli.py::_calls`).

### F5 — duplicate identical requests inside one turn

`runs/triage-c` contains the same request twice (entries 3 and 4, identical keys) because the
runtime asked the model for the briefing, then asked again. A replay keyed by *content* would
have to serve the second answer twice; an order-based replay just works. Worth knowing for
anyone building prompt caches.

### F6 — parallel model slots vs 4 GB of RAM

Setting `OLLAMA_NUM_PARALLEL=3` on a 3.8 GB box made Ollama answer HTTP 500 mid-turn, which the
gateway reported as `PROVIDER_ERROR` (a clean failure, no hang). One slot is the safe default
for small machines. Environment-level, but it explained two of the "timeouts" seen during the
build.
