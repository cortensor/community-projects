# Building Blocks Tested + What We Learned

Environment: OpenMinion **0.1.26** (PyPI latest at build time; docs describe
0.1.25), Python 3.12.3, Linux. Providers tried: Gemini preset and a custom
OpenAI-compatible endpoint (free GLM-5.3-Flash). All findings below were hit
while building Garapan Watch, in the order encountered.

## Building blocks tested

| Block | How we used it | Result |
|---|---|---|
| `Agent` facade + context manager | One agent, explicit `session_id`, clean shutdown | Works as documented |
| Decorated `@tool` functions | Two run-scoped read-only tools with `min_scope="READ_ONLY"`, `idempotent=True` | Works; model called both |
| `forced_tools` | Forced `collect_status` on the demo run (both tools forced since) | Works; guarantees the tool path is exercised |
| Sessions | Stable `session_id="garapan-watch-daily"` | Works |
| `ProviderError` / `TurnTimeoutError` | Caught and re-raised with code+message | Works, but see F3 |
| Provider setup CLI | `setup --list-providers`, `setup --no-chat` (gemini + custom-openai-compatible) | Works, but see F1/F2 |
| `config init` | Echo-provider config for a wiring check | Works, but see F1 |
| Approval policy metadata | `min_scope` classification; our own human gate outside the agent | Metadata accepted; see F6 |

Not tested: Portal/Gemma4 (no access), Handoff/subagent delegation,
structured `output_type`, `APIRuntime.submit_turn` streaming, memory/skills.

## What worked well

- The quickstart's shape is real: decorated tool + `Agent` + `forced_tools`
  produced a grounded, tool-backed summary on the first successful provider
  run, with correct anomaly prioritization and no invented numbers.
- Run-scoped tool registration is a genuinely good safety primitive for a
  monitoring agent: the model physically has no posting/signing tool.
- Credentials stayed in environment variables; the generated
  `.openminion/agents.json` contained empty `api_key` fields (verified by
  grep), so the config is safe to keep in a project folder.

## Rough edges / bugs found

### F1. `config init` provider list lags `setup --list-providers`
`openminion config init --help` offers
`{echo,openai,anthropic,claude,openrouter,cerebras,groq,ollama,cortensor}`,
but `setup --list-providers` lists ~20 presets including `gemini`,
`cortensor-portal`, and `custom-openai-compatible`. A builder following the
quickstart's echo check first reasonably assumes `config init` is the way to
switch providers and finds their provider missing.
**Suggestion:** share one provider registry between both commands, or print
"for more providers use `openminion setup`" in `config init --help`.

### F2. `setup --no-chat` never tests the connection
Setup prints "Connection not tested; no provider request was made." The first
real request then happens inside `agent.run`, where a bad key/model/endpoint
surfaces as a generic `ProviderError` mid-workflow (we hit this twice).
`doctor --check-turn` exists but setup does not suggest it in its output.
**Suggestion:** end setup output with the exact next command
(`openminion doctor --check-turn`), or offer `--check-provider` inline
(the flag exists in `--help` but is easy to miss).

### F3. Provider HTTP errors lose the provider's own message
With a wrong auth scheme, Gemini returned HTTP 400 with body
`{"error": {"message": "Missing or invalid Authorization header."}}`, but
`ProviderError.message` only said
`openai request failed with HTTP 400: HTTP 400`. The actionable detail was
in the response body and got dropped. Same pattern for HTTP 402
(insufficient balance) — that one *did* include the body text, so behavior
is inconsistent across providers/statuses.
**Suggestion:** always attach a truncated provider response body to
`ProviderError.details`, and document `details` in the quickstart.

### F4. Freshness guardrail refuses legitimate snapshot summaries
Our first model run returned, instead of a summary:
"openminion: I couldn't provide a grounded current news answer because
Missing exact-date evidence for an exact-date freshness answer.."
The prompt asked to "produce today's brief summary" over tool data that
already contained exact dates. Rewording to "summarize the collected status
snapshot" fixed it. A monitoring/briefing agent is a headline use case for
this hackathon, yet the guardrail treats tool-grounded daily summaries as
news questions. The double period and lowercase "openminion:" prefix also
leak into `result.text`, so applications must post-process refusals they
cannot distinguish programmatically from real answers.
**Suggestion:** (a) treat tool-returned dated records as exact-date
evidence; (b) expose a structured flag (e.g. `result.metadata["refusal"]`)
so apps can detect guardrail refusals without string matching.

### F5. Latency is invisible until it hurts
A single brief turn took 50s on one run and 2m20s on another (free-tier
model, two tool calls). Nothing in `AgentRunResult` usage/stats told us
where time went (provider vs tool vs retries), and the default experience
gives no progress signal in the synchronous `run` path.
**Suggestion:** include per-phase timings in `result.stats`, and document
expected latency + `run_stream` as the progress path in the quickstart.

### F6. Approval story is split across two mechanisms
The SDK has policy metadata (`min_scope`), waiting-confirmation threads
(`thread_id`), and `approval_callback`, but the quickstart never shows a
complete "draft -> human approves -> act" loop. We implemented our gate
outside the agent, which is safe but means two approval systems to reason
about. A worked example (tool with `min_scope` above READ_ONLY pausing for
confirmation, resolved via `thread_id`) would make the permission building
block much easier to adopt correctly.

### F7. Docs version vs PyPI version drift
Docs describe 0.1.25 as "the current public preview" and pin
`openminion==0.1.25`; PyPI latest is 0.1.26. We pinned 0.1.26 and
everything documented worked, but a hackathon builder cannot tell whether
0.1.26 is the intended target or an unannounced patch. Also,
`dir(openminion)` does not list `Agent`/`tool` (lazy exports), which makes
REPL discovery misleading even though imports work.
**Suggestion:** date-stamp the docs' version claim; consider `__all__` +
eager `__dir__` for the public facade.

### F8. Environment proxy parsing (`NO_PROXY` with bracketed IPv6)
On our VM, `NO_PROXY` contains `[::1]` entries and the first provider call
failed with `InvalidURL: Invalid port: ':1]'` wrapped in `ProviderError`.
Unsetting `NO_PROXY` fixed it. This is arguably an httpx/urllib edge, but
the wrapped error gives no hint that proxy env parsing is the cause.
**Suggestion:** when the underlying error is `InvalidURL`, include the
offending URL/env hint in `ProviderError.details`.

## What we learned

1. Deterministic core + model narration is the right split for ops agents:
   rules flag, model prioritizes. OpenMinion's run-scoped tools make that
   split enforceable rather than conventional.
2. `forced_tools` is essential for demos/judging: it removes model
   tool-choice variance from the reproducibility story.
3. Prompt wording matters against built-in guardrails (F4) — "snapshot"
   beats "today" for tool-grounded briefs.
4. Budget real time for provider setup debugging (F1–F3); the agent code
   itself was the easy part.
