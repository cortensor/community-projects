# SDK Workflow — MinionQA

How MinionQA uses the OpenMinion 0.1.26 SDK, end to end.

## 1. Per-provider bootstrap

For each real provider (`echo`, `ollama`), MinionQA creates an isolated
work directory (`.minionqa-runs/<provider>/`) and runs
`openminion config init --provider <name>` there to produce
`.openminion/agents.json` — bare `Agent(...).run()` without that file
raises `ConfigManagerError` (see WHAT_WE_LEARNED.md #1). It then patches
`agents.json` programmatically:

- `agents.openminion.provider` — provider selection
- per-provider `model` (e.g. `qwen2.5:1.5b` for Ollama)
- `tool_call_strategy = "native"` for Ollama (the `fallback` default
  silently disables tool use on small models — WHAT_WE_LEARNED.md #3)
- raised timeouts for local CPU models: provider 300s, chat turn 600s,
  brain turn 900s (defaults abort every real turn — #4)
- proxy env vars cleared for the Ollama provider (#5)

## 2. Tools under test

Plain Python functions decorated with
`@tool(min_scope="READ_ONLY", idempotent=True)`: `add`, `multiply`,
`lookup_price` (fixture catalog), `apply_discount`, `count_words`.
Each tool body records `(name, args, result)` into a trajectory
recorder, giving an exact tool trajectory without SDK hooks.

## 3. Case execution

Each YAML case runs as
`Agent(instructions, tools, session_id=<unique per case>).run(prompt)`.
One `session_id` per case prevents cross-case pollution. The returned
`AgentRunResult` provides `text`, `session_id`, `run_id`, `thread_id`,
and `metadata` (`tool_calls_count`, `tool_errors`,
`llm_call_counts_by_purpose`, `brain_status`), which MinionQA copies
into every report for traceability. A crashed turn is recorded as a
case ERROR with the exception, never a harness crash.

## 4. Assertions and reporting

The recorded trajectory is diffed against the case's expectations:
expected calls as an ordered subsequence (or exact sequence), argument
subset matching with `{any}` / `{contains}` / `{regex}` /
`{approx, tol}` matchers, `min_tool_calls` / `max_tool_calls` bounds,
and `answer_contains` / `answer_not_contains` on the final text.
Failures name the divergence, e.g.
`expected tool call 'add' never happened | actual: (no tool calls)`.

Output: terminal report, `report.md`, `report.json`, and a
cross-provider consistency matrix when several providers run the same
suite. Exit code 0 only when every case passes on every provider.

## 5. Diagnostics

`openminion doctor --check-turn --json` (26 checks, exit 0 on our
setup) plus run metadata form the evidence surface. Committed real-run
evidence lives in `../evidence/` (echo full suite; echo vs Ollama
qwen2.5:1.5b matrix; two additional Ollama cases).

## 6. Harness self-test

`pytest` runs 18 unit tests (case loading, trajectory checker,
matchers, report rendering) with no model and no network. A scripted
`fake` provider replays each case's expected trajectory for demo
purposes and is labelled `scripted` in reports — never presented as a
model run.
