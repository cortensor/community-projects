# Building Blocks — OpenMinion 0.1.22 findings log

Project: GitHub Issue triage agent (Cortensor Hackathon #5).
Environment: Python 3.12.3, Linux, venv. SDK pinned `openminion==0.1.22`
(installed from PyPI; pulls pydantic 2.14.4, SQLAlchemy 2.1.9, httpx 0.29.0).
Phase 1 (2026-12-02): no real model key yet — everything below ran on the
built-in **echo** provider unless stated otherwise. Entries are factual:
what we ran, what happened, what we'd tell another builder.

## Install

- `python3.12 -m venv .venv && .venv/bin/pip install "openminion==0.1.22"` — clean
  install, ~90 s, no build failures.
- The wheel does **not** ship the `examples/` tree (checked
  `.venv/lib/python3.12/site-packages/openminion/` — no examples dir, no
  `tool_agent.py`). Examples live only in the GitHub repo; we fetched
  `examples/sdk/tool_agent.py` from `raw.githubusercontent.com` to follow its
  pattern. Worth knowing before you go looking inside site-packages.

## Import surface

- Quickstart check passes verbatim:
  `from openminion import Agent, ProviderError, TurnTimeoutError, tool; from openminion.api import RuntimeTurnHandle, TurnResponse`
  → `SDK 0.1.22 ready`. Root exports are small and exactly as documented.

## Config (`openminion config init --provider echo --force`)

- Writes a **project-local** `./.openminion/agents.json` plus SQLite state at
  `./.openminion/state/openminion.db` when run in a project dir. Good for
  reproducible per-project setups; we keep `.openminion/` gitignored.
- The generated config is large (~450 lines): every provider block, runtime
  tuning, security policy, tool-selection policy. Discoverable, but a new
  builder has to read a lot to find the three fields they actually set
  (agent → provider, provider → model, credential env name).
- Default agent id is `openminion`; `demo_mode: true` is set in the runtime
  block for the echo config.
- `security.secrets.redaction_posture` check confirms no inline API secrets
  are stored — credentials are referenced by env var name only. This matched
  how we want to run it (keys never in files).

## Doctor (`openminion doctor`, `openminion doctor --check-turn`)

- Plain doctor: `doctor: OK (ok=22 warn=3 fail=0)` over 25 checks.
- `--check-turn` additionally runs a real turn against the configured
  provider and reports `[OK] agent.turn_smoke: Agent turn smoke test succeeded`
  — with echo this passes, so the check-turn path is usable in CI for
  harness-only verification.
- The 3 warnings on a fresh echo config:
  1. `identity.bundle` — no identity profile for the default agent;
     remediation points at `openminion identity upsert ...`. We have not
     needed an identity profile yet.
  2. `security.untrusted_content.boundary_posture` — "External content
     surfaces are enabled and require explicit boundary wrappers." Directly
     relevant to us: a triage agent reads untrusted GitHub issue text, so we
     will wrap issue content explicitly before it reaches the model.
  3. `security.validate.summary` — warn=1 roll-up of the above.
- Doctor logs are verbose on stderr (lifecycle events as INFO lines);
  the `[OK]/[WARN]` summary at the end is the readable part.

## Agent facade + @tool (smoke_test.py, echo provider)

Pattern copied from `examples/sdk/tool_agent.py`: `@tool(min_scope="READ_ONLY",
idempotent=True)` on a plain function, `Agent(tools=[...], forced_tools=[...],
session_id=...)` as a context manager, `agent.run(..., timeout_seconds=60)`,
typed `except ProviderError` / `except TurnTimeoutError`.

What worked under echo:

- Config discovery from the project dir, session creation and persistence
  (`result.session_id` echoes back the explicit session id), clean runtime
  shutdown on context-manager exit.
- `AgentRunResult` is inspectable: `text`, `session_id`, `run_id`,
  `thread_id`, `stats` (`{'llm_calls': 4, 'tool_calls': 0, 'tool_errors': 0,
  'duration_ms': 593}`) and a large `metadata` dict (provider, model,
  termination reason, per-purpose LLM call counts). For a builder, `stats`
  alone is enough to assert "the tool actually ran" in tests — once a real
  provider is behind it.

What echo cannot verify — measured, not assumed:

- **The tool is never invoked under echo, even with `forced_tools`.** Our
  probe recorded `tool_invocations: []` and metadata
  `tool_calls_count: '0'`, `tool_loop_termination_reason: 'model_final'`.
  Echo returns the prompt back prefixed with `openminion: ` (e.g.
  `openminion: List the open issues for octo/demo`) without any model step
  that could emit a tool call. So `forced_tools` enforcement, tool argument
  generation, and tool-result handling are **all unverifiable until a real
  provider key lands**. Echo proves plumbing: config, storage, sessions,
  run/result objects. Nothing more.
- The internal orchestration still runs 4 stub "LLM calls" per turn
  (purposes: entry ×1, freshness_classify ×2, reflect ×1) at 0 tokens —
  visible in `metadata['llm_call_counts_by_purpose']`.

## Structured output (`output_type=` with a Pydantic model)

- Reachable offline, and the failure path works exactly as documented:
  echo's non-JSON reply fails validation and raises
  `AgentOutputValidationError` with the rejected text preserved on
  `exc.raw_text` (`openminion: Triage the open issues for octo/demo`).
  Our smoke test treats that as exit code 2, distinct from provider errors.
- Successful typed decoding is **not** reachable under echo (no model output
  to decode) — deferred to the first real-provider run.

## Error types

- `ProviderError` exposes normalized `.code` / `.message` (used in the
  example's handler). Under echo we could not trigger a genuine provider
  failure; the import and handler wiring are verified, the live trigger is
  deferred.
- `TurnTimeoutError` handler wired with `timeout_seconds=60`; not triggered
  under echo (turns complete in ~0.6 s).

## Sessions

- Explicit `session_id` is honored and returned on the result; state persists
  in the project-local SQLite DB across processes (doctor and the smoke test
  shared the same `.openminion/state`). Multi-run session continuity with a
  real model is still to be verified.

## Next steps / open questions

1. ~~First real-provider run …~~ — done in Phase 2 below (DeepSeek).
2. Apply the untrusted-content boundary wrapper doctor warns about before
   feeding real GitHub issue text to the model.
3. Decide whether the triage agent needs an identity profile
   (`identity.bundle` warning) or whether the warning is safe to leave.

---

# Phase 2 (2026-12-02): first real-model runs — DeepSeek provider

Setup: a second, project-local profile so the echo config stays intact.
`OPENMINION_HOME=$PWD/profiles/deepseek` (the config lands in
`profiles/deepseek/.openminion/agents.json`; runtime state is isolated
there too). The API key was injected into the process environment only —
never written to any file; the generated config stores `api_key: ""` plus
`api_key_env: "DEEPSEEK_API_KEY"` (verified by inspection). Model: the
preset's recommended flash model. Total real-model usage this phase:
4 agent turns + 1 one-token API probe. All runs bounded with
`timeout_seconds=120`.

## Setup (`openminion setup --provider deepseek --model deepseek-v4-flash --no-chat`)

- **Setup refuses to write a config without the credential in the
  environment**: `Setup failed: Missing credential for DeepSeek. Export
  DEEPSEEK_API_KEY or confirm local config storage interactively.` —
  unlike `config init --provider echo` in phase 1, which needed nothing.
  With the env var present, setup succeeds and makes **no** provider
  request ("Connection not tested").
- Setup does **not** create a top-level `providers.deepseek` block. It
  writes a `model_connections.deepseek` entry onto the default agent:
  adapter `openai` (OpenAI-compatible), `base_url:
  https://api.deepseek.com` (no `/v1` suffix — correct for DeepSeek),
  models `["deepseek-v4-flash"]`. A builder reading only the `providers`
  table (as the docs' config walkthrough suggests) will not find their
  provider there.
- `runtime.demo_mode` is `false` for this profile (was `true` for echo).

## Doctor --check-turn: a misleading PROVIDER_ERROR, root cause in httpx

- First attempt failed: `doctor: FAIL (ok=23 warn=3 fail=1)` with
  `[FAIL] agent.turn_smoke: … PROVIDER_ERROR: The configured model
  provider failed before it could return a decision (InvalidURL:
  Invalid port: ':1]'). Please retry or switch models.`
- Root cause is **not** the provider or the model. This VM's environment
  exports `NO_PROXY=localhost,127.0.0.1,::1,[::1],…`. Reproduced with
  bare `httpx 0.29.0` (OpenMinion's pinned version), no OpenMinion code
  involved: `httpx.Client().get("https://api.deepseek.com/models")` →
  `InvalidURL: Invalid port: ':1]'` — httpx's proxy handling chokes on
  the bracketed IPv6 entry `[::1]` in `NO_PROXY`. With
  `NO_PROXY=localhost,127.0.0.1` the identical client reaches the API
  (clean 401 without a key).
- Workaround used for everything below: launch with sanitized
  `NO_PROXY`/`no_proxy`. Doctor then passes fully:
  `doctor: OK (ok=24 warn=3 fail=0)`, `[OK] agent.turn_smoke`.
- Feedback: the doctor message ("retry or switch models") points at the
  two things that are *not* wrong. Surfacing the underlying exception
  chain (an `InvalidURL` from proxy-env parsing) in the finding text
  would have saved the diagnosis step.

## Model-id naming: preset says `deepseek-v4-flash`, API says `deepseek-flash`

- The installed preset (and the docs) name the model `deepseek-v4-flash`;
  the DeepSeek API's `GET /models` lists `deepseek-flash` (and
  `deepseek-v4-pro`).
- Verified directly (one-token probe): `POST /chat/completions` with
  `"model": "deepseek-v4-flash"` → HTTP 200, and the response's `model`
  field comes back as **`deepseek-flash`**. So the preset's id is
  accepted as an alias and canonicalized by the API — it works, but the
  three surfaces (preset/docs, `/models`, response payloads) disagree on
  the name, and nothing in OpenMinion's result objects tells you which
  id was actually served (see observability note below).

## Tool agent with a real model (smoke_test_real.py) — works end to end

Same script shape as phase 1, plus a side-effect probe inside
`fetch_issues` (it appends to a module-level list on every call):

- **The tool really runs now.** Probe after one run:
  `tool_invocations: [{"tool": "fetch_issues", "repo": "octo/demo"}]`,
  `stats.tool_calls: 1`, `tool_errors: 0`,
  `metadata.tool_calls_count: '1'`. `forced_tools` is honored: exactly
  one invocation, with model-generated arguments, and the final answer
  is grounded in the tool's return value (all three canned issues
  listed with correct labels). Termination reason `model_final`.
- Usage for that run (from `result.stats`): `input_tokens: 12290`,
  `output_tokens: 1471`, `cache_read_tokens: 256`, `llm_calls: 5`.
  Wall time 14.6 s (runtime-reported `duration_ms: 12080`). A bare
  one-token API call to the same endpoint takes ~2 s, so most of the
  latency is the runtime's own multi-call orchestration (entry /
  freshness / reflect passes), not the provider.
- Cosmetic quirk, also present under echo: the final text is prefixed
  with `openminion: ` (`openminion: Here are the open issues …`).

## Structured output: success path works, but the constraint is soft

- With the phase-1 instructions ("…report how many issues there are and
  how many are bugs"), the run **failed validation**: the model called
  the tool, then answered with a polished markdown triage report instead
  of JSON. `AgentOutputValidationError` was raised with the prose
  preserved on `exc.raw_text` (which also carried the `openminion: `
  prefix). The failure path behaves exactly as documented — but note
  that **no usage/stats are reachable on this path**: the exception
  carries only the raw text, so a failed structured run's token cost is
  invisible to the caller.
- Retry with an explicit JSON-only instruction ("reply with ONLY a JSON
  object of the form {\"total\": <int>, \"bugs\": <int>} — no markdown,
  no prose, no code fences") **succeeded**: `result.output` is a real
  `TriageSummary(total=3, bugs=1)`. Usage: `input_tokens: 19399`,
  `output_tokens: 2533`, `cache_read_tokens: 6016`, `llm_calls: 7`,
  wall time 24.2 s.
- Takeaway for builders: with the OpenAI-compatible DeepSeek adapter,
  `output_type=` behaves like prompt-level instruction following, not a
  hard decoding constraint — nothing stopped the model from answering
  in prose on the first attempt. Budget a validation-failure retry (or
  write JSON-only wording into the instructions) if you depend on
  typed output.

## Observability notes

- `result.metadata["model"]` is `"brain-orchestrator"` and
  `metadata["provider"]` is `"openai"` (the adapter) — neither the
  configured model id nor the provider preset name appears on
  `AgentRunResult`. The wire model id is only recoverable from the
  telemetry/state SQLite stores under the profile.
- `result.metadata["usage"]` is an empty dict; token totals live in
  `result.stats` and in `metadata`'s `total_input_tokens_used` /
  `total_output_tokens_used` / `total_tokens_used` keys. `stats` is the
  reliable one — it matched on both successful runs.

## Phase 2 verdict

Real tool-calling works end to end (forced tool invoked once, arguments
model-generated, result grounded). Structured output decodes correctly
when the instructions demand JSON explicitly; treat the constraint as
soft. Per-turn cost on the flash model is small (≈12–19k input /
1.5–2.5k output tokens) but latency is 15–25 s per turn because of the
runtime's internal call chain — plan demo pacing around that.

---

# Phase 3 (2026-12-02): the triage agent — built, live run blocked by a runtime truncation

Built `triage.py`: fetch (real GitHub API) → structured verdicts →
deterministic Markdown report → approval-gated save tool → local JSON
memory store. Offline suite: 15 unittest cases (parser incl. PR
filtering, verdict schema, report assembler, state store) — all pass
with no network and no model.

## GitHub API behavior (via the app's own code path, no model)

- `GET /repos/{repo}/issues` returns PRs mixed with issues (anything
  with a `pull_request` key); filtering is the caller's job.
- Filling a 10-issue cap for `openminion/openminion` needed 2 pages:
  page 1 (10 newest items) held only 6 issues + 4 PRs. Unauthenticated
  access worked fine from this environment.

## Approval API (verified in SDK source; live exercise still pending)

- `Agent.run(..., approval_callback=cb)` where
  `cb(tool_name, args, approval_id) -> bool` (`api/agent.py`).
- The `@tool` decorator docstring spells out the policy: a decorated
  tool with no `min_scope` is `WRITE_SAFE`; with `idempotent=False`
  (the default) "the default action policy asks for confirmation before
  it runs", and "Confirmations go to the turn's approval_callback".
  `min_scope="READ_ONLY"` tools run unconfirmed. Our
  `save_triage_report` is deliberately a plain `@tool()` so the save
  requires approval; `--yes` makes the callback auto-approve for
  scripted runs. Clean design — but our live run died before the save
  turn, so the end-to-end approval flow is **not yet live-verified**.

## The live run: two validation failures, root cause in the runtime

Command (DeepSeek profile, flash, `--yes`):
`triage.py openminion/openminion` — the CLI pre-fetch found 10 open
issues; the triage turn then failed `AgentOutputValidationError` on
both attempts (the built-in single retry included). Per our stop rule
we did not retry further. Evidence below is from the profile's
telemetry SQLite (`events` table), because — phase 2 finding again —
a failed structured run exposes no usage and no content anywhere else.

1. **The runtime truncates tool results before the model sees them.**
   Our `fetch_open_issues` returned all 10 issues in one JSON payload
   (~10 KB). The tool call itself succeeded (`tool.call.completed`),
   but the brain's closure gate recorded, verbatim: *"Execution facts
   show a single fetch_open_issues call whose payload was truncated
   after issue 922, so only one of ten issues has category, priority,
   rationale, needs_info, and a draft reply."* Attempt 2's gate:
   *"its payload was truncated after the first record"*. The model
   therefore only ever saw issue #922, honestly declined to fabricate
   the other nine verdicts, and neither final text validated against
   `TriageBatch`. A builder gets no signal that truncation happened
   unless they read closure-gate telemetry: the tool result looks
   successful from the API surface. **This is the single most
   consequential finding of the phase** — bulk tool results are
   silently lossy; tools must return small payloads.
2. **Freshness classification steers data-tool tasks oddly.** The
   entry classifier tagged the request `time_sensitive: true,
   needs_live_data: true, needs_sources: true, answer_mode:
   "browse_then_answer"`. On attempt 2 the final answer was a refusal:
   *"I couldn't provide a grounded current other answer because
   Missing exact-date evidence for an exact-date freshness answer.
   Please retry with live data available…"* — for a task whose data
   arrives through a tool, the freshness machinery frames the job as a
   current-events question and can refuse on those grounds.
3. **Retrying in the same session made it worse.** Attempt 1 (fresh
   session state) produced a 3,767-char answer that at least engaged
   with the fetched data; attempt 2, sharing the session, produced
   the 221-char refusal above. A failed turn's history poisons the
   retry. (Our v2 now gives every attempt and every run a fresh
   session id; durable memory lives in the JSON store, not the chat
   session.)
4. **Cost of the failure, from telemetry only:** 12 LLM calls,
   21,759 prompt + 6,842 completion tokens across the two attempts.
   `AgentOutputValidationError` still carries nothing but raw text,
   and the telemetry store redacts message content by policy
   (`turn.assistant` events show `"sensitive_content": "omitted"`),
   so attempt 1's raw text is unrecoverable after the fact — our v2
   persists every failed attempt's `raw_text` to `debug/` itself.

## Mitigations implemented (v2, offline-tested, NOT live-verified)

Per the stop rule we changed the design but did not burn more model
calls re-running it in this phase:

- **Chunked tools:** `fetch_open_issues` now returns a compact list
  (number/title/labels only); a new `fetch_issue(repo, number)` tool
  returns one issue at a time with a 500-char body excerpt — each
  tool result stays near the size the runtime demonstrably lets
  through (the first ~1.1 KB record survived truncation intact).
- **Fresh session per attempt and per run** (see 3 above).
- **Debug persistence** of failed raw texts (see 4 above).

## Phase 3 verdict

The product is built and offline-verified; the approval-gated save
and the no-new-issues second run could not be demonstrated live
because the triage turn never completed — blocked by the runtime's
silent tool-result truncation, the most valuable finding this project
has produced so far. `examples/sample-report.md` is therefore absent
on purpose: no live run, no report, nothing fabricated. Next step is
one live run of the v2 chunked design to confirm the fix end to end.

---

# Phase 3b (2026-12-02): live verification of the v2 chunked design — truncation fixed, format contract now the blocker

One live run of v2 against `openminion/openminion` (DeepSeek profile,
flash, `--yes`), per the phase-3 stop rule: the triage turn failed
validation on both attempts again, so we stopped — no save turn, no
second (no-new-issues) run, no retries. But the failure anatomy is
completely different from v1, and the chunked fix is verifiably
working. All evidence below is from the run's telemetry SQLite plus
the `debug/` raw texts the app now persists itself.

## The chunked design fixed the data-delivery problem — measured

- Payload sizes, re-measured locally through the app's own code path
  (no model): the compact `fetch_open_issues` result is **2,206
  bytes** for 10 issues; each `fetch_issue` result is **1,000–1,153
  bytes**. Compare v1: one ~10 KB bulk payload, truncated "after issue
  922" — i.e. after roughly its first ~1.1 KB record.
- Attempt 2's telemetry: **22 tool calls completed, 0 tool errors**
  (`fetch_open_issues` ×2, `fetch_issue` ×20 — ten issues fetched
  twice, once per closure-gate round). This time the closure gate
  raised **no truncation complaint**; its round-2 evaluation states
  verbatim: *"All ten in-scope issues were fetched and triaged from
  their live records; the closure answer supplies the required
  per-issue category, priority, one-line rationale, needs_info flag,
  and draft reply for each of 922, 918, 917, 915, 913, 912, 910, 909,
  907, and 905."*
- So the survival evidence now brackets the runtime's tool-result
  limit: individual payloads of **≤ ~2.2 KB pass through intact**;
  a single **~10 KB payload does not** (cut after ~1.1 KB). Where
  exactly between 2.2 KB and 10 KB the cutoff sits is still
  unmeasured — but per-issue chunking at ~1 KB sits safely under it.

## Attempt 1 died inside the runtime before any tool call

- The freshness classifier tagged the task `time_sensitive: true,
  needs_live_data: true, needs_sources: true, needs_exact_date:
  true, answer_mode: "browse_then_answer"` — same mis-framing as
  phase 3.
- Then a new event we had not seen before: **`brain.task_context.
  rejected`** with reason `invalid_or_missing_update`. The turn's
  entire output was the 119-char stub *"I could not safely update
  the task conditions. Please restate the current task and its
  required conditions."* — a runtime-generated refusal, not model
  output. 3 LLM calls (reflect / entry / freshness_classify), **0
  tool calls**. A builder watching only the exception sees a
  validation failure and learns nothing about any of this.

## Attempt 2 did the work — then failed on format and on the judge

- The model fetched all ten issues and produced a substantively
  strong triage (the gate's words). Round 1 of the closure gate
  rejected it for a *content* gap — no per-issue `draft_reply` —
  and said `continue`; the model re-fetched all ten issues and
  round 2 confirmed every required field present for all ten.
- Despite that, the text that finally reached the caller was a
  **Markdown report, not the requested JSON object** (4,715 chars,
  preserved at `debug/triage-raw-attempt2.txt`): a summary table
  with priorities and recommended actions — and, notably, *without*
  the draft replies the gate's round-2 text describes. The artifact
  the gate evaluated and the artifact the caller receives are not
  the same text.
- The turn then ended via `brain.closure_gate.invalid_structured_
  output` (completion_reason `act_adaptive_final_text`) and
  **`brain.fail_closed.judge_invalid_output`** — the judge phase
  itself raised a `RuntimeError` and the gate **failed closed**,
  discarding substantively complete work. The closure machinery
  iterates on prose quality (draft replies, groundedness) but never
  enforces the one contract the caller actually set: the
  `output_type=` schema. Combined with phase 2's finding — on this
  adapter the schema is a soft prompt-level constraint — a
  structured-output turn can do everything right and still raise
  `AgentOutputValidationError`.
- Cosmetic-but-telling: the emitted final text is suffixed with
  runtime scaffolding blocks (`<finalization_status>{…}` and
  `<pending_turn_context>{…}`) — internal bookkeeping riding along
  in the user-visible answer.

## Cost of the failed verification (telemetry only, as always)

- Attempt 1: 3 LLM calls, 5,966 input / 1,194 output tokens.
- Attempt 2: 16 LLM calls, 79,591 input / 23,162 output tokens
  (23,293 cached), 22 tool calls. The gate's continue-loop roughly
  doubled the work: 8 `act` calls and a full second fetch round.
- **Run total: 19 LLM calls, 85,557 input / 24,356 output tokens**,
  ~213 s wall. The successful phase-2 structured run cost 19,399 /
  2,533 — a failed structured turn here cost ~4.4× the input and
  ~9.6× the output of a successful one, and the caller still gets no
  usage on the exception path.

## Phase 3b verdict

The v2 mitigation is confirmed: chunked tools deliver complete data
to the model — the truncation blocker is gone. The live run still
cannot complete, now for two runtime reasons upstream of our code:
(1) the brain's task-context/freshness machinery can reject or
mis-frame a tool-driven task before it starts (attempt 1), and
(2) the closure gate + judge do not enforce the `output_type=`
schema and can fail closed on their own `RuntimeError` after the
model has done the work (attempt 2). Consequences, stated plainly:
the approval-gated save remains **not live-verified** (the save turn
was never reached), no state was marked, no report file exists, and
`examples/sample-report.md` remains absent on purpose. The
no-new-issues second run was not attempted: with an empty state
store it would simply re-run the full triage and spend more of the
user's API balance against a known-failing turn. A plausible next
step for a future phase: drop `output_type=` for the triage turn,
let the model answer in its natural format, and parse/validate
client-side — the gate already proves the content is complete; only
the envelope fails.

---

# Phase 4 (2026-12-02): verdicts return through a typed tool — the workflow completes end to end

Implemented the fix phase 3b pointed at, in its strongest form: the
triage turn no longer uses `output_type=` at all. Verdicts return
through a new typed tool, `submit_verdicts(verdicts:
list[IssueVerdict])`, whose argument is the `TriageBatch` schema; the
tool validates and stores the batch in-process, and the CLI assembles
the report from the stored verdicts with the existing deterministic
assembler. Offline suite grew to 20 tests (5 new: tool validation,
store replace semantics, args-model schema, assembler-from-store) —
all pass with no network and no model.

## Tool-argument schema enforcement HELD on DeepSeek — measured

- Run 1 (DeepSeek profile, flash, `--yes`, report path
  `examples/sample-report.md`): **exit 0 on the first attempt.**
  Exactly **12 tool calls: 1× `fetch_open_issues`, 10× `fetch_issue`,
  1× `submit_verdicts`** — the designed pattern, no closure-gate
  re-fetch round. All 10 verdicts arrived in the single submit call
  and passed schema validation first try (no tool-error retry was
  needed, though the channel now permits one: a malformed verdict is
  a tool error the model can see and fix, not a dead turn).
- The verdict set is exactly the ten issues phase 3b's closure gate
  enumerated (905, 907, 909, 910, 912, 913, 915, 917, 918, 922), and
  the rationales are grounded in the fetched records (e.g. #905's
  rationale names the code symbols from its body). The report —
  11,356 chars, sha256 `e37395762c96…`, verified byte-for-byte after
  the write — is committed as `examples/sample-report.md`: the first
  real sample report of this project.
- Cost: **8 LLM calls, 40,966 input / 10,421 output tokens, 86.7 s**
  for the triage turn. The failed phase-3b run cost 19 calls and
  85,557 / 24,356 for zero output — the working channel is also
  roughly half the price of the broken one, because the gate's
  continue-loop and second fetch round never happen.
- No freshness mis-framing and no `brain.task_context.rejected`
  this run: the turn went straight to tools. Task and instruction
  wording carries no date/freshness-triggering phrasing (checked
  before the run); whether that wording discipline is what kept the
  classifier quiet is one observation, not a proof.
- Corroboration from the target repo itself: its open issues #905
  ("brain: fail closed when the closure judge raises") and #909
  (forced_tools ending a turn with 0 tool calls) independently
  describe the failure family phase 3b hit. Our triage agent's first
  successful live run triaged the very bugs that had been blocking
  it.

## The approval gate moved from an agent turn into the CLI — deviation, logged

Phases 3/3b's design saved the report through a second agent turn
whose write tool was gated by the SDK's `approval_callback`. That
flow was never live-verified (the triage turn never survived to
reach it), and phase 4 replaces it: the CLI asks for approval
itself (`--yes` auto-approves for scripted runs) and writes the
file directly. Reasons, stated plainly:

1. An approval gate hosted inside an agent turn inherits the turn's
   failure modes. Phase 3b attempt 1 died in the runtime's
   task-context machinery with **0 tool calls** — a gate that can be
   silently unreachable exactly when the machinery misbehaves is
   not a reliable gate for the workflow's one irreversible action.
2. The old code's fallback had a real hole: if the save turn raised
   before invoking the tool, the CLI wrote the report directly with
   **no approval at all** (interactive mode included). The CLI gate
   cannot be bypassed that way: denial means nothing is written,
   issues are not marked triaged, and the report goes to stdout.
3. The model no longer copies ~11 KB of report text through a tool
   call (a mangling risk the old code had to hash-check after the
   fact); the CLI writes exactly what the assembler produced and
   verifies the bytes.

What is lost: the SDK's `approval_callback` is no longer exercised
by the shipped flow. It remains verified at source level (phase 3);
its live behavior is still an open question for the SDK, and the
trade was deliberate — a deterministic gate over a demonstrable one.

## One classification judgment call, flagged

`submit_verdicts` is declared `min_scope="READ_ONLY",
idempotent=True` although it mutates in-process state. Justification:
its only effect is the agent process's own memory — nothing leaves
the process, nothing persists — and the workflow's irreversible
action (the file write) sits behind the human gate. A stricter
reading ("any mutation is a write") would route a mid-turn approval
round-trip through `approval_callback` for a purely internal
hand-off; we judged that cost worse than the classification stretch,
and record it here so a reviewer can disagree with full information.

## Run 2: the no-new-issues path, live-verified at last

Same repo, state store from run 1: the CLI fetched the issue list,
found **0 new issues, exited 0 with zero model calls** (the early
return fires before any `Agent` is constructed; ~12 s wall, all of
it the CLI's own GitHub fetch). The memory behavior phases 3/3b
could never reach is now demonstrated on both sides: run 1 marked
all 10 issues in `triage-state.json`; run 2 spent nothing.

## Phase 4 verdict

The workflow is complete and repeatable end to end: chunked fetch →
typed-tool verdicts → deterministic report → human-gated save →
JSON memory. Every blocker from phases 3/3b is resolved by routing
around the runtime's weak points rather than through them: small
tool results (data in), tool-argument schemas (structure in), CLI
determinism (report out). Remaining known soft spots, all previously
logged and unchanged: `output_type=` is still soft on this adapter,
the freshness classifier can still mis-frame tool-driven tasks, and
a failed turn still exposes no usage on the exception path.
