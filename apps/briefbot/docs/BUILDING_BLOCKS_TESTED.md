# Building Blocks Tested — BriefBot

SDK: `openminion==0.1.20` (PyPI), Python 3.12, Ollama provider, local
`qwen2.5:1.5b`. Blocks exercised: `Agent`, `@tool`, `output_type`
(Pydantic), `config_path` (agents.json), sessions (`session_id`),
`approval_callback`, `run` / `run_stream` (progress deltas), forced tools.

Findings (11, all reproduced on a small CPU-only VM):

1. A hand-written `agents.json` needs `"default_channel": "console"` in the
   agent profile, or the gateway rejects the run with `inbound authenticity
   denied (reason=invalid_channel, mode=warn)`.
2. A session created under the empty channel cannot be reused under
   `"console"` — stale `.openminion/` state must be cleared or a fresh
   `session_id` used.
3. httpx (`trust_env=True`) crashes on bracketed IPv6 `no_proxy` entries
   (`[::1]` → `InvalidURL: Invalid port: ':1]'`) before any request.
   Workaround: strip bracketed entries from `no_proxy`/`NO_PROXY` at
   startup.
4. `Agent(model="ollama:qwen2.5:1.5b")` reaches the provider verbatim and
   Ollama rejects it (`HTTP 400: invalid model name`). Set the model in the
   config file's `providers.ollama.model` instead.
5. The default policy mode is `enforce_safe`: every non-read tool call needs
   a confirmation, and a network GET tool is classified non-read even with
   `idempotent=True`. The documented fix is an `approval_callback` on
   `agent.run(...)` (BriefBot auto-allows only its own read-only
   `fetch_page`).
6. A 1.5B local model on a shared CPU is slow — a full turn takes ~7 min;
   the 240 s default turn timeout is too short (BriefBot uses 600 s).
7. The default `fallback` tool-call strategy makes the small model ramble
   for minutes in the decide phase (no output cap on that path). `native`
   tool-call strategy works better — Qwen2.5 supports native tool calls.
8. A bare URL as the user message confuses the small model ("The URL you
   provided is not valid"). An explicit command message + `temperature: 0.0`
   fixes the tool-call step.
9. After a successful tool call, the model may reply with a plain-text
   acknowledgement instead of the typed output. Instructions must demand
   the final reply be ONLY a JSON object with the exact keys, with a
   skeleton shown.
10. The Ollama provider config's `timeout_seconds` defaults to 60 s; a slow
    local model needs longer per LLM call (BriefBot uses 600 s).
11. A larger local model does not fit a small VM (only ~370 MB RAM free with
    the 1.5B loaded; a 3B model needs ~1.9 GB). The 1.5B model is the
    practical ceiling here, and its summary quality shows it.
