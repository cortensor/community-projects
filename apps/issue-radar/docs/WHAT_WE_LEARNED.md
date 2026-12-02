# What we learned

Actionable feedback from building **Issue Radar**, a two-tool maintainer agent, on
OpenMinion `0.1.22` (2026-12-02). Every item has a reproduction we ran ourselves
and an evidence file. Items marked **new** were not in the upstream issue tracker
when we checked; known ones are cross-referenced.

Environment: Python 3.12, `openminion==0.1.22`, OpenAI-compatible provider
(Pollinations free tier) behind a 45 s throttle proxy, Linux x86_64. Every probe
was re-run on `0.1.24` on 2026-12-02 with identical verdicts; the fixes suggested
below are still absent at that release.

---

## 1. `task_update` is both required and forbidden — the highest-impact rough edge (**new**)

**What happens.** At the first turn of a session the runtime injects a
`task_update` property into every model-facing tool schema and tells the model
(via a system message) to include it in the entry tool call. But `@tool` builds
its arguments model with `extra="forbid"`, so a call that follows the instruction
fails validation and the tool never runs. The turn either loops (the model
retries) or ends with an ungrounded answer.

Worse, the runtime validates `task_update` **before** the tool runs: a value whose
`user_quote` does not match the latest user message makes the turn answer
*“I could not safely update the task conditions…”* and the tool never executes. The
model has no way to know which quote the validator wants, so this is a silent
failure with a correct-looking tool call (probe P10).

Declaring `task_update` yourself does not help: the runtime refuses the whole
request with

> `The selected tool uses the reserved entry argument task_update. Its schema must be adjusted before this request can run safely.`

**Evidence.**
- `probes/run_probes.py` → P07: `model_validate` rejects a payload that contains
  `task_update` (`extra_forbidden`), and P10: omitted → stored, valid → stored,
  invalid → discarded.
- `evidence/requests/req-002.json`: a real act request where the model called
  `record_triage` with a correct decision **plus** `task_update`; the tool never
  stored anything.
- `evidence/requests/req-002.resp.json`: the refusal above, produced by the guard
  in `modules/brain/loop/context/task_entry.py`.

**Why it matters.** Every custom `@tool` is exposed to this at the entry turn. A
builder who follows the system instructions literally cannot call their own tool.

**Suggested fix (small, local).** Strip runtime control keys before validating
arguments, e.g. in `openminion/tools/decorator.py::_handler`:

```python
RESERVED = {"task_update", "task_id"}
payload = {k: v for k, v in mapping.items() if k not in RESERVED}
validated = validate_args(payload)
```

or do the same in `brain/tools/executor/arguments.py::sanitize_tool_command_args`,
which already strips unknown keys for command-style calls but is not on the native
tool-call path. A unit test that feeds `{**valid_args, "task_update": {...}}` to a
decorated tool would lock it in. A patch is prepared in
`docs/PATCH_PROPOSAL.md`.

**Workaround used here.** Two layers: the prompt tells the model not to send
`task_update` at all (omitting it is valid), and `sdk_tools.permissive_tool` strips
it before validation if it appears anyway. The batch itself is one
`submit_triage(decisions=[...])` call, and the workflow treats the tool result — not
the model text — as the source of truth, so a discarded call is visible as a
fallback in the report.

---

## 2. `forced_tools` also shortlists the toolset (**new nuance on #909**)

**What happens.** `forced_tools=["alpha_tool"]` sends a request whose `tools`
array contains **only** `alpha_tool`; the six other registered tools disappear.
The model then cannot look anything up after the forced call, which reads like
"the model ignored the tools".

**Evidence.** Probe P08 (`evidence/probes/probes.json`):
`tools per call: [['alpha_tool'], ['submit_output'], ...]` for an Agent built with
`tools=[alpha, beta], forced_tools=["alpha_tool"]`.

**Suggested fix.** Either document it as a shortlist API
(`tool_choice=required, tools=[...]`), or keep the full toolset and use the
provider's `tool_choice` to force the first call. A warning when
`forced_tools` is a strict subset of `tools` would already prevent the confusion.

---

## 3. A missing `default_channel` fails the turn even in `warn` mode (known #874, still present)

`Agent.run()` with a config whose profile has no `default_channel` raises
`RuntimeError: inbound authenticity denied (reason=invalid_channel, mode=warn)`
**before** any model call. The mode says warn; the code denies. The Python SDK
quickstart does not mention `default_channel`, so a copy-paste config cannot run.

**Evidence.** Probe P02. **Fix:** treat `invalid_channel` as a warning under
`mode=warn`, or default SDK-originated turns to the `console` channel.

---

## 4. A rejected turn poisons the session id for later reuse (**new**)

