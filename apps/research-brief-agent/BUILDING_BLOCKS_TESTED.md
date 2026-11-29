# Building Blocks Tested

> **English summary.** This document records every OpenMinion 0.1 building block this
> project actually exercised (not read about), with the concrete observation that
> proved it worked — plus 9 reproducible issues we hit on Windows 11 / mainland-China
> network, each with the mitigation now shipped in code.

- SDK: `openminion==0.1.24`
- Python: 3.13.14 (CPython, Windows 11 x64)
- Model: `deepseek-chat` via the OpenAI-compatible provider
  (`base_url=https://api.deepseek.com/v1`, key injected from env, never in code)
- Evidence source: `logs/agent.log`, `openminion doctor`, `AgentRunResult.stats`,
  and the seven-part `demo.py` run recorded end to end

## 1. Blocks exercised

| Building block | How it is used here | Observed result |
|---|---|---|
| `Agent` (`openminion.api`) | `Agent(instructions=..., tools=[fetch_source, save_brief], config_path=..., session_id=...)`; work is driven by `agent.run(message, approval_callback=...)` returning `AgentRunResult` | 9 live LLM calls and 6 tool calls in the recorded run of 2026-11-28 (`input_tokens` 81,925, `output_tokens` 3,473, `cache_read_tokens` 32,640, `tool_errors` 2, `duration_ms` 49,995); `stats` fully populated (`llm_calls`, `tool_calls`, `tool_errors`, `cache_read_tokens`) |
| `@tool` decorator | `fetch_source` (`min_scope="READ_ONLY"`) and `save_brief` (`idempotent=True`); the runtime derives the JSON schema from the function signature + `Annotated` docs | 9/9 unit tests pass (six original + three added in v0.1.1 that cover the write-guard bypass cases); the runtime picked the right tool every time. One turn was blocked by the runtime guard and recovered on retry, so that run reports `tool_errors: 2` with 4–6 `tool_calls` depending on how many sources needed a retry |
| permissions / action policy | `min_scope` per tool + `approval_callback` gating the write action (anything outside the `briefs/` allow-list is denied and logged) | write tool paused for approval and was allowed; read-only tools ran without prompting |
| sessions | `session_id` pins one session; follow-up turns pass `thread_id` from the previous `AgentRunResult` | with only `session_id` a follow-up had no context; continuing `thread_id` let the model restate the previous turn verbatim (see issue 8) |
| memory | runtime `memory_v2` (on by default); facts/session summaries persisted in `.openminion/state/openminion.db`, recalled across turns via `thread_id` | second turn accurately recalled a figure produced in the first turn; `memory retention posture` check in `doctor` passes |
| diagnostics | `openminion doctor` (20 ok / 6 warn / 0 fail), project logger writing `logs/agent.log`, and `AgentRunResult.stats` | three independent evidence layers, all shown live in the demo recording |
| provider system | OpenAI-compatible provider pointed at DeepSeek; SDK identifies the vendor by hostname, key comes from `api_key_env` | all model calls were real (echo mode never used), no key material in any file under version control |
| tool result envelope | tools return the runtime's standard `{ok, verified, content, error, data}` envelope | error reasons reach the model intact (see issue 3) |
| freshness guard | `data.retrieved_at` (ISO timestamp) is returned with every fetched page | the run is no longer replaced by the guard's fallback sentence |
| `task_update` contract | the first tool call carries `{"operation": "start", "expected_revision": 0, "objective": ..., "user_quote": <verbatim quote>}` | the entry check stopped rejecting turns (see issue 5) |

## 2. Reproducible issues (all mitigated in code)

### 1. `curl_cffi` cannot load the CA bundle under a non-ASCII Windows path — error 77

On a Windows account whose home directory contains Chinese characters, `certifi`'s
`cacert.pem` cannot be opened by the native curl backend, so every Scrapling request
fails with `curl: (77)`. **Mitigation:** at import time copy the bundle to an ASCII
path and set `CURL_CA_BUNDLE` / `SSL_CERT_FILE` (`tools/fetch_source.py`).

### 2. DuckDuckGo unreachable from the target network

`curl: (28)` timeouts on DDG; Baidu / Sogou / 360 / Wikipedia time out as well.
**Mitigation:** source discovery uses the Bing China HTML endpoint, and every candidate
URL is checked against `robots.txt` before it is offered to the model.

### 3. `status: "error"` from a tool is rewritten to "Tool execution failed"

The real reason (e.g. "brief too short") never reaches the model, which then abandons
the whole task. **Mitigation:** return the runtime's standard envelope
`{ok, content, error, data}` — the model sees the reason and corrects itself.

### 4. Per-turn token budget is hard-coded at 100k

Fetching five long pages pushes the accumulated input past the limit and the runtime
answers with "decision context exceeded the available token budget".
**Mitigation:** truncate page text to 1,600 chars and cap a run at 3 successful sources.

### 5. Entry task-condition contract

If the model calls a tool before submitting `task_update(start)`, the runtime refuses
with "could not safely update the task conditions". This is model-behaviour jitter, not
a deterministic failure. **Mitigation:** the system instructions spell out the exact
call shape; `demo.py` retries once and reports the retry honestly instead of hiding it.

### 6. The Scrapling channel can fail wholesale while system `curl` still returns 200

After a burst of requests every `curl_cffi` call times out, yet `curl` succeeds.
**Mitigation:** two channels in `tools/http.py` — Scrapling first, system `curl` as
fallback, plus an on-disk page cache.

### 7. Extracted body text is dominated by navigation

Taking the first 1,600 characters of the page yields menu items. **Mitigation:** anchor
on the title, skip leading short lines (< 40 chars), prefer `<article>` / `<main>`.

### 8. A follow-up turn loses all context when only `session_id` is reused

Passing `session_id` alone is not enough: the second turn has no idea what happened in
the first. The working approach is continuing `AgentRunResult.thread_id` via
`agent.run(..., thread_id=...)`. This is barely visible in the docs but it is the key
to session continuity — verified by a follow-up that restated turn-one content exactly.

### 9. A third-party scraper's logs pollute the "run evidence"

Scrapling writes a full `ERROR` line on every internal retry, even though the retry
then succeeds through the fallback channel. In the demo the log tail looked like a
crash, and each failing host cost a full 15 s timeout (7 hosts ≈ 2 min).
**Mitigation:** (a) force `setLevel(CRITICAL) + disabled` *after* importing scrapling
(it resets its level on import); (b) remember "disproved" hosts for the rest of the
process and go straight to `curl`; (c) replace the retry noise with one INFO
conclusion (`scrapling unavailable at X, using system curl`). Demo runtime dropped from
6.5 min to 3.5 min.

## 3. Notes on reproducibility

- `python -m tests.test_tools` runs the 6 tool tests without touching the model
  (network-dependent tests skip themselves instead of failing).
- `python demo.py` is the single-command, zero-input demonstration and re-execs itself
  with the correct interpreter if `openminion` is missing from the current one.
- Secrets live only in `.env`, which `.gitignore` excludes; `git ls-files` contains no
  `.env`, and `git grep -nE "sk-[A-Za-z0-9]{20,}"` returns nothing.
