# Build notes: Release Minion on OpenMinion 0.1.25

Environment: `openminion==0.1.25` from PyPI, Python 3.13.5, Linux x86_64, 8 vCPU / 16 GB, no GPU.
Model: Ollama 0.40.21 serving `qwen2.5:7b` and `qwen2.5:3b` on CPU (`OLLAMA_CONTEXT_LENGTH=8192`).
Cortensor Portal / Gemma4: not used, we had no Portal access. The app is provider-neutral; switching to
`cortensor-portal` or `cortensor-router` is a config change only. All raw run logs are in `runs/`.

## Building blocks tested

| Block | Used for | Result |
| --- | --- | --- |
| Agent execution (`Agent.run`, `timeout_seconds`) | drafter and publisher turns | Works. Every run completed or failed with a typed error. |
| Models / providers (Ollama preset) | local inference | Works after raising timeouts (see 3). |
| Tools (`@tool`, run-scoped `tools=[...]`) | 2 read tools, 1 write tool | Registration is clean; tools are unregistered after the run. |
| Permissions / action policy | `write_changelog` confirmation | **Worked every time**: policy paused, `approval_callback` got `(tool_name, args, approval_id)`, allow → tool ran once (`runs/take2-demo-report.json`); deny → "Confirmation denied. The action was not run.", no file written (`runs/deny.log`). |
| `forced_tools` | force the first tool call | Not enforced (see 1). |
| Structured output (`output_type`) | `ReleaseNotes` Pydantic model | Works through the JSON-recovery fallback only (see 2). |
| Sessions | repair turns on the same `session_id` | Works for continuity; the model did not reliably reuse earlier tool output, so we resend ground truth in the repair prompt. |
| Memory (auto fact extraction) | disabled via `brain.auto_fact_extraction.enabled=false` | Documented switch works; saves one model call per turn. |
| Diagnostics / telemetry | `.openminion/telemetry/telemetry.db` | Very useful: `llm.call.*` events with `purpose` and token usage made the slowdowns explainable. |

Not used: delegation/handoffs, skills, scheduling/tasks, MCP/A2A. We kept the scope to what the
workflow needed.

## Bugs and rough edges found

We searched the OpenMinion tracker before writing these up. Each one below is **already reported
upstream**; we reproduced it independently on 0.1.25 with this project and add our evidence. We are
not claiming them as original reports.

### 1. `forced_tools` narrows the menu but does not force a call (tracked: #724, #909)
- Steps: `Agent(tools=[list_release_commits], forced_tools=["list_release_commits"], output_type=...)`
  with the Ollama provider (`tool_call_strategy: fallback`), model `qwen2.5:7b`.
- Expected: the first model step calls `list_release_commits` (the SDK example `tool_agent.py` describes
  this as "a forced first tool call").
- Actual: in 5 of 6 7B runs (`runs/try3.log`, `try4.log`, `try5.log`, `take1-demo-report.json`,
  `take2-demo-report.json`; only `try2.log` called it) the drafter turn finished
  with `stats.tool_calls == 0`, no error, and a reply containing invented commit hashes. With `qwen2.5:3b`
  the tool was never called (`runs/try1.log`).
- Source: `modules/brain/loop/orchestration.py` filters `tool_specs` to the forced names plus `clarify`,
  but nothing requires a tool call or reports that the forced tool was skipped.
- Suggestion: pass a provider `tool_choice` where supported, or fail/flag the turn (for example
  `metadata["forced_tools_unmet"]`) when a forced tool did not run.

### 2. `AgentRunResult.text` is prefixed with the configured agent name (tracked: #567; related #853)
- `services/brain/post_execution/postprocess_response.py` builds `f"{agent_name}: {response_text}"`.
- Every reply begins `openminion: ...`, so with `output_type=SomeModel` the strict
  `model_validate_json` always fails and parsing relies on the `_extract_json_object` fallback.
- The prefix uses the config's default agent name, not `Agent(name="release-drafter")`.
- Suggestion: keep the envelope prefix for channels, but return the bare response text in `AgentRunResult.text`.
- Related (#853): `output_type` does not send the schema to the model, so we put the JSON shape in the
  instructions and the prompt ourselves.

### 3. Default Ollama timeout is too short for CPU inference (tracked: #898; num_ctx: #725, #737)
- With the defaults (`providers.ollama.timeout_seconds: 60`), the first 7B request failed with
  `HTTP 500` after exactly `1m0s` (Ollama log), then the turn timed out at 300 s.
- Prompts are 2.1k–3.8k tokens per request (telemetry `usage`), which is ~40–70 s of prompt processing
  on CPU before the first token. No `num_ctx` is sent, so the server default context (4096) silently
  applies unless `OLLAMA_CONTEXT_LENGTH` is raised.
- Suggestion: a longer Ollama default (or a setup prompt for CPU hosts) and a `num_ctx` option on the preset.

### 4. Freshness gate refused the SDK's own tool example (tracked: #478, #835, #635)
- Running the `tool_agent.py` example ("Check order A-104", forced `lookup_order`) on `qwen2.5:3b`
  returned: *"I couldn't provide a grounded current shopping answer because Missing live-data evidence
  for a freshness-sensitive answer.."*, `tool_calls: 0`. The tool that would have supplied the data was
  never called. (Also note the doubled period in the message.)
- Telemetry shows `brain.freshness.entry_fallback reason=missing_or_invalid_contract` on every turn with
  qwen models, plus an extra `freshness_classify` model call each turn.

### 5. Many provider calls per turn
- A single drafter turn made 2–6 provider requests (`entry`, `freshness_classify`, `act`, `reflect`).
  On a hosted model this is invisible; on a local CPU model it is 30–60 s each. A documented
  "lean mode" (no freshness classification, no reflection) for small/local models would help.

### Environment note (not an OpenMinion bug)
`ollama pull` failed on our box because the registry redirects to a Cloudflare R2 host and Ollama's client
refuses redirect targets that resolve to a non-public IP (our DNS proxy uses 198.18.0.0/15).
`scripts/fetch_ollama_model.sh` downloads the manifest and blobs with curl and
verifies sha256 instead.

### Our own limitation found in the demo
The breaking-change guard promotes a whole item. In our first demo take (`runs/take1-demo-report.json`) the model grouped "run tests in CI"
with the breaking env-var rename into one item, so that item landed under "Breaking changes". A better
guard would split mixed items so only the breaking commit moves. Grounding was still 7/7. In the final take the model kept them separate.

## What we learned (product feedback)

1. **Make "forced" mean forced, or say it isn't.** Agents that ground answers in tools need a hard
   guarantee; today the app must verify and repair itself, which is what Release Minion does.
2. **Return clean text from the SDK.** The `name:` prefix leaks a channel concern into the Python API
   and makes typed output depend on a fallback parser.
3. **App-side validation is the right pattern for small models.** A deterministic grounding check
   plus one same-session repair turn turned unreliable drafts into fully grounded notes in our runs.
4. **The action policy is the strongest part.** Declaring a tool without `min_scope` was enough to get a
   human approval step with a clean callback API; no custom code was needed for the safety gate.
5. **Telemetry is great but hidden.** A `openminion doctor --last-turn` style summary of provider calls,
   purposes, tokens and latency would save builders a lot of SQL.

## Timings (CPU, qwen2.5:7b)
Measured raw speed with nothing else running: 7.7 tokens/s generation, 52 tokens/s prompt processing
(3B: 20.4 / 89). A full run (2 draft turns + publish turn) took 3m33s in `runs/try5.log`.
