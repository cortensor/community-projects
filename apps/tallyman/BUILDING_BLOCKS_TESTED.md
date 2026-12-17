# Building blocks tested

OpenMinion `0.1.26` from PyPI, Python 3.12.11, Windows 11 (AMD64), with a Linux leg under WSL Ubuntu 24.04.
Models through an OpenAI-compatible endpoint (`custom-openai-compatible` preset): `minimax-m3-1-flash` by
default, also `minimax-m4`, `qwen3-coder-480b`, `kimi-k2-6`, `gpt-oss-120b`, `gemma-4-31b`. Every claim below
points at code in this repository or at a recorded run under `results/`.

| Block | Used for | Worked | Did not work / limits | Evidence |
|---|---|---|---|---|
| Agent execution | one `Agent.run_stream` turn per authoring attempt | long tool-heavy turns once budgets are configured | default per-turn caps end iterative work early and report it as `completed` (see WHAT_WE_LEARNED §1) | `src/tallyman/agent.py`, `results/*/diagnostics.json` |
| Delegation | `subagent(parent, …)` per issue under a parent "clerk" agent in `sweep`/`verify --delegate` | bounded child with its own tools, timeout and session | — | `agent.py:author_probe`, `sweep.py` |
| Tools | seven `@tool` functions closed over one issue (read thread, list/read/grep installed source, explore, trial-run, submit) | typed args, policy metadata, approvals | a tool name that normalises to a built-in is rewritten (#1035); we prefix ours `tally_` | `src/tallyman/tools.py`, `tests/test_tools.py` |
| Permissions | `min_scope`, `idempotent`, `dangerous`, `approval_callback` | READ_ONLY tools run unprompted; WRITE_SAFE+non-idempotent asks; our callback allows only the trial runner within budget and the submission | an approved `POWER_USER` tool is still denied with `missing_tool_scope` (new report); approval cannot grant scope | `tools.py:approval_callback`, `results/*/diagnostics.json → approvals` |
| Sessions | session per issue attempt `tallyman-issue-N-aK`; run/thread ids recorded | session store, run ids, thread ids | a follow-up message in the same session often gets the canned "restate the task" reply (#719, #870); config written by `setup` pins an absolute `storage.path` (new report) | `agent.py`, `config.py:retarget` |
| Models | provider-neutral config; Venice; `cortensor-portal` preset wired in `tallyman init` | same code on six models | model ids differ in protocol discipline (task_update, over-reading); see WHAT_WE_LEARNED §4 | `config.py`, `scratch` runs summarised in WHAT_WE_LEARNED |
| Cortensor Portal | `tallyman init --preset cortensor-portal` with `gemma4` and `oss-20b` | single requests with native tool calls in 15–19 s | no agent turn finished: router pool timeouts and HTTP 502 "Model returned a function that was not advertised" (request ids in WHAT_WE_LEARNED §10) | `results/portal/` |
| Streaming | `run_stream(on_delta=…)` | event kinds `PhaseStatus`, `tool_started`, `tool_completed`, `budget_event` recorded per attempt | — | `results/*/diagnostics.json → stream_kinds` |
| Diagnostics | `AgentRunResult.stats`, `metadata.llm_call_counts_by_purpose`, telemetry DB | precise per-purpose call counts and token totals | `metadata["model"]` reports `brain-orchestrator`, not the model that answered | `results/*/diagnostics.json` |
| Memory | not used by design | — | Tallyman keeps state in `results/` (the app owns its records, as the SDK guide recommends); automatic fact extraction is switched off to save one call per turn | `config.py:BRAIN_SETTINGS` |
| Skills | the procedure as `skills/release-acceptance/SKILL.md` | `openminion skill test` passes | `skill test` reports `recipe_step_count: 0` even for the bundled `hello` example | `skills/` |
| Tasks / scheduling | release watch | `tallyman watch` / `tallyman regress` re-run stored probes on new releases without a model | a scheduled daemon turn cannot call application `@tool`s in 0.1.26 (no released plugin authoring surface), so the watch loop lives in the app | `src/tallyman/watch.py` |
| Runtime config | `brain.adaptive_budget.mode=autonomous`, `brain.auto_fact_extraction.enabled=false`, budget env overrides | unattended turns no longer pause for a human "yes" | these switches are not in the SDK or turn-budget docs | `config.py`, WHAT_WE_LEARNED §1 |
