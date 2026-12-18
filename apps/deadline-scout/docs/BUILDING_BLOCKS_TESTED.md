# Building blocks tested

Environment: Linux x86_64, Python 3.12, `openminion==0.1.27` from PyPI.

| Building block | Result |
| --- | --- |
| `pip install openminion` (0.1.27) | Works, no account or payment needed. |
| `openminion setup --list-providers` | Works; lists openai, anthropic, openrouter, ollama, cerebras, groq, cortensor-portal presets. |
| `openminion setup --provider openai --model <m> --no-chat` | Works; writes `./.openminion/agents.json` in the CWD (not `~/.openminion/`). |
| `Agent(instructions=..., tools=[...])` + `agent.run(prompt)` | Works against a local OpenAI-compatible endpoint (see demo). |
| `@tool(min_scope="READ_ONLY", idempotent=True)` | Works; tool schemas are sent with the request. |
| `ProviderError` / `TurnTimeoutError` / `ConfigManagerError` | Raised as documented; mapped to exit codes. |
| Session storage (SQLite, WAL) | Fails on filesystems without WAL support with `sqlite3.OperationalError: disk I/O error` at Agent construction (reproduced in a tmpfs directory). No fallback or clearer error. |

## Findings / rough edges

1. **Default system prompt vs free-tier prompt caps.** The SDK's default
   system prompt is large (our captured request exceeded 16,000 characters
   before the user message). A free OpenAI-compatible endpoint with a
   16k-character cap rejected every turn with HTTP 413, and its error
   surfaced only as a generic `ProviderError`. A documented way to trim the
   system prompt (or a `doctor` check that reports prompt size per
   provider) would help small-model/free-tier builders.
   Reproduce: point `base_url` in `.openminion/agents.json` at an
   OpenAI-compatible endpoint with a 16k cap and run any `Agent.run`.
   Expected: a clear "prompt too large for provider" diagnostic.
   Actual: `ProviderError: ... HTTP 413: Prompt too long ...` after retries.
2. **Retry storm on provider 400/503.** One `agent.run` produced 9+
   provider requests in seconds against a failing endpoint (counted at our
   local relay). Backoff/cooldown would protect free-tier quotas.
3. **Turn timeout default (90s)** is short for local small models on CPU;
   we raised `chat_turn_timeout_seconds`/`api_turn_timeout_seconds` in
   `agents.json`. Surfacing this in setup for the ollama preset would help.
4. **Proxy environment handling.** With an IPv6-literal proxy in
   `HTTPS_PROXY` (`http://[::1]:<port>`), provider calls failed with
   `InvalidURL: Invalid port: ':1]'` instead of using the proxy.