**What happens.** After the failure in #3, the session row is already persisted
with `channel=''`. Fixing the config and reusing the same `session_id` raises:

> `ValueError: Session 'poisoned-session' belongs to channel '', not 'console'`

The operator must invent a new session id, silently losing the continuity that
sessions exist to provide.

**Evidence.** Probe P03 (`evidence/probes/probes.json`). **Fix:** resolve the
channel before persisting the session, or allow an explicit channel migration when
the stored channel is empty.

---

## 5. `output_type` is enforced but never described to the model (known #853)

`Agent(output_type=TriageSummary)` validates the final text, but neither the
request nor the system prompt contains the schema (probe P09: the field names do
not appear in any message). The model has to guess the JSON shape, so the first
attempt usually fails `AgentOutputValidationError` — and the exception arrives
*after* the tool work is done.

There is a second failure mode once the model *does* answer with JSON: the console
channel prefixes the final text with `<agent-id>: ` (known #567), so
`AgentOutputValidationError` reports `Invalid JSON … input_value='default: {...}'`.
The duplicate auditor hit exactly this (`evidence/requests/req-00*.resp.json`).

**Fix:** append the model's JSON schema (or a compact field list) to the request,
set `response_format={"type": "json_schema"}` where supported, and strip the agent
prefix before parsing. **Workaround here:** the product delivers typed data through
a tool whose arguments are Pydantic models (validated at the tool boundary) and
parses free-text verdicts with `agents.parse_structured_reply`, which strips the
prefix and any `task_update` key.

---

## 6. Provider limits are surfaced as opaque `ProviderError` with no backoff (**improvement**)

A free-tier 402 ("1 reply / 45 s") and a 413 ("16,000 characters") both arrive as
`ProviderError` with the whole upstream sentence in `message` and no retry hint.
For a builder on a free tier the difference between "retry in 32 s" and "shrink
the prompt" matters, but `code` is `PROVIDER_ERROR` in both cases.

**Suggested fix:** map HTTP 429/402 to `RATE_LIMITED` with `details.retry_after`,
map 413 to `CONTEXT_TOO_LARGE` with the limit, and document that
`provider_retry_max_attempts` does not retry either. **What we built:** a 120-line
OpenAI-compatible proxy (`tools/pollinations_proxy.py`) that serialises calls,
caches identical requests, and logs every upstream call — enough to make a real
run reproducible on a free tier.

---

## 7. The tool schema is paid for twice

The runtime copies every tool schema into the system prompt (`[TOOL SCHEMAS]`)
**and** sends the native `tools` array. Measured on the same prompt:

| tools in Agent | request size (chars) |
|---|---|
| 7 | 25,303 |
| 3 | 15,218 |
| 2 | 14,665 |
| 1 | 13,054 |

On a 16k-character provider this makes a 3-tool agent impossible even though the
native schemas alone would fit. **Fix:** for OpenAI-compatible providers, prefer
the native `tools` array and skip the duplicated text block (or make it opt-in).

---

## 8. A trivial one-tool turn costs six model calls

`Agent.run("…", forced_tools=[…])` on 0.1.22 reports `llm_calls=6` for one tool
call: entry, act, a freshness classifier, a closure judge, a reflect pass, and a
fact-extraction call (`run stats`: `{"llm_calls": 6, "tool_calls": 1,
"input_tokens": 12092}`). On a 45 s-per-call free tier that is a 4.5-minute turn.

This is the difference between an interactive assistant and a batch agent. A
`lean` profile (skip freshness/judge/reflect when `output_type` is set and all
tools are deterministic) would cut cost by ~3× without changing correctness.

---

## 9. Smaller findings

| Finding | Evidence | Suggested fix |
|---|---|---|
| Two different `@tool` functions may share one name in a single Agent and silently shadow each other (known #918) | P04 | fail at `Agent.__init__` and list both functions |
| `forced_tools` accepts a name that is not registered (P05) | P05 | validate against the run-scoped registry at construction |
| Nested Pydantic models survive `@tool`, but only through `$defs` | P06 | document the required conversion for GBNF/flat-schema providers |
| The memory capsule is capped at 1,600 characters and truncates quietly | request metadata `memory_envelope_limit_chars=1600` | expose the cap in config and log truncation to the run record |
| `runtime_posture()` / `capability_report()` are useful but undocumented | P01 | publish their schemas; we diff them in CI |

---

## What we would change in the SDK if we had one week

1. Make the tool-call argument path tolerant of runtime control keys (item 1) —
   it is a two-line fix with an outsized effect on every builder.
2. A `lean` run profile (item 8) and honest provider error codes (item 6).
3. Send the `output_type` schema to the model (item 5) and stop duplicating tool
   schemas in the prompt (item 7).

None of these require architectural change; each is a contained patch with a
reproduction already in `probes/`.
