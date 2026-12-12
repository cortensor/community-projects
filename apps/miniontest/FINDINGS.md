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
| [F10](#f10) | 🟠 Medium | diagnostics | "closure judgment unavailable" returned as the agent's answer, with `run_state=completed` |
| [F6](#f6) | 🟠 Medium | errors / privacy | Provider error text leaks the Groq organization id |
| [F7](#f7) | 🟠 Medium | retries | No backoff on per-minute token limits; turn aborted after a human approved a write |
| [F2](#f2) | 🟡 Low | retries / doctor | A non-retryable 404 is classified as transient and retried (3 attempts) |
| [F1](#f1) | 🟡 Low | setup | Groq preset recommends a model the account cannot use; config written anyway |
| [F4](#f4) | 🟡 Low | result | `result.text` is prefixed with `"openminion: "` |
| [F3](#f3) | 🟡 Low | diagnostics UX | `doctor` prints ~70 INFO lines before the report |

## <a id="upstream"></a>Upstream status (maintainer triage on `dev`, 2026-12-07; follow-ups to 2026-12-09)

| Issue | Findings | Maintainer result | Status |
|---|---|---|---|
| [#1019](https://github.com/openminion/openminion/issues/1019) | F1, F2 | 404 retry confirmed (status kept, but retry admission ignores it); the preset model is unavailable to this account, not retired | Narrowed to 3 logical attempts; status-aware retry stays proposal-only |
| [#1020](https://github.com/openminion/openminion/issues/1020) | F6 | Confirmed with a synthetic 429: `org_*` survives in message and `upstream_message` | Context-based redaction rule proposed, awaiting review |
| [#1021](https://github.com/openminion/openminion/issues/1021) | F10 | Confirmed boundary: `brain_status=error` + `brain_working_status=active` maps to `completed`; mapping re-checked independently on current `dev` | Maintainer design hold; no open evidence request |
| [#1022](https://github.com/openminion/openminion/issues/1022) | F4 | Confirmed at the producing owner; valid JSON becomes unparseable. Maintainer independently reproduced that current console/interactive consumers cut unlabeled `Note:`, JSON and URL replies | Maintainer design hold; no open evidence request |
| [#719](https://github.com/openminion/openminion/issues/719) | F5 | Schema/validator distinction confirmed; `objective` must not be required globally (`cancel`/`update`) | Existing issue; root-cause data added |

All five reports were confirmed by the maintainer at source or component level; #1021 and #1022 were re-checked
independently on current `dev`. Provider, brain and core fixes are on hold upstream (proposals and evidence only),
so MinionTest keeps its workarounds.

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
- **Suggested fix:** an operation-aware schema in the same owner: `objective` required for `start`/`replace`,
  optional for `update` (keeps the current one), absent for `cancel`. `updated_task_context` stays the authority
  for state-dependent rules (revision, quote provenance, start vs replace, capacity). Making `objective` required
  for every operation would break valid `cancel`/`update` calls (maintainer, #719).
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

- **Block:** diagnostics / closure judge (OpenAI gpt-4.1-mini as judge)
- **Frequency:** 100 of 236 agent responses in the local session store (2026-12-06/07), counting all development
  and benchmark turns.
- **Actual:** `result.text == "openminion: [act] closure judgment unavailable; turn marked unverified and stopped.
  Inspect the closure judge before retrying; earlier tool side effects may exist."`
  In all 100 cases the judge call completed but its output failed validation (`judge_invalid_output`, `ValueError`).
  The structured facts are present (`error_code=act_closure_unverified`, `closure_reason_code=closure_judge_exception`,
  `finish_reason=error`, `brain_status=error`), but `brain_working_status` stays `active`. The gateway therefore
  reports `run_state=completed`, and `run.completed` is persisted with `has_error=0`.
- **Expected:** the run state reflects the failure using the existing structured facts, not answer text.
  The maintainer confirmed the `error` + `active` → `completed` boundary (#1021) and re-checked the mapping on current
  `dev`. A closure-only status change was ruled out: sibling error paths share the pattern, so the fix needs one
  producer/gateway outcome contract, and a `failed` label must not imply that an automatic retry is safe after earlier
  tool side effects. Upstream design hold.

## <a id="f6"></a>F6 — Provider error messages leak the Groq organization id

- **Block:** provider error mapping (`ProviderError.message`)
- **Actual:** `RATE_LIMITED: ... Rate limit reached for model openai/gpt-oss-120b in organization org_XXXX ...` —
  the account id flows into logs, terminal recordings and demo videos.
- **Expected:** redact account identifiers in the existing redaction owner, consistently across message, details,
  logs and traces, while keeping status, error code, request id and `Retry-After`. (Keeping an unredacted copy in
  `details` was rejected upstream: details reach the same surfaces.)
- **Evidence:** the local session store persisted the org id in 8 events (`turn.outcome`, `run.failed`) from 4
  rate-limited runs; the telemetry store had none, because it drops the `error` field.
- **Workaround:** `redact()` masks `org_*` before printing.

## <a id="f7"></a>F7 — No backoff for per-minute token limits

- **Block:** provider retry policy
- **Actual:** each LLM call carries ~3.3k tokens of SDK context and one `Agent.run` makes ~7 calls, so on Groq free
  tier (8k TPM) the turn hit `RATE_LIMITED` mid-way, after the human had already approved a file write. Nothing resumes it.
- **Expected:** honor `retry-after` with a bounded wait, or expose `max_rate_limit_wait_s`.
- **Workaround:** wait 60 s and restart the step with a fresh session.

## <a id="f2"></a>F2 — A non-retryable 404 is classified as transient and retried

- **Repro:** config from F1, `openminion doctor --check-turn`.
- **Actual (telemetry, trace `42bb3247…`):** one `entry` LLM call, 3 attempts (`max_retries=2`), each
  `PROVIDER_ERROR` 404. The retry events record `reason: provider_transient_error`. The same 3-attempt pattern
  appears in an ordinary chat turn, so it is not specific to `doctor`.
  (An earlier count of nine came from terminal `POST` lines; telemetry attributes only 3 attempts.)
- **Expected:** status-aware retry admission: 404 not retried, while 408/429/5xx, `Retry-After`, deadlines and
  fallback keep working. **Evidence:** request ids `req_01m96fzqgyev1s9fn8my06mq2e`,
  `req_01m96fzrwfeeqs4h5nqr5v41v6`, `req_01m96fztf4et7t433exa272qf7`.

## <a id="f1"></a>F1 — Groq preset recommends a model the account cannot use

- **Repro:** `openminion setup --list-providers` → groq `Recommended models: llama-3.3-70b-versatile`;
  `openminion setup --provider groq --model llama-3.3-70b-versatile --no-chat --check-provider` →
  `HTTP 404: model does not exist or you do not have access to it`. Config is written anyway.
  The 404 shows the model is unavailable to this account; it does not prove the model was retired.
- **Suggestion:** when the provider check fails, say clearly that the saved model is not usable with this account
  and list the models it can use. Whether setup should roll back the config or require a `/models` check is a
  separate contract decision upstream, and model listing alone does not prove inference access.

## <a id="f4"></a>F4 — `result.text` is prefixed with the agent name

- **Actual:** `result.text == "openminion: O arquivo hello.py contém 30 linhas."`
- **Expected:** only the model's answer; the speaker label in a separate field. The label already travels as
  `metadata.display_name`, so display layers can add it. A prefix stripper in the SDK would be unsafe, because a
  legitimate answer can itself start with `openminion:`. The reverse also holds: the CLI console and interactive views
  already strip a leading `word:`, so removing the label only at the producer would cut unlabeled replies such as
  `Note: ...`, JSON or URLs (reproduced by the maintainer, #1022). The fix needs a joint decision on producer and
  consumers; upstream design hold.
- **Source:** `_agent_response_from_postprocess` (`services/brain/post_execution/postprocess_response.py`).
  With `output_type=int`/`float` the prefixed reply fails validation; `BaseModel` only works because
  `_extract_json_object` scans past the prefix.

## <a id="f3"></a>F3 — `doctor` floods stdout with INFO logs

- **Actual:** ~70 INFO lines (tool registrars, alembic migrations) before the report.
- **Suggestion:** quieter default or `--quiet`.
