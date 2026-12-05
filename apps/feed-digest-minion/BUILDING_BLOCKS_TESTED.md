# Building Blocks Tested

Project: **feed-digest-minion** — an agent that turns RSS/Atom feeds into a
Markdown digest that is only written to disk after a human approves it.

Environment for every result below: `openminion==0.1.25` (PyPI), Python 3.12,
provider = local **Ollama 0.40.21** with **qwen2.5:3b** (fully offline, no API
key, no cost), 4-core CPU-only sandbox (~8 GB RAM). Config produced by
`openminion setup --provider ollama --model qwen2.5:3b --no-chat`, then tuned
as noted. Every claim below comes from a logged run (`run1`–`run9`) or a CLI
invocation during development; nothing is aspirational. (Runs are numbered
1–10 in §10.)

## 1. Agent execution (`Agent`, `agent.run`) — WORKS, with sharp edges

- Basic loop works: `Agent(agent_id=..., instructions=..., tools=[...],
  forced_tools=["list_items"], session_id=...)` + `agent.run(task,
  approval_callback=..., timeout_seconds=...)` ran multi-step tool workflows
  end to end and produced a real digest file (run 5; see `examples/`).
- A trivial "say hello" turn through the full runtime took **264 s** on this
  CPU (3 provider calls, 5,892 input / 135 output tokens per
  `AgentRunResult.stats`). The runtime makes several internal calls per turn;
  budget accordingly.
- Failure surfaces are inconsistent: provider timeouts raise
  `TurnTimeoutError`/`ProviderError`, but two other failure modes return as
  **normal successful replies** (see §7 and §8). `result.text` alone cannot be
  trusted; we judge completion by the tool's side effect (file exists).

## 2. Custom tools + action-policy scopes — WORKS as documented

Three tools defined with `@tool` in `digest_minion/tools.py`:

| Tool | Declaration | Observed behaviour |
| --- | --- | --- |
| `list_items` | `@tool(min_scope="READ_ONLY", idempotent=True)` | Called without any approval prompt in every run. |
| `get_item` | `@tool(min_scope="READ_ONLY", idempotent=True)` | Same; available to the model (it mostly relied on `list_items`, which already carries summaries). |
| `save_digest` | bare `@tool()` (write) | **Every** call routed through `approval_callback` before executing, in interactive and auto modes (logs show `[approval] ...` lines). |

The scope split is the single most useful design primitive in the SDK for a
"agent proposes, human disposes" workflow: reads flow freely, the one write
is gated, and the gating needed no code beyond *not* declaring the write tool
read-only.

## 3. Approval callback (`approval_callback`) — WORKS; mind the clock

- Signature `approval_callback(tool_name, args, approval_id) -> bool` worked
  in interactive `input()` mode and in `--auto-approve yes` mode.
  `--auto-approve no` was configured for two runs (6, 7), but those turns
  never reached the tool call (guardrail refusal / turn timeout), so a live
  denial was not captured; the deny branch is the same callback returning
  `False`, and the app's no-save/no-state-change behaviour on missing
  approval was verified in every failed run.
- Interactive mode printed the tool name and an args preview, waited for the
  operator, and honoured the answer.
- **Gotcha (run 8):** the approval wait counts against the turn's time
  budget. The operator approved ~2 s after the prompt, but the budget expired
  in the same seconds and the approved `save_digest` call **never executed** —
  no file, and from the app's side it was indistinguishable from a denial.
  Interactive approvals near a budget boundary can be silently dropped.

## 4. Providers / models (`openminion setup`, provider presets) — WORKS

- `setup --provider ollama --model qwen2.5:3b --no-chat` generated a working
  project config in `./.openminion/agents.json` non-interactively.
- The `echo` provider was used only to verify plumbing offline; all real runs
  used the Ollama preset against `http://127.0.0.1:11434`.
- Provider config resolution has a trap: setting `timeout_seconds` inside the
  connection's `provider_config_overrides` did **not** change the effective
  request timeout (server log showed requests still dying at exactly 60 s).
  The value that worked was the top-level `providers.ollama.timeout_seconds`.
  (Details in WHAT_WE_LEARNED.md.)

## 5. Sessions & continuity — WORKS; context growth is real

- Multiple `agent.run()` calls on one `Agent` with a fixed `session_id`
  share context: our follow-up question ("which single item matters most?")
  was answered about the digest saved earlier in the same session, and
  continuation turns could refer to items listed in the first turn.
- Reusing one session across many runs made every provider call slower as
  history accumulated (same-session calls grew from ~1 min to ~6 min; a
  continuation turn eventually died on its time limit). We added a
  `--session` override and use fresh sessions for unattended runs.

