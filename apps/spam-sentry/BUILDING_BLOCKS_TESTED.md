# Building Blocks Tested

Setup: `openminion==0.1.26` from PyPI, Python 3.14 on Ubuntu (WSL2), provider `ollama`, model `qwen2.5:3b` (Q4, about 1.9 GB) running on a Windows laptop CPU. No hosted API, no key.

| Building block | How Spam Sentry uses it | Result |
|---|---|---|
| `openminion.Agent` facade | One agent per run, `instructions=`, `config_path=`, `session_id=` | ✅ works; context manager closes cleanly |
| `@tool(min_scope="READ_ONLY", idempotent=True)` | `triage_repo`, the only tool | ✅ ran without a confirmation prompt, as documented |
| `forced_tools=["triage_repo"]` | Makes the first step the tool call | ⚠️ honoured by Ollama most of the time; not a guarantee (see 2, 3) |
| `AgentRunResult` (`text`, `run_id`, `session_id`, `stats`, `metadata`) | Report footer: run id, model calls, attempt; success check uses `metadata["brain_status"]` | ✅ rich; ⚠️ failures arrive as `text` (see 4) |
| Providers: `echo` | Credential-free tests in CI | ✅ for wiring; ⚠️ never calls tools (see 1) |
| Providers: `ollama` | Real model runs | ✅ after setting `base_url`, `model`, `timeout_seconds` |
| `openminion config init --provider …` | Project-scoped `.openminion/agents.json` | ✅ |
| Sessions and memory | One fresh session per run | ✅; ⚠️ a dangling memory record is logged on every run (see 5) |
| Runtime closure judge | Not called directly; runs after every turn | ⚠️ main failure source on a 3B model (see 4) |

## Measured reliability

`tools/reliability.py 10` runs 10 single-attempt turns on `examples/synthetic.json`. We ran it twice: batch 1 with the full item list in the tool output, and batch 2 with totals plus flagged items only and a fresh session per run. Raw output is in [`runs/`](runs/).

| Outcome of one turn | Batch 1 | Batch 2 | Total |
|---|---|---|---|
| Usable reply (tool ran, summary written) | 4 | 5 | 9 / 20 |
| Closure-judge error returned as reply text | 5 | 4 | 9 / 20 |
| No tool call (freshness refusal or skipped) | 1 | 1 | 2 / 20 |
| Median time per turn | 34 s | 26 s | |

Spam Sentry retries up to 4 turns by default. If every turn fails, it still writes the report from the tool's own table, with a note that no agent summary is available. The table never depends on the model.

## Findings

1. **`echo` provider ignores `forced_tools`.** `Agent(tools=[t], forced_tools=["t"])` with `config init --provider echo` completes with `run_state="completed"` and `stats["tool_calls"] == 0`. The reply echoes the prompt.
   - Expected: either the forced tool runs, or the result says it was skipped.
   - Effect: you cannot test tool wiring offline. Repro: `tests/test_agent.py::test_echo_run_calls_tool`.
   - Upstream: independently reported in [openminion#934](https://github.com/openminion/openminion/issues/934) (0.1.24); we confirmed it on 0.1.26 there.
2. **The freshness check can override `forced_tools`.** The first prompt was "Triage the newest 8 issues and pull requests in example/repo." Within 3 tries, 1 turn made no tool call and replied "I couldn't provide a grounded current general answer because Missing live-data …". The word "newest" seems to make the request read as a live-web question.
   - Expected: a forced tool runs before any freshness refusal. The tool *is* the live data.
   - Workaround: word the request as a task on a named tool ("Use triage_repo on … then summarize").
   - Upstream: same shape as [openminion#909](https://github.com/openminion/openminion/issues/909) (we added our data there) and [openminion#726](https://github.com/openminion/openminion/issues/726) (freshness refusal on local tasks, qwen2.5:7b).
3. **Even with the new wording, 2 of 20 turns ended with no tool call** (see table).
4. **Closure-judge failures become the reply text.** 9 of 20 single turns on `qwen2.5:3b` ended with `text` = "[act] closure judgment unavailable; turn marked unverified and stopped …". In these turns `run_state` was `completed` and `metadata["brain_status"]` was `error`. The cause is the judge's structured output (`ClosureJudgment`) failing validation on a small model.
   - Ask: put a clear status on the result (`run_state="unverified"` or an exception), and offer a config switch to run the judge on another model, or to skip it for read-only turns.
   - Upstream: independently reported in [openminion#1021](https://github.com/openminion/openminion/issues/1021) (gpt-4.1-mini, about 1 in 5 runs); we added our 20-turn numbers there. Multi-agent shape: [openminion#1130](https://github.com/openminion/openminion/issues/1130).
5. **A dangling memory record.** After a few runs in one project folder, each later run logged `context selection credit failed id=mem_16301ca34d01: record not found` up to 5 times. The same id appeared even with a fresh `session_id`, so the agent's memory index points at a record that is no longer stored. It never failed a run.
   - Spam Sentry uses a fresh session per run anyway, because a triage should not carry memory from an earlier snapshot of a repo.
   - Upstream: no matching issue found (searched "context selection credit", "record not found", "credit failed" on 15/12/2026).
6. **The reply text is prefixed with the agent name** (`"openminion: …"`) for both `echo` and `ollama`. Apps that show `result.text` have to strip it.
   - Upstream: independently reported in [openminion#1022](https://github.com/openminion/openminion/issues/1022) (0.1.25, breaks `json.loads`).
7. **Small-model behaviour (not an SDK bug, but worth a doc note).** Given the full item list, `qwen2.5:3b` miscounted items, mixed up issues and PRs, and finished cut-off titles with words that were not in them.
   - What fixed it: the tool returns totals plus only the flagged items. Items labelled "ok" are counted, never shown to the model.
