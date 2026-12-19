# Building Blocks Tested

**Setup:** `openminion==0.1.27` · Windows 11 · Python 3.14.7 · real runs on **Groq `openai/gpt-oss-120b`** (main) and **Gemini `gemini-3.6-flash`** (runs 1-2) · offline tests on Linux / Python 3.13 with the `echo` provider.
Every row links to evidence in [docs/FINDINGS_LOG.md](docs/FINDINGS_LOG.md) (R = real run, dev = development).

## Summary

| Building block | Used for | Result |
|---|---|---|
| `@tool(min_scope="READ_ONLY", idempotent=True)` | 5 evidence tools | ✅ **Worked.** No approval prompts in any run; `approval_callback` was never called |
| Tool argument validation (Pydantic, `extra="forbid"`) | path-sandboxed `file` argument | ✅ Worked; sandbox errors come back as tool results, not crashes |
| `Agent(instructions, tools)` | analyst | ✅ Worked once the turn carried no JSON demand (R12) |
| `forced_tools=["scan_email"]` | always start from evidence | ✅ **Worked on real models** (R3): `brain.entry.path_detected tool_call_names: ["scan_email"]`. ⚠️ Silently ignored by `echo` (dev #1). ❌ Intermittently dropped by the task-context gate (R17) |
| Model-chosen extra tools | `get_body_text`, `get_links`, `get_attachments` | ✅ **Worked.** On sample 4 the model chose 3 tools itself and used the body text to overrule a false-positive rule |
| `run_stream(on_delta=...)` | live progress | ✅ Worked; `PhaseStatus` events with `tool_name` on real models (always `None` under echo, dev #2) |
| `output_type=PhishReport` in the **tool turn** | typed verdict | ❌ **Didn't work reliably.** The model is never shown the schema (R12); describing it in the message correlated with closure-judge failure (R7/R12), and describing it in `instructions` hit R17. Replaced by parsing the analyst's labelled sections |
| `output_type` on a tool-less `subagent()` | formatter / reviewer | ⚠️ Partly: valid output on the direct-answer route; on one run the formatter was routed into `act` and hit the judge (R19) |
| `AgentOutputValidationError.raw_text` | recover JSON or runtime text | ✅ Very useful; it's how we found that runtime messages arrive as the "reply" (R8) |
| `subagent(parent, ...)` | reviewer, formatter, direct fallback | ✅ Worked (echo end to end; real formatter run). The reviewer ran on real models in run 6 but hit R17 there |
| `session_id` | per email, `-r1` on retry | ✅ Worked; a fresh session is the most reliable recovery from R17 |
| Closure judge (automatic) | — | ✅ Passed **7/7** analyst turns without JSON wording. ❌ Discarded finished answers when it failed (R7: deliberate fail-closed) |
| Task-context gate (automatic `task_update`) | — | ❌ **Dropped the forced tool call in about 30% of first turns** on gpt-oss-120b (R17; known: [#895](https://github.com/openminion/openminion/issues/895), [#719](https://github.com/openminion/openminion/issues/719)) |
| `brain.auto_fact_extraction` | — | ⚠️ Adds a hidden LLM call per turn (49 s on Gemini). Its `timeout_seconds` **never reaches the request** (R1; already reported as [#1293](https://github.com/openminion/openminion/issues/1293); our repro + patch in [docs/upstream](docs/upstream/)) |
| Freshness classifier (automatic) | — | ⚠️ An extra LLM call whenever the entry reply is a tool call (R2/R9); can't be turned off |
| `ProviderError` | Groq 404, Gemini transient errors | ✅ Worked: clean, typed, with the provider request id |
| `TurnTimeoutError` | Gemini run 1 at 240 s | ✅ Worked (telemetry calls the same event `CancelledError`, R6) |
| `run.stats` | report footer | ✅ Worked: `llm_calls`, `tool_calls`, tokens |
| Telemetry DB (`.openminion/telemetry/telemetry.db`) | root-causing every failure | ✅ **The most useful diagnostic we had.** The judge error text is withheld by policy (R16) |
| `openminion setup --provider X --no-chat` | provider setup | ✅ Key stored as an env-var reference. ⚠️ Leaves several connections `default: true` (R13), two sources of truth for the model (R14), and the Gemini setup rewrites the `openai` block (R15) |
| `openminion config init --provider` | echo for tests | ✅ Worked; provider ids differ from `setup` (dev #3) |
| Providers | Gemini, Groq, Cerebras | Gemini: ❌ 35-180 s per call, transient errors (R10). Groq `llama-3.3-70b-versatile`: ❌ 404 for our key. Groq `openai/gpt-oss-120b`: ✅ 3-30 s per call. Cerebras: needs a payment method now |
| Windows 11 + Python 3.14 | install, tests | ✅ All wheels installed; 16/16 tests pass |

## What worked

1. **Read-only tools + forced first tool + telemetry** is a solid base: when the turn reached the tool, the result was always right, and every failure was explainable from `telemetry.db`.
2. **The agent added real judgement:** it overruled a false-positive rule on a legitimate email (sample 4) and recognised a hidden prompt injection as an attack (sample 3).
3. **Typed errors** (`ProviderError`, `TurnTimeoutError`, `AgentOutputValidationError.raw_text`) made a never-crash design straightforward.
4. **Subagents** were the right tool for recovery paths (direct answer, formatter, reviewer).

## What didn't work

1. **`output_type` in a tool-using turn** (R12): the schema isn't sent to the model, and putting it in the text broke other runtime steps.
2. **The task-context gate (R17)** randomly discarded the forced tool call and returned "Please restate the current task" as a normal reply.
3. **The closure judge discards finished answers on failure (R7)**, and the reason is hidden from telemetry (R16).
4. **Hidden calls per turn** (fact extraction, freshness, judge): at least 4 model calls for one tool step, painful on slow providers (R2/R9).
5. **The fact-extraction timeout is never applied** (R1): independently confirms [#1293](https://github.com/openminion/openminion/issues/1293); repro + patch in [docs/upstream](docs/upstream/).
