# Building Blocks Tested — MinionHelp on OpenMinion 0.1.25

What was tested, what worked, and what did not. All entries verified live
on this VM (Python 3.12.3, `openminion==0.1.25`) unless marked read-only.
Full repro details: `minionhelp/probes.py` and `python minionhelp.py probe`.

## SDK surface used

| Building block | Result | Notes |
| --- | --- | --- |
| `pip install openminion==0.1.25` | ✅ works | Clean install in a fresh venv. |
| `openminion --version` → `0.1.25` | ✅ works | |
| `openminion config init --provider groq` | ✅ works | Writes the full default config; needs no key at init time (key comes from env at run time). |
| `Agent` + `@tool` (READ_ONLY, idempotent) | ✅ works | Lookup tools run without confirmation, as documented. |
| `Agent(output_type=Answer)` typed output | ⚠️ works on short turns, fails on long ones | Valid typed JSON on short questions (probe #773: `{"answer":"4",...}`). On long docs turns every model tested returned markdown instead of JSON — the schema is not shown to the model (#853, reproduced in practice). The CLI falls back deterministically (see README). |
| `forced_tools` | ⚠️ works, model-dependent | With `llama-3.3-70b-versatile` unavailable the run failed at the provider; with `openai/gpt-oss-120b` the forced tool was exercised in the smoke test. One early run returned an unrelated refusal-like text with forced_tools on — not reproduced in the later clean run; see WHAT_WE_LEARNED. |
| `session_id` continuity | ✅ works | Same session id across turns; a second user id isolates history (quickstart §4 behaviour confirmed in smoke runs). |
| `run_stream` + `on_delta` | ✅ works | Progress events stream to the callback while the model works. |
| `Handoff` to a peer agent | ⚠️ works, with a policy gate | Delegation runs; the delegated turn completed but returned a policy confirmation ("Policy confirmation required... Risk: write... Reason: UNKNOWN_REVERSIBILITY") the operator must answer. The Handoff API exposes no per-leg timeout/approval control — bounds apply only to the outer run (probe #774). |
| `thread_id` resume (approval path) | ✅ works | A run paused for approval resumes with `run(decision, thread_id=...)` per quickstart §5. Note: `thread_id` is also present on completed runs, so the CLI detects "pending" via `run_state`, not via `thread_id` alone. |
| `approval_callback(tool_name, args, approval_id) -> bool` | ✅ works | Fires synchronously; returning False denies the tool. |
| `TurnTimeoutError` / `ProviderError` | ✅ works | Surfaced with code + message; the CLI prints them and exits non-zero. |
| `APIRuntime.from_config_path` + `run_turn` | ✅ works | Lower-level draft path returns a dict with `body` / `metadata` / `stats` (see `minionhelp/draft.py`). |
| `subagent()` bounded child agents | ⏭️ not exercised | Left out of scope; the Handoff peer covers delegation for this build. |
| Echo provider (`openminion config init --provider echo`) | ✅ works | Boots the runtime and config/storage; cannot prove model-selected tool use (docs say so explicitly). |

## Providers

| Provider | Result | Notes |
| --- | --- | --- |
| Groq (`groq`, `GROQ_API_KEY`) | ✅ works | Model `openai/gpt-oss-120b` verified live. The documented default `llama-3.3-70b-versatile` is **gone** — Groq returns 404 "model does not exist" (see WHAT_WE_LEARNED). |
| Groq via httpx + VM egress proxy | ⚠️ works after a fix | httpx raises `InvalidURL: Invalid port: ':1]'` on the stock `no_proxy` list (IPv6 bracketed entries). MinionHelp sanitises `no_proxy`/`NO_PROXY` at startup — see `minionhelp/auth.py`. |
| OpenRouter (`openrouter`, `OPENROUTER_API_KEY`) | ⚠️ works, model-dependent | Wired in (`--provider openrouter`, default model `nvidia/nemotron-3-ultra-550b-a55b:free`). Tested live 4 Dec: first failed on provider selection — the SDK reads the provider from the config's default agent, not from `Agent(model=...)` (fixed in `ensure_config`, see WHAT_WE_LEARNED #5). Then Nemotron 3 Ultra returned a good markdown answer but not the typed JSON, failing validation twice — dropped for the demo (see WHAT_WE_LEARNED #6). |
| Cortensor Portal (`cortensor-portal`) | ⏭️ not attempted | Docs warn it is experimental/slow with no auto-retry; access is Discord-coordinated. Not needed for the core score. |
| Cortensor Router (`cortensor-router`) | ⏭️ not attempted | Needs a local router on 127.0.0.1:8080; not available on this VM. |

## Tools built for this project

| Tool | Scope | Result |
| --- | --- | --- |
| `search_docs` | READ_ONLY, idempotent | ✅ deterministic keyword search over the 42-page snapshot; ranked, tested (31 pytest tests). |
| `fetch_doc` | READ_ONLY, idempotent | ✅ live re-fetch with browser UA; truncates at ~4000 chars. |
| `check_version` | READ_ONLY, idempotent | ✅ reports installed version + versions named in docs (drift detection). |
| `check_config` | READ_ONLY, idempotent | ✅ reports key presence as set/unset only — values never leave the process. |
| `draft_issue` | WRITE_SAFE (confirmation required), not idempotent | ✅ returns draft text only; gated by `approval_callback` + thread resume. Nothing is ever filed. |

## Known-issue repro probes (0.1.25)

Run with `python minionhelp.py probe`. Live run 2026-12-04 on Groq
`qwen/qwen3.8-27b` (full results in WHAT_WE_LEARNED.md):

- **#773 telemetry 0 tokens — NOT reproduced.** Real tokens reported
  (input 8581, output 252, 3 LLM calls).
- **#804 >12k-char canned response — undecided.** Groq 413 before any
  model decision (provider limit, not the SDK).
- **#852 approval exceptions swallowed — undecided.** The turn failed at
  task-context entry first; the validation error itself propagated loudly.
- **#853 schema not shown — reproduced in practice.** Markdown instead of
  JSON on long turns across all models; valid JSON on short ones.
- **#774 Handoff bound/approve — observed.** Delegation works but pauses
  for a policy confirmation; no per-leg timeout/approval in the API.
