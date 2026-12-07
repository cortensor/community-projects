# Building Blocks Tested — OpenMinion 0.1.25 findings

Found while building **MinionTest** (a spec-first test-writing agent) for Cortensor Hackathon #5.
Every finding has a repro; most have the SDK file/line, evidence (run ids, captured HTTP bodies) and a
workaround that MinionTest ships with.

**Environment:** Windows 11, Python 3.13.9, uv 0.11.8, `openminion==0.1.25`.
**Providers:** Groq (`openai/gpt-oss-120b`, free tier) and OpenAI (`gpt-4.1-mini`).
**Tools used to investigate:** `probes/probe_context.py`, `miniontest/debug.py` (`--dump-http` saves the exact
request bodies sent to the model), `--trace-task-update`, and the SDK's own SQLite state (`.openminion/state`).

## Summary

| ID | Severity | Building block | Finding |
|---|---|---|---|
| [F11](#f11) | 🔴 High | instructions | `Agent(instructions=...)` is silently cut at ~600–900 chars (hard-coded, not configurable) |
| [F12](#f12) | 🔴 High | tools | Every tool result string is silently cut at 1200 chars |
| [F5](#f5) | 🔴 High | execution / task context | Hidden `task_update` sidecar: schema and validator disagree → turn aborted, reported as `completed` |
| [F9](#f9) | 🟠 Medium | execution loop | Loop stops before required final tool; final text can claim unverified success |
| [F8](#f8) | 🟠 Medium | typed output | `output_type` only parses the final prose; work is lost when the model answers in markdown |
| [F10](#f10) | 🟠 Medium | diagnostics | "closure judgment unavailable" returned as the agent's answer |
| [F6](#f6) | 🟠 Medium | errors / privacy | Provider error text leaks the Groq organization id |
| [F7](#f7) | 🟠 Medium | retries | No backoff on per-minute token limits; turn aborted after a human approved a write |
| [F2](#f2) | 🟡 Low | retries / doctor | `doctor --check-turn` retries a non-retryable 404 nine times |
| [F1](#f1) | 🟡 Low | setup | Groq preset recommends a model the account cannot use; config written anyway |
| [F4](#f4) | 🟡 Low | result | `result.text` is prefixed with `"openminion: "` |
| [F3](#f3) | 🟡 Low | diagnostics UX | `doctor` prints ~70 INFO lines before the report |

## What worked well

- **`@tool` + approval callback:** a bare `@tool` is treated as a write and goes through `approval_callback`;
  `min_scope="READ_ONLY"` tools run without prompting. This gave MinionTest a clean human-in-the-loop gate for free.
- **Tool calling with real models:** once inside the limits below, read → write → run → triage loops ran reliably
  on OpenAI gpt-4.1-mini (0 refusals in the final benchmark, see README).
- **Provider switching:** `openminion setup --provider X --model Y` switched Groq ↔ OpenAI with no code changes.
- **Observability:** the SQLite state (`messages`, `events`, `tool_calls_cumulative`, `llm_call_counts_by_purpose`)
  made the root-cause work possible. It deserves documentation.

---

## <a id="f11"></a>F11 — `Agent(instructions=...)` is silently cut at ~600–900 chars

- **Block:** agent instructions / prompt composition
- **Repro:** `uv run python probes/probe_context.py --sweep` — a secret word is placed at the *end* of the
  instructions; the agent must pass it to a tool.
  ```
  PASS    10 filler lines (  408 chars)  tool_args=['PINEAPPLE-42']
  FAIL    30 filler lines ( 1128 chars)  tool_args=['secret']
  FAIL    50 filler lines ( 1848 chars)  tool_args=['serendipity']
  FAIL    70 filler lines ( 2568 chars)  tool_args=['secret']
  FAIL    90 filler lines ( 3288 chars)  tool_args=['secret']
  FAIL   120 filler lines ( 4388 chars)  tool_args=['serendipity']
  ```
  Same result with and without `forced_tools`. No warning or error. The final text says
  *"The secret word has been reported successfully."*
- **Evidence (captured request bodies, `probe_context.py --dump`):** the instructions are placed in the
  `[IDENTITY]` block and cut with an explicit marker: `line 24: irrelevant refere\n...[truncated]`.
  One `Agent.run` made 7 LLM calls; the instructions appear in 6, truncated in all 6 (~650 chars in the
  tool-choosing calls, ~900 in others).
- **Root cause:** hard-coded per-phase presets `ContextBudgets.identity_tokens = 150..220`
  (`modules/context/schemas/budgets.py`), applied by `_fit_to_budget` (`modules/context/pack/budgeting.py`,
  4 chars/token). We first suspected `context.identity_budget.total_tokens` (it defaults to 200 when `null`), but
  raising it to 2000 changes nothing: the per-phase preset wins and is not reachable from config.
- **Impact:** MinionTest's triage agent got spec + tests + pytest output in `instructions` and invented test names
  that do not exist (`test_price_multiplier`).
- **Expected:** developer instructions should not share the identity budget; if they must be capped, warn loudly
  and document the limit next to `Agent(instructions=...)`.
- **Workaround:** instructions ≤ 560 chars (enforced by `unit_tests/test_pipeline.py`); data served by tools.

## <a id="f12"></a>F12 — Tool results are cut at 1200 chars per string

- **Block:** tools (`@tool` return values → tool messages)
- **Source:** `TOOL_MESSAGE_STRING_LIMIT = 1200` (`modules/brain/constants.py`), applied by
  `_truncate_tool_message_text` (`modules/brain/loop/tools/messages.py`) → `"...[truncated]"`.
- **Impact:** `read_failure_context` returned ~4k chars (spec + test file + pytest output); the model saw only the
  first 1200 and invented test names (`test_apply_discount_invalid_percent`).
- **Expected:** document the limit in the `@tool` docs, make it configurable per tool, and warn the developer when
  a result is truncated.
- **Workaround:** per-item tool `get_failure(test_name)` returns < 1150 chars (unit-tested).

## <a id="f5"></a>F5 — Hidden `task_update` contract aborts the turn, reported as `completed`

- **Block:** execution (brain entry step / task context)
- **Repro:** `Agent(instructions=..., tools=[...]).run("Test the module at examples/pricing.py")`, fresh session.
  Run with `uv run python -m miniontest examples/pricing.py --trace-task-update`.
- **Actual:** the model sends
  `{"expected_revision": 0, "operation": "start", "user_quote": "Test the module at examples/pricing.py"}`
  → `ValueError: A new task requires an objective` → `task_entry.py:173` returns a *clarify* decision:
  `"I could not safely update the task conditions. Please restate the current task..."`. Zero tools run, yet
  `run.completed` / `finish_reason=stop` are reported and that text comes back as the answer
  (with `output_type`, it then surfaces as a confusing pydantic `json_invalid` error).
- **Root cause:** in `TaskContextUpdate` (`modules/brain/schemas/task_context.py`) `objective` is optional
  (`str | None = None`), so the JSON schema given to the model does not require it; only the Python validator
  (`updated_task_context`) requires it for `start`/`replace`. The model follows the schema and gets rejected.
- **Rates observed:** Groq gpt-oss-120b: 2/3, 4/5 and 2/3 fresh sessions refused in three runs.
- **Second trigger — long user messages:** the sidecar must quote the user message verbatim
  (`user_quote not in user_input`). With code blocks + pytest output in the message (~3–5k chars), 11/15 runs were
  refused on OpenAI gpt-4.1-mini.
- **Evidence:** run_id `5d5c32d301b84306951e3b53dde2c6e9`; metadata `llm_call_counts_by_purpose: entry=1, reflect=1, act=0`.
- **Suggested fix (any):** conditional schema (`operation in {start, replace}` ⇒ `objective` required); default
  `objective` to `user_quote`; fall back to the verbatim seed (already used when the sidecar is absent); accept a
  whitespace-normalized quote; expose `run_state="needs_clarification"` instead of `completed`.
- **Workaround:** one line in the instructions (*"In any task_update with operation start, always set objective"*),
  one-line user messages, and a retry with a fresh session. Result: 0 refusals in 40 benchmark runs on OpenAI
  gpt-4.1-mini. Not a controlled comparison: the 60–80% refusal rate without the hint was measured on Groq.

## <a id="f9"></a>F9 — Loop ends a multi-step task early; final text can claim unverified success

- **Block:** execution loop (act / closure judge), OpenAI gpt-4.1-mini
- **Repro:** one `Agent.run` with tools `read_source, write_test_file, run_tests, submit_report`, instructions
  ending in "call submit_report exactly once". 5/5 runs never called `submit_report`.
- **Actual:** run `ebd5983a525d498199a67fce8f9182b6`: read → write → run (pytest `1 failed, 4 passed`), then
  `tool_loop_termination_reason=model_final` (`act=4, judge=1`). Another run's final text said
  "All tests passed successfully" with no passing run behind it.
- **Expected:** a way to declare completion criteria ("must call X") that the closure judge enforces; final text
  that does not claim outcomes unsupported by tool results.
- **Workaround:** short single-purpose agent steps; Python checks each step's side effect; pytest provides the numbers.

## <a id="f8"></a>F8 — `output_type` is enforced only by parsing the final prose reply

- **Block:** typed output (`Agent(output_type=PydanticModel)`)
- **Repro:** with tools enabled and "Reply ONLY with a JSON object", after a successful loop the model
  (gpt-oss-120b) answered in markdown.
- **Actual:** `AgentOutputValidationError` after all the work was done. The text also starts with `"openminion: "`
  (F4), so even valid JSON needs the `_extract_json_object` fallback.
- **Expected:** native structured output or a forced final tool with the schema; re-ask once on validation failure.
- **Workaround:** a `submit_verdicts` tool plus a JSON-in-text fallback checked by code.

## <a id="f10"></a>F10 — "closure judgment unavailable" returned as the agent's answer

- **Block:** diagnostics / closure judge (OpenAI gpt-4.1-mini, ~1 in 5 runs during development)
- **Actual:** `result.text == "openminion: [act] closure judgment unavailable; turn marked unverified and stopped.
  Inspect the closure judge before retrying; earlier tool side effects may exist."`
- **Expected:** a typed state (`run_state="unverified"` + reason code) and a documented way to inspect the judge.

## <a id="f6"></a>F6 — Provider error messages leak the Groq organization id

- **Block:** provider error mapping (`ProviderError.message`)
- **Actual:** `RATE_LIMITED: ... Rate limit reached for model openai/gpt-oss-120b in organization org_XXXX ...` —
  the account id flows into logs, terminal recordings and demo videos.
- **Expected:** redact account identifiers in messages; keep them in `details`.
- **Workaround:** `redact()` masks `org_*` before printing.

## <a id="f7"></a>F7 — No backoff for per-minute token limits

- **Block:** provider retry policy
- **Actual:** each LLM call carries ~3.3k tokens of SDK context and one `Agent.run` makes ~7 calls, so on Groq free
  tier (8k TPM) the turn hit `RATE_LIMITED` mid-way, after the human had already approved a file write. Nothing resumes it.
- **Expected:** honor `retry-after` with a bounded wait, or expose `max_rate_limit_wait_s`.
- **Workaround:** wait 60 s and restart the step with a fresh session.

## <a id="f2"></a>F2 — `doctor --check-turn` retries a non-retryable 404 nine times

- **Repro:** config from F1, `openminion doctor --check-turn` → 9 × `POST /chat/completions → 404` in ~4 s.
- **Expected:** fail fast on 4xx (except 429). **Evidence:** request id `req_01m96fztf4et7t433exa272qf7`.

## <a id="f1"></a>F1 — Groq preset recommends a model the account cannot use

- **Repro:** `openminion setup --list-providers` → groq `Recommended models: llama-3.3-70b-versatile`;
  `openminion setup --provider groq --model llama-3.3-70b-versatile --no-chat --check-provider` →
  `HTTP 404: model does not exist or you do not have access to it`. Config is written anyway.
- **Suggestion:** validate the model against `GET /models` during setup and list valid options.

## <a id="f4"></a>F4 — `result.text` is prefixed with the agent name

- **Actual:** `result.text == "openminion: O arquivo hello.py contém 30 linhas."`
- **Expected:** only the model's answer; the speaker label in a separate field.

## <a id="f3"></a>F3 — `doctor` floods stdout with INFO logs

- **Actual:** ~70 INFO lines (tool registrars, alembic migrations) before the report.
- **Suggestion:** quieter default or `--quiet`.
