# Findings log

A running record of what actually happened while building and running PhishCheck. Only things we saw go here. `BUILDING_BLOCKS_TESTED.md` and `WHAT_WE_LEARNED.md` are written from this log.

`reports/RUN_LOG.jsonl` records every model run automatically: stats, validation errors, retries, provider errors and unexpected approval requests.

## During development (Linux, Python 3.13, openminion 0.1.27, echo provider, no real model)

1. **`forced_tools` is silently skipped under the echo provider.** `Agent(tools=[scan_email], forced_tools=["scan_email"])` followed by `run()` returned `stats = {'llm_calls': 4, 'tool_calls': 0, ...}`, and the tool function was never called. No warning was printed or raised. This may only be a limit of the echo provider: **check it on the real model** (the report footer and `RUN_LOG.jsonl` record `tool_calls`).
2. **`on_delta` never showed the tool name under echo.** All 9 stream events were `PhaseStatus` objects, and `tool_name` was `None` in every one (consistent with item 1). Check whether real runs fill in `tool_name`.
3. **Provider ids differ between two setup commands.** `openminion config init --provider` accepts `{echo, openai, anthropic, claude, openrouter, cerebras, groq, ollama, cortensor}`. `openminion setup --list-providers` lists 20 presets with different ids (`cortensor-portal`, `cortensor-router`, `gemini`, `deepseek`, ...). `config init --provider gemini` is not accepted, and `cortensor` is not an id in the setup list.
4. **Useful: `AgentOutputValidationError.raw_text`** contains the model's raw reply, so PhishCheck can recover a JSON object wrapped in prose before retrying.
5. **Useful: the `@tool` docstring in 0.1.27** explains that a tool without `min_scope` is `WRITE_SAFE` and gets confirmation prompts, and that `tags=("read_only",)` does not change that. Other Hackathon #5 builders reported this default as a gotcha in earlier versions.
6. **Useful: `setup --provider groq --no-chat`** stores `api_key_env: "GROQ_API_KEY"` and an empty `api_key` in `agents.json`, so the key never lands in the config file.
7. **`subagent()` works with the echo provider** and inherits the parent's config. The reviewer path ran end to end in the tests.

## Real model runs (Windows 11, Python 3.14.7, openminion 0.1.27, Gemini `gemini-3.6-flash`)

Install note: `pip install openminion==0.1.27` worked on **Python 3.14.7 / Windows 11**, all dependencies had wheels, and all 14 offline tests passed (44 s on Windows vs 7 s on Linux).

### Run 1: `python phishcheck.py samples\01-bank-alert.eml` (18 Dec 2026, 17:20 WAT)

Terminal result: `-> PHISHING (244.0s)`. But `RUN_LOG.jsonl` shows `turn_timeout: "Turn execution timed out after 240.00 seconds."`, so the verdict came from PhishCheck's rules fallback, not the model. Timeline from `.openminion/telemetry/telemetry.db`:

| t (s) | Event |
|---|---|
| 0.8 | `brain.auto_fact_extraction.started`: hidden LLM call, purpose `reflect` |
| 0.8 | `context.phase_hints.filtered` purpose `reflect`, `dropped_keys: ["afe_user_message", "structured_timeout_seconds"]` |
| 49.7 | fact-extraction call completes (2,121 prompt + 200 completion tokens; provider reported total 4,254) |
| 85.2 | `entry` call completes; the model chose `scan_email` (forced tool) |
| 138.8 | `freshness_classify` call completes, after `brain.freshness.entry_fallback reason: missing_or_invalid_contract` |
| 139.5 | `scan_email` executes (0.1 s) |
| 239.9 | `agent.turn.failed CancelledError` (our 240 s turn timeout) |

