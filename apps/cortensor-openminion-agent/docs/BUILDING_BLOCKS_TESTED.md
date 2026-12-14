# Building Blocks Tested

OpenMinion 0.1.25, tested 9 Dec 2026. "Worked" means verified by a real
run; "not yet proven live" means the code path is wired but the live
model turn was blocked (see README status).

## Used and working

- **Agent facade (`openminion.Agent`)** — `Agent(instructions=...,
  output_type=..., config_path=..., agent_id=..., tools=[...],
  session_id=...)` constructs and runs; config errors surface clearly
  (e.g. an unknown provider id is rejected with the list of valid ids).
  Verified by a full live turn on 9 Dec 2026 (search → brief → closure).
- **`@tool` decorator** — `@tool(min_scope="READ_ONLY", idempotent=True)`
  registers plain Python functions as tools. Both custom tools were
  called in live turns and returned real results; dict returns are
  passed through to the model and to the freshness verifier.
- **Config file (`agents.json`)** — top-level `providers` block plus
  per-agent `provider_config_overrides` load correctly. The working
  pattern for a custom OpenAI-compatible endpoint is provider `"openai"`
  with a `base_url` override (mirrors the documented MiniMax setup).
- **Custom web tools (stdlib only)** — `search_web` parses Bing HTML
  results (title, unwrapped target URL, snippet); `fetch_url` returns
  cleaned page text. No API keys, no paid services. Both now return
  `{"data": ..., "retrieved_at": ...}` so the freshness verifier sees
  dated evidence, and record every URL they return
  (`recorded_urls()`; pages actually opened are tracked separately in
  `fetched_urls()` and cited first), which the brief uses as its
  citations. `fetch_url` refuses non-public hosts, including
  hostnames that resolve to a private address.
- **Structured output (`output_type` + pydantic `Brief`)** — schema
  defined; the raw-text fallback (`_brief_from_raw_text`) is the path
  actually exercised in the verified run, because the model returns
  Markdown prose (see "What did not work" — a JSON final answer breaks
  the closure judge).
- **`tool_call_strategy: "hybrid"`** — exercised in live turns with
  `gemini-3.5-flash-lite`; the model sometimes returns text JSON
  instead of a native tool call (`MALFORMED_FUNCTION_CALL`), and the
  SDK recovers by retrying with a native call.
- **600 s provider timeout** — set in `agents-gemini.json` and
  `brief_agent/agent.py` (`TURN_TIMEOUT_SECONDS`); live turns took
  ~15–60 s, well inside it.
- **`APIRuntime.from_config_path`** — used implicitly through
  `Agent(config_path=...)`.

## Configured, not yet proven live

- **Default keyless endpoint (`agents.json`, Pollinations)** — config
  loads, but no live model turn has completed through it from this VM
  (egress proxy denied the SDK's POST; see below). Do not claim it as
  verified; the verified run used `agents-gemini.json`.
- **OpenRouter / Ollama alternatives** — documented in the README,
  not exercised live.
- **Cortensor Portal / Router** — not tested (needs a
  `CORTENSOR_API_KEY`).

## What did not work

- **Tool named `web_search`** — the model called it as `web.search`
  and the SDK's name canonicalization maps `web_search` to the built-in
  model-tool id `web.search`, so the adaptive loop rejected the call as
  unexposed ("does not expose tool 'web.search'"). Renamed the tools to
  `search_web` / `fetch_url`, which have no built-in collision (verified
  with the SDK's own `_resolve_allowed_tool_name`); live runs confirm
  the fix.
- **String tool results + the freshness gate** — the freshness verifier
  (`verify_freshness_answer`) rejects current-events answers unless
  the tool outputs contain a dated-evidence dict key (`retrieved_at`,
  `published_at`, `date`, ...). Plain-text tool results carry no such
  key, so every finance/current-events brief was refused with "Missing
  exact-date evidence for an exact-date freshness answer" even though
  the searches had succeeded. Fixed by returning a dict with
  `retrieved_at` from both tools.
- **JSON-object final answer + the closure judge** — when the model
  returned the brief as a JSON object (as instructed for
  `output_type=Brief`), the closure judge copied it into its
  `final_answer` field, which the `ClosureJudgment` schema types as a
  string, so validation failed (`string_type` on `final_answer`) and
  the turn was marked unverified ("[act] closure judgment
  unavailable"). The judge has no way to stringify a structured final
  answer. Workaround: the agent's final answer is Markdown prose and
  the app parses it back into a `Brief`.
- **Entry `task_update` from a small model** — the tool-calling
  contract asks the model to attach exactly one `task_update` to its
  entry tool call, but `gemini-3.5-flash-lite` often emits a malformed
  one (operation `start` after the context was already seeded verbatim,
  `expected_revision` 0 vs the seeded revision 1, missing `objective`,
  or a `user_quote` that is not a verbatim substring of the input).
  The entry validator rejects the whole turn with "I could not safely
  update the task conditions." The instructions now tell the model to
  omit `task_update`; it complies about 2 in 3 runs, and a retry is the
  current workaround. There is no config flag to disable or relax the
  entry task-context check.
- **Provider id `custom-openai-compatible` in `agents.json`** — rejected
  at runtime ("Unknown provider"). The setup preset id is not a valid
  runtime provider id; use `"openai"` + `base_url` instead.
- **DuckDuckGo search** — the Lite and HTML endpoints serve a bot
  challenge ("Select all squares containing a duck") to this server IP.
  Switched to Bing HTML, which works.
- **Mojeek search** — HTTP 403 from this server IP.
- **Free endpoint via the SDK from this VM** — the egress proxy denies
  the SDK's httpx POST (`403 policy_denied`, Sentinel policy) while the
  identical request via curl succeeds. This is the current blocker for
  the live model-backed run.
- **Default `NO_PROXY`** — the `[::1]` entry breaks httpx URL parsing
  (`Invalid port: ':1]'`). Workaround: `NO_PROXY=localhost,127.0.0.1`.
- **Cortensor Portal / Router** — not tested: both need a
  `CORTENSOR_API_KEY` and Portal is documented as experimental/slow.
  Portal would be the natural Cortensor-native model route if access is
  granted.
- **Ollama (local model)** — not tested: no Ollama installed and the VM
  has only ~334 MiB RAM free, far below what even a 1B model needs.
