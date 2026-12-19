# What We Learned

Feedback for the OpenMinion and Cortensor teams from building PhishCheck on `openminion==0.1.27`, over 7 real-model runs on Windows 11. Each point cites telemetry in [docs/FINDINGS_LOG.md](docs/FINDINGS_LOG.md).

## Product feedback, highest impact first

We checked each finding against OpenMinion's issue tracker (19 Dec 2026). Where it was already reported, we link it: our runs add independent, real-model evidence (Groq gpt-oss-120b and Gemini on Windows, with telemetry timelines).

### 1. A runtime refusal shouldn't look like a successful answer (R7, R8, R17): confirms [#1130](https://github.com/openminion/openminion/issues/1130), [#1171](https://github.com/openminion/openminion/issues/1171)
Twice the runtime replaced the model's work with its own message, and the SDK returned it as a normal reply with the turn `completed`:
- `"[act] closure judgment unavailable; turn marked unverified and stopped..."`
- `"I could not safely update the task conditions. Please restate the current task..."`

With `output_type` set, the caller sees `AgentOutputValidationError: Invalid JSON`, which blames the model. **Ask:** raise a typed error (e.g. `TurnRefusedError(reason_code=...)`) or set a flag on `AgentRunResult` (`refused=True`, `reason_code="invalid_task_context_update"`), so SDK users can branch on it instead of string-matching.

### 2. Don't discard the model's tool call when `task_update` is missing (R17): confirms [#895](https://github.com/openminion/openminion/issues/895), [#719](https://github.com/openminion/openminion/issues/719), [#870](https://github.com/openminion/openminion/issues/870)
On the first turn of a task, OpenMinion silently requires the model to embed a `task_update` object (operation `start`, verbatim user quotes, `expected_revision: 0`) inside the tool-call arguments. When gpt-oss-120b left it out or got a quote wrong (about 30% of first turns), `apply_entry_task_context` threw away a correct `scan_email` call and asked the user to restate the task. **Ask:** when `CURRENT TASK` is absent and the update is missing or invalid, synthesise `{operation: start, objective: <user message>}` and keep the tool call. A fresh `session_id` retry is our workaround.

### 3. Make `output_type` actually reach the model, or document that it doesn't (R12)
`output_type` is only used to validate the reply text (`api/agent.py`); the schema is never sent. So builders put the schema in the prompt, and that text is also in the context of the **internal closure-judge call** (`user_input` is a common hint). Across 9 judge calls, every turn without JSON wording passed (7/7) and both turns with it failed. **Ask:** pass the schema as a response format on the final call only, or keep it out of internal judge contexts, or at least document "describe the format yourself, and expect the judge to see it". Our workaround: ask for labelled plain-text sections and build the Pydantic object in code.

### 4. Fail-closed is right for side effects, wrong for read-only turns (R7)
CHANGELOG #905 makes a failing closure judge discard the answer. Our tools are all `READ_ONLY`, so there's nothing to protect, and a finished, correct report was thrown away after a judge `ProviderError`. **Ask:** when every tool in the turn is `READ_ONLY`, return the answer marked `unverified` instead of discarding it. Also don't withhold the judge's error text from telemetry (R16); it's the one thing you need to debug this.

### 5. Show the hidden call budget (R2, R9)
One tool step costs at least 4 model calls: fact extraction (unless disabled), entry, freshness_classify (always, when the entry reply is a tool call), act, and judge. On Gemini that was 139 s before our tool ran. **Ask:** put a per-purpose call breakdown in `run.stats`, and let `freshness_classify` be skipped when the entry reply is a forced tool call.

### 6. Setup should leave one clean source of truth (R13, R14, R15, dev #3)
- `setup --provider groq` after Gemini left **two connections marked `default: true`**.
- The model actually called (`providers.groq.model`) wasn't the first model listed on the connection.
- `setup --provider gemini` rewrote the **`openai`** provider block to point at Google.
- `config init --provider cortensor` vs `setup --provider cortensor-portal`: different id lists.

**Ask:** `setup` should clear other defaults and print "active: provider / model / connection".

### 7. The fact-extraction timeout is never applied (R1): confirms #1293
`brain.auto_fact_extraction.timeout_seconds` is dropped by the phase-hint filter, so the documented 20 s timeout never reaches the request (a 49 s call on Gemini). We found this independently; it was already reported as [#1293](https://github.com/openminion/openminion/issues/1293), with a draft fix in [#1296](https://github.com/openminion/openminion/pull/1296). Our no-key repro, one-line patch and regression test (6/7 fail before, 7/7 pass after) are in [docs/upstream/](docs/upstream/) as extra evidence for the maintainers.

### 8. Smaller things
- Replies are prefixed with `openminion:` in `run.output` (R20), which every parser has to strip.
- Telemetry says `CancelledError` where the SDK says `TurnTimeoutError` (R6).
- `forced_tools` is silently ignored by the `echo` provider; a one-line warning would save confusion (dev #1).
- The provider catalog recommends `llama-3.3-70b-versatile` for Groq; our new free key got a 404 for it.
- `module_configs: {brain: ...}` was accepted silently and did nothing (R4). An "unknown top-level key" warning would help.

## For Cortensor

- We couldn't test `cortensor-portal` (no key in time). Given points 2-5, slow or variable endpoints multiply per-turn latency 4-5×, so a published "minimum calls per turn" figure would help builders size timeouts on the Router / Portal.
- Node operators are prime phishing targets (fake rewards, wallet verification). PhishCheck's sample 3 is that case, and the model also resisted a prompt injection aimed at AI tools.

## Lessons for builders on OpenMinion 0.1.x

1. **Read `.openminion/telemetry/telemetry.db`.** Every failure we hit was explained there within minutes (`brain.entry`, `brain.task_context.rejected`, `brain.closure_gate.*`, `llm.call.*`).
2. **Keep format demands out of tool turns:** let the agent write labelled text, then build the typed object in code.
3. **Detect runtime messages in replies** and retry once with a fresh `session_id`.
4. **Put deterministic checks in plain Python:** they give the model citable evidence and give you a verdict when the model fails.
5. **Use a fast provider.** At 4+ calls per turn, provider latency dominates everything.