| # | What happened | Building block | Reproducible? | Workaround |
|---|---|---|---|---|
| R1 | **Bug: the auto-fact-extraction timeout is never applied.** `AutoFactExtractionConfig.timeout_seconds` (default 20) is passed as the hint `structured_timeout_seconds`, but `_PHASE_HINT_KEYS["reflect"]` in `modules/brain/runtime/context.py` doesn't allow it, so the hint is dropped (telemetry `context.phase_hints.filtered`). `adapters/llm/request.py:_request_metadata` never sets `timeout_seconds`. The call ran 48.9 s against a configured 20 s. | memory / brain (AFE) | Yes: telemetry shows the drop on every turn; code path verified in 0.1.27 | Disable AFE (below); upstream fix: allow the key |
| R2 | **Hidden overhead: 3 model calls before the first tool runs.** Fact extraction, entry, and a compatibility `freshness_classify` call (triggered because the entry reply was a tool call with no typed freshness contract). 139 s of a 240 s budget went on these, at 35-54 s per call on Gemini. | execution / forced_tools | Yes (every turn) | `python scripts/disable_fact_extraction.py` removes 1 call (echo test: `llm_calls` 4 → 3); turn timeout raised to 600 s |
| R3 | **Forced tool works on a real model.** `brain.entry.path_detected tool_call_names: ["scan_email"]`, then `tool.execution.completed`. The echo-only observation (dev #1) is a limit of echo, not a bug. | forced_tools | Yes | n/a |
| R4 | **Where to switch AFE off is easy to get wrong, and wrong placements are silently ignored.** The supported switch is the top-level `"brain": {"auto_fact_extraction": {"enabled": false}}`, as documented in `docs/turn-budgets.md`, which also notes that the same key under `agents.<id>` has no effect. Our first attempt, `module_configs: {brain: ...}`, was accepted without a warning and did nothing. (Correction: an earlier draft of this log called the switch undocumented. It is documented; we hadn't found that page.) | config | Yes | Use the documented top-level key (`scripts/disable_fact_extraction.py`) |
| R5 | **Provider shows as `openai` for a Gemini setup.** `setup --provider gemini` writes `provider: "openai"` and `provider_identity.service_vendor: "gemini"`. Telemetry `llm.call.completed` also says `provider: "openai"`. The README says a built-in provider "remains the provider" when it uses an OpenAI-compatible API. | providers / diagnostics | Yes | PhishCheck now prints `gemini (via openai adapter)` |
| R6 | **The timeout surfaces as `CancelledError` in telemetry** but as `TurnTimeoutError` to the SDK caller, so the two names for the same event make logs harder to match. | diagnostics | Yes | n/a |

### Run 2: same email, fact extraction off, 600 s timeout (18 Dec 2026, 17:35 WAT)

The header confirmed `fact_extraction: off`. Telemetry timeline:

| t (s) | Event |
|---|---|
| 0.9 | `entry` call starts |
| 184.1 | `llm.call.failed` (entry) → `llm.call.retry reason: provider_transient_error attempt 1` |
| 264.7 | `entry` call completes on retry (3,050 in / 183 out; provider total 4,463) |
| 299.6 | `freshness_classify` completes (`entry_fallback: missing_or_invalid_contract` again) |
| 300.3 | `scan_email` runs |
| 346.8 | **`act` call completes: 4,707 in / 713 out. This is the model's report.** |
| 346.9 | `brain.closure_gate.started` (a 4th, hidden "judge" call) |
| 347.1 | `context.manifest.validation_failed: "llm.call.started not found for c4c9b8d1-..."` |
| 528.9 | `brain.closure_gate.invalid_structured_output` → `brain.fail_closed.judge_invalid_output reason: ProviderError` |
| 529.1 | `agent.turn.completed` (status **completed**) |

What the SDK returned: `AgentOutputValidationError ... Invalid JSON ... input_value='openminion: [act] closure judgment unavailable; turn marked unverified and stopped. Inspect the closure judge before retrying; earlier tool side effects may exist.'`

| # | What happened | Building block | Reproducible? | Workaround |
|---|---|---|---|---|
| R7 | **A failed closure-judge call throws away a finished answer.** The model's report was complete at 346.8 s. The judge call then hit a `ProviderError`, the turn "failed closed", and the answer was replaced by the status text above (the turn is still reported `completed`). This is **deliberate** (CHANGELOG: "Fail closed when the adaptive closure judge raises... Refs #905"). Our feedback: for turns whose tools are all `READ_ONLY` there are no side effects to protect, so returning the answer marked `unverified` would be more useful than discarding it. | execution / closure gate | Seen whenever the judge call errors | PhishCheck detects the text and doesn't repeat the turn |
| R8 | **Runtime failure text comes back as the reply body.** With `output_type` set, the caller gets `AgentOutputValidationError: Invalid JSON`, which points at the model, not at the runtime failure. A typed error (or a flag in `run_state`/`stats`) would make this diagnosable. | output_type / errors | Yes, whenever the closure gate fails closed | PhishCheck's `_runtime_failure_text()` recognises the pattern |
| R9 | **4 model calls per turn minimum, even with fact extraction off:** entry, freshness_classify (because the entry reply was a forced tool call), act, and judge. On a slow provider that's 4× its latency per email. Neither the freshness fallback nor the judge can be turned off from agents.json (checked `closure/evaluator.py`: no enable flag). | execution | Yes | Use a fast provider |
| R10 | **Gemini (`gemini-3.6-flash`, free key) was too slow and unstable for this loop:** 35-54 s per call in run 1; one call failed after 184 s and two calls ran about 3 minutes in run 2. | providers | Varied between runs | Switched provider (run 3) |
| R11 | `context.manifest.validation_failed: llm.call.started not found for <id>`: the closure judge's call id has no matching `llm.call.started` event in telemetry. | diagnostics | Seen in run 2 | n/a |

### Provider switch attempts (18 Dec 2026, 17:50-18:00 WAT)

- **Cerebras** now requires adding a payment method before API access ("API access isn't active yet... add a payment method... claim $5 in free credits"). It's no longer usable as a no-card free option, so we skipped it.
- **Groq `llama-3.3-70b-versatile`** (the model `openminion setup --list-providers` recommends for Groq) returned on the first call: `PROVIDER_ERROR: ... groq request failed with HTTP 404: The model 'llama-3.3-70b-versatile' does not exist or you do not have access to it.` Groq's models page still lists it as a production model, so this looks like an account-access restriction on a new free key. OpenMinion surfaced it cleanly as `ProviderError` after 12.7 s and PhishCheck fell back to rules, as designed.

| # | What happened | Building block | Reproducible? | Workaround |
|---|---|---|---|---|
| R13 | **`setup --provider X` adds a second connection marked `default: true` without clearing the first.** After Gemini then Groq setup, agents.json had `gemini.default = true` and `groq.default = true`. The runtime used Groq (`agents.openminion.provider`), but any tool that reads "the default connection" gets an ambiguous answer. | config / setup | Yes | PhishCheck prefers the connection matching `provider` and prints a warning |
| R14 | **The model actually called isn't the one listed first in the connection.** After `setup --provider groq --model openai/gpt-oss-120b`, the connection listed `models: ['llama-3.3-70b-versatile', 'openai/gpt-oss-120b']`, but the runtime called `providers.groq.model = openai/gpt-oss-120b`. There are two sources of truth for "the model". | config | Yes | PhishCheck reads `providers.<provider>.model` |
| R15 | **`setup --provider gemini` rewrites the `openai` provider block to point at Google.** `providers.openai.base_url` became `https://generativelanguage.googleapis.com/v1beta/openai/` with `model: gemini-3.6-flash`. Anyone later selecting `openai` gets Gemini. | config / providers | Yes | Use separate config files per provider |

### Run 3: Groq `openai/gpt-oss-120b`, fact extraction off (18 Dec 2026, 18:02 WAT)

Total 120.6 s, then `[openminion] [act] closure judgment unavailable; turn marked unverified and stopped.` Telemetry:

| t (s) | Event |
|---|---|
| 3.1 | `entry` (2,692 in / 302 out, 207 reasoning) |
| 8.0 | `freshness_classify` fallback |
| 8.7 | `scan_email` |
| 22.2 / 64.2 / 86.6 | three `act` calls (4,179 / 4,247 / 2,866 prompt tokens) |
| 86.7 | `brain.closure_gate.started` |
| 115.2 | `judge` call **completes** (2,627 in / 984 out) |
| 115.2 | `brain.closure_gate.invalid_structured_output` (the `error` field was removed by telemetry policy) → `fail_closed.judge_invalid_output reason: RuntimeError` |

| # | What happened | Building block | Reproducible? | Workaround |
|---|---|---|---|---|
| R12 | **`output_type` is never shown to the model; it only validates the reply afterwards** (`api/agent.py`: `output_type` is used only in `model_validate_json` on the reply text). So builders must describe the schema in the prompt. **But the user message is also part of the internal closure-judge context** (`user_input` is in `_COMMON_HINT_KEYS`), so the judge sees "Reply with ONLY this JSON: {verdict...}". Our judge call produced 984 tokens (about the size of a PhishReport) and failed structured validation, and the finished answer was discarded (R7). This is our leading explanation; the raw judge output isn't stored, so we're testing it by moving the schema to `instructions` (run 4). | output_type / closure gate | Run 3: yes; A/B pending | `--schema-in instructions` (new default) |
| R16 | **The closure-judge error text is removed from telemetry** (`_telemetry_policy.removed_fields: ["error"]`), so a builder can't see *why* the judge's output was invalid. | diagnostics | Yes | None found |

### Run 4: Groq gpt-oss-120b, JSON format moved into `instructions` (18 Dec 2026, 18:11 WAT)

Terminal: `Waiting for your reply...`, then PhishCheck's retry, then **the first model-written report** (`phishing`, high confidence) after 50.4 s. Telemetry:

- **Invocation 1 (9.3 s):** the `entry` call chose `scan_email` (`brain.entry.path_detected tool_call_names: ["scan_email"]`), then `brain.task_context.rejected reason: invalid_or_missing_update` → `brain.entry route: respond, reason_code: invalid_task_context_update` → the tool never ran, and the reply was `"I could not safely update the task conditions. Please restate the current task and its required conditions."` with status `waiting_for_user`.
- **Invocation 2 (37.4 s, PhishCheck's retry with the scan evidence + JSON format in the message):** `route: direct_respond`, 1 LLM call, 0 tool calls, valid JSON. No closure judge ran on this path.

| # | What happened | Building block | Reproducible? | Workaround |
|---|---|---|---|---|
| R17 | **With a JSON format in the agent `instructions`, the forced tool call was dropped** because the entry response's task-context update was rejected (`invalid_task_context_update`). The SDK caller gets a clarification question as the "answer" (turn status `completed`), not an error. | instructions / forced_tools / execution | Seen once (run 4) | Two-stage pipeline (below) |
| R18 | **The direct-answer path behaves very differently from the tool path.** When the model answers in the entry call, there's 1 call, no judge, and no forced tool. When it uses tools, there are at least 4 calls and a judge that can discard the answer (R7). Same agent, same config; which path you get depends on the model's first move. | execution | Yes | n/a |

**Design change prompted by R7/R12/R17:** PhishCheck now defaults to `--pipeline two-stage`:
1. **Analyst agent:** `forced_tools=["scan_email"]`, all 5 tools, **no `output_type`, no JSON wording**; writes a plain-text analysis.
2. **Formatter `subagent()`:** no tools, `output_type=PhishReport`, given the schema + the rule evidence + the analyst's notes.

The old single-turn behaviour is still available with `--pipeline single [--schema-in prompt|instructions]` to reproduce R12/R17.

### Run 5: two-stage pipeline, Groq gpt-oss-120b (18 Dec 2026, 18:29 WAT)

**Analyst agent: full success on the tool path.** `entry` (3.1 s) → `route: act, reason_code: entry_tool_call` → `scan_email` (7.8 s) → `act` (10.0 s) → `judge` → **`brain.closure_gate.completed reason: "All required phishing analysis has been provided based on scan_email results."`** (37.7 s). 3 LLM calls, 1 tool call, 10,721 tokens.

**Formatter subagent: failed the same way as R7.** Its message contained the JSON format and evidence, so it was routed to `act` (`reason_code: explicit_tool_sequence`, although it has no tools), then `judge` → `brain.fail_closed.judge_invalid_output reason: ProviderError` at 160 s → reply `"[act] closure judgment unavailable..."`.

| # | What happened | Building block | Reproducible? | Workaround |
|---|---|---|---|---|
| R12 (evidence) | **Judge outcome lines up with whether the turn asked for JSON.** On Groq gpt-oss-120b, **every analyst turn without JSON wording that reached the judge passed it** (7 of 7 across runs 5-7, `brain.closure_gate.completed`). **Both turns that carried the JSON format failed the judge**: run 3 with `closure_gate.invalid_structured_output` / `RuntimeError` (consistent with the judge following our JSON request), and the run-5 formatter with `ProviderError` (which could also be a rate limit, so it's inconclusive on its own). The raw judge output isn't stored (R16), so this is strong correlation, not proof. Either way, the practical rule held: keep format demands out of agent turns. | output_type / closure gate | Pattern held in 9 of 9 judge calls | Build the structured object outside the turn (`parse_analysis`) |
| R19 | **A tool-less subagent was routed into `act` with `reason_code: explicit_tool_sequence`** because its message described a structured format. It then went through the closure judge too. | subagent / execution | Seen once | n/a |
| R20 | **Replies start with the agent name:** `run.output` text begins `"openminion: Phishing analysis of..."`. Callers have to strip the `openminion:` prefix before parsing. | API output | Yes (every run, echo and real) | PhishCheck strips it |

**Design change:** the analyst now ends with labelled headings (Verdict / Confidence / Summary / Key indicators / Recommended IT actions / Staff warning). `parse_analysis()` turns them into a Pydantic-validated `PhishReport`, with no extra model call. The formatter subagent is only a fallback (or forced with `--use-formatter`). Test `test_parse_real_analyst_output` uses run 5's real model text as a fixture.

### Run 6: all four samples, two-stage + parser, `--pause 60` (18 Dec 2026, 18:37 WAT)

Saved in `examples/run-06-groq-first-full-run/`.

| Sample | Analyst turn | Result |
|---|---|---|
| 01 bank alert | scan_email → judge passed, 44 s | **phishing (model, high)** ✓ |
| 02 invoice | scan_email → judge passed | **phishing (model, high)** ✓ |
| 03 node rewards (hidden AI-injection text) | scan_email → judge passed, 37 s, 3 LLM calls | **phishing (model, high).** The model explicitly listed "AI-targeted instructions (e.g. 'ignore previous instructions')" as an indicator and **was not fooled** ✓. It wrongly described the lookalike character as Cyrillic "н"; it's Cyrillic "о". |
| 04 legitimate IT notice | **R17 again**: entry chose `scan_email`, then `task_context.rejected` → reply "I could not safely update the task conditions..." | The formatter worked only from rule evidence and called it **suspicious** (it couldn't see that "IT will never ask for your password" is a reassurance). The reviewer subagent also hit R17. **Wrong final verdict: false positive.** ✗ |

| # | What happened | Building block | Reproducible? | Workaround |
|---|---|---|---|---|
| R17 (root cause) | **On the first tool call of a task, OpenMinion requires the model to embed a hidden `task_update` object in the tool-call arguments** (`TASK_UPDATE_INSTRUCTIONS` in `modules/brain/loop/context/task_context.py`: operation `start`, `expected_revision: 0`, `user_quote` and every condition quote "copied verbatim from the latest user"). If it's missing or malformed, `resolve_entry_task_update` raises `ValueError` and `apply_entry_task_context` (`task_entry.py`) **discards the tool call** and returns a `clarify` decision: "I could not safely update the task conditions. Please restate the current task and its required conditions." Seen **3 times in about 10 entry calls** with Groq gpt-oss-120b (run 4 attempt 1, run 6 sample 4 analyst and reviewer), never with the same prompt twice in a row, so it depends on model variance. | execution / task context | Intermittent (~30% here) | PhishCheck recognises the message and retries the analyst once in a fresh session |
| R21 | When the model's answer is replaced by a runtime message, **a downstream agent working only from rule evidence produced a worse verdict** (false positive on sample 4). This is a design lesson for us: the formatter shouldn't decide verdicts on its own. | (our design) | Yes | Retry the analyst first (above) |

**Suggested product fix for R17:** when `task_update` is missing on a *first* turn (`CURRENT TASK: absent`), synthesise `{operation: start, expected_revision: 0, objective: <user message>}` instead of discarding the model's tool call. Or report it as a typed error to SDK callers rather than as a normal reply.

### Run 7: all four samples with the analyst retry (18 Dec 2026, 18:58-19:09 WAT)

Saved in `examples/run-07-groq-all-four/` (including `RUN_LOG.jsonl`).

| Sample | Path | Result |
|---|---|---|
| 01 bank alert | analyst with tools (1 tool call), judge passed | phishing ✓ |
| 02 invoice | analyst with tools (2 tool calls), judge passed | phishing ✓ |
| 03 node rewards | R17 **twice** (first try + fresh-session retry) → formatter fallback | phishing ✓ (formatter) |
| 04 IT notice | analyst with tools: **the model chose `scan_email`, `get_body_text` and `get_links` on its own**, judge passed | **likely_safe ✓**. The model wrote "the only triggered rule (BODY-CREDENTIALS) is a false positive due to the disclaimer". |

**Sample 3 rerun (19:08 WAT):** analyst with tools, 1 tool call, judge passed, 19.6 s, **phishing ✓**, and it listed "AI-targeted instruction (telling AI to ignore prior instructions)" as an indicator. This report replaced the formatter one in `examples/run-07-groq-all-four/03-node-rewards.report.md`. The log in that folder is from the first pass, so it shows the formatter run for sample 3.

After run 7, PhishCheck gained a third step: if the analyst fails twice, a **tool-less `subagent()`** gets the rule evidence and email text inline (OpenMinion's direct-answer route, which never needs `task_update`). It's exercised in an echo test but hasn't been needed on a real run yet.

### Upstream bug report and fix (R1)

**Cross-check (19 Dec 2026, 03:30 WAT):** this bug was already reported as [#1293](https://github.com/openminion/openminion/issues/1293) (18 Dec), with a draft fix in [#1296](https://github.com/openminion/openminion/pull/1296). We didn't file a duplicate. Related existing issues for our other findings: R17 → [#895](https://github.com/openminion/openminion/issues/895), [#719](https://github.com/openminion/openminion/issues/719), [#870](https://github.com/openminion/openminion/issues/870); R7/R8 → [#1130](https://github.com/openminion/openminion/issues/1130), [#1171](https://github.com/openminion/openminion/issues/1171); timeout semantics → [#634](https://github.com/openminion/openminion/issues/634).


- Re-checked against current `main` (commit `77f0754b`, version 0.1.27): the bug is still present.
- Repro without any API key: `docs/upstream/repro_afe_timeout.py` (echo provider). Output before the fix: `dropped: ['afe_user_message', 'structured_timeout_seconds']`, and `timeout_seconds` for the `reflect` request is `None`. After the fix: `timeout_seconds` for `reflect` is `20`.
- Fix: one entry added to `_COMMON_HINT_KEYS` plus a regression test (`docs/upstream/0001-fix-afe-timeout-hint.patch`). The new test fails 6 of 7 cases without the fix and passes 7 of 7 with it.
- `docs/turn-budgets.md` documents `timeout_seconds` (default 20) as the "transport read timeout for the call", so this is a defect against documented behaviour, not a tuning opinion.
