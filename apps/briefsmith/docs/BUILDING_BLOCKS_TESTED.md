# Building Blocks Tested — BriefSmith

# OpenMinion SDK feedback — BriefSmith (Cortensor Hackathon #5)

Environment for everything below: `openminion 0.1.23` from PyPI, Python
3.12.3, Linux VM (shared vCPU, ~6 GB RAM). Providers exercised: echo,
Ollama (`qwen2.5:1.5b`, local, no key), OpenRouter (up to the credential
boundary). Every claim below comes from a run or a source file I actually
executed or read during this build; where a behaviour is known only from
documentation or config inspection — not from a live observation — it says
so.

---

## Building blocks tested
— Building Blocks Tested

| Building block | How I exercised it | Result |
| --- | --- | --- |
| Install (`pip install openminion`) | Fresh venv, `requirements.txt` pins `openminion==0.1.23` | ✅ Worked first try; `openminion --version` reports 0.1.23 |
| `openminion config init --provider echo` | Wrote a project-scoped config with `OPENMINION_HOME`/`OPENMINION_DATA_ROOT` pointed at the project | ✅ Config + state DB created under `./.openminion/` exactly as expected |
| Echo provider | Full `briefsmith.py` run, topic "Cortensor" | ✅ End-to-end plumbing proven (fact layer → `Agent` → tools registered → session persisted → output file written). Echo returns the prompt back, so it validates wiring, not reasoning |
| `openminion setup --list-providers` | Listed all 8 presets | ✅ Clear table (provider, credential env var, endpoint, recommended models) |
| `openminion setup --provider openrouter … --no-chat` without a key | Ran with `OPENROUTER_API_KEY` unset | ✅ Fails cleanly and actionably: "Missing credential for OpenRouter. Export OPENROUTER_API_KEY or confirm local config storage interactively." No partial config written |
| `openminion setup --provider ollama --model qwen2.5:1.5b --no-chat` | Against a local Ollama 0.40.16 server | ✅ Config saved with `base_url: http://127.0.0.1:11434`. Note: setup does not test the connection ("Connection not tested; no provider request was made") |
| `openminion doctor` / `doctor --check-turn` | Ran both | ✅ Rich security/config report (one WARN: untrusted-content boundary posture). The `--check-turn` output is long; the actual turn verdict is easy to miss in the tail |
| Python API: `Agent` context manager, `agent.run()` | Used in `briefsmith.py` with `instructions`, `tools`, `session_id` | ✅ Result exposes `.text` and `.session_id`; `ProviderError` is raised as a typed exception I could catch and map to an exit code |
| Custom tools via `@tool(...)` | Two read-only tools (`lookup_wikipedia`, `fetch_page_text`) with `min_scope="READ_ONLY"`, `idempotent=True`, `tags=("read_only",)` | ⚠️ Registration and offering verified; **invocation not observed** — in the successful Ollama run the turn outcome records `tool_request_count=0`. The 1.5B model answered from the facts already in the prompt |
| Provider abstraction | Same script, three configs (echo / ollama / openrouter boundary) | ✅ Zero code changes between providers; model/provider live entirely in `agents.json` |
| Durable sessions + state store | Re-ran with the same session id across attempts; inspected `.openminion/state/openminion.db` (SQLite) | ✅ Sessions, messages, and per-turn outcome events persist locally. Failed turns keep their full error (e.g. the `PROVIDER_ERROR` detail) — excellent for post-hoc debugging. Side effect: reusing one session id across retries stacks duplicate inbound messages into the context |
| Action policy (config) | Read the generated `action_policy` via `config show` | ℹ️ Defaults: `default_action: "require_confirm"`, `allow_read_only_without_prompt: true`, mode `auto`. This is why the tools declare `min_scope="READ_ONLY"` explicitly. (Config-level verification; no live confirmation prompt was triggered in my runs) |
| Memory capture | Observed `memory.capture.result` events after turns | ℹ️ Capture ran and reported `succeeded_no_output` for my prompts; `memory_records` stayed empty. It costs a model request per turn even when it extracts nothing |
| Cortensor Portal provider | Present in presets (`cortensor-portal`, `CORTENSOR_API_KEY`, `https://api.cortensor.app/v1`, recommended model `oss-20b`) | ⏸️ Not tested — needs an API key I did not have. Listed for completeness |

Runs that produced the table (all 2026-11-20): echo run ✅; two Ollama runs
❌ `TurnTimeoutError` at the default 90 s; two Ollama runs ❌
`PROVIDER_ERROR … InvalidURL: Invalid port: ':1]'` (proxy environment —
finding 2 below); final Ollama run ✅ completed in 3 min 16 s after raising
the turn timeout, producing a structured brief (with the small-model
quality caveats in finding 7).

---