## 6. Diagnostics (`openminion doctor`, `agent-check`) — PARTIALLY HELPFUL

- `doctor --check-turn` and `agent-check --json` both detected the broken
  provider call during the NO_PROXY incident, but reported only a wrapped
  `PROVIDER_ERROR` message. The actual cause (`InvalidURL: Invalid port:
  ':1]'`, from a bracketed IPv6 entry in `NO_PROXY`) required manual digging;
  the surfaced cause chain ended in a misleading "no running event loop"
  context. Verdict: good smoke test, weak root-cause tool.
- `doctor` also emits a generic untrusted-content warning that fires
  regardless of the actual content — easy to learn to ignore, which is a
  shame.

## 7. Timeout layers — FIVE knobs, poor discoverability

Observed interacting limits (defaults): provider request 60 s
(`providers.<name>.timeout_seconds`), `runtime.chat_turn_timeout_seconds`
90 s, `runtime.brain_turn_timeout_seconds` 300 s,
`gateway.api_turn_timeout_seconds` 45 s, env `OPENMINION_TURN_TIMEOUT_SECONDS`,
plus `run(timeout_seconds=...)`.

- Run 3 died on the **300 s brain budget**: reply text was
  "Stopped: turn time limit reached (300s/300s)" — returned as a normal
  reply, not an exception. Neither `run(timeout_seconds=1500)` nor the env
  var extended it; editing `runtime.brain_turn_timeout_seconds` in
  `agents.json` did. (This matches upstream issue #770.)
- The provider-timeout failure message is a generic
  `TIMEOUT: ollama request timed out` naming neither the request nor the
  limit that fired.

## 8. Freshness guardrail — THE reliability blocker for this use case

- Run 2 (prompt contained "today" + an explicit date) was intercepted by the
  runtime's freshness gate and returned, as a **normal completed reply**:
  "I couldn't provide a grounded current news answer because Missing
  live-data evidence for a freshness-sensitive answer…" The model never
  called a tool. (Same behaviour as upstream issue #870.)
- We rephrased the task to be freshness-neutral (items are
  application-provided source material; no date/"today" framing). That
  helped sometimes but did **not** eliminate the gate: of the subsequent
  substantive main turns, 2 completed and 3 were refused (runs 4/5 vs
  6/8/9). A same-session continuation turn ("you have not saved anything;
  call the tool") got past the gate in run 8 and reached `save_digest`.
- There is no config flag we could find to scope the gate to
  application-provided data, and the refusal is indistinguishable from a
  genuine answer without checking side effects.

## 9. Config discovery — WORKS, one sharp edge

- Project-scoped config resolution from the current working directory is
  predictable; running from another directory raises a clear
  `ConfigManagerError` saying no config was found. Good error.
- The `.openminion/` tree the quickstart creates is heavy: multiple SQLite
  databases (identity, state, telemetry, policy, ops, retrieve) for a
  three-tool app. Telemetry is local (SQLite on disk); the only automatic
  outbound call we observed in the SDK is a PyPI version check.

## 10. Application-side blocks we built on top (for completeness)

- Feed fetching/parsing (stdlib RSS/Atom), GUID dedupe state with atomic
  save, "mark seen only after an approved write" semantics: covered by 7
  offline unit tests, all passing (`python -m pytest`).
- Failure-semantics property held in **every** failed run above (timeout,
  refusal, interruption): no digest file written ⇒ no items marked seen.
  Verified by inspecting `state.json` after each run.

## Run log index (all times UTC, 2026-12-05)

| Run | Setup | Outcome |
| --- | --- | --- |
| 1 | provider timeout still 60 s | Provider TIMEOUT mid-turn; no file, nothing marked seen |
| 2 | timeouts fixed | Freshness-guardrail refusal as a normal reply; no tool calls |
| 3 | freshness-neutral prompt | Brain budget stop at 300 s, as a normal reply |
| 4 | brain/chat budgets raised | Model listed items, narrated a plan, turn ended without saving |
| 5 | + continuation turns | **`save_digest` executed, digest written**; turn then timed out during wrap-up (pre-fix code disowned the file — bug found & fixed) |
| 6 | deny mode, shared session | Guardrail refusal; continuation turn timed out (bloated session) |
| 7 | deny mode, fresh session, 6 items | Main turn timed out at 1500 s before reaching the tool |
| 8 | interactive approval, recorded | Guardrail refusal → continuation turn reached `save_digest` → operator approved → budget expired before execution; no file |
| 9 | auto-approve, fresh session | Guardrail refusal; continuation turn timed out at 1500 s |
| 10 | auto-approve, fresh session, 2400 s budgets | Killed mid-turn by an infrastructure restart of our sandbox; no file, no state change |
