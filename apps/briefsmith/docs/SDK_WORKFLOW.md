# OpenMinion SDK workflow — BriefSmith

BriefSmith is a small, repeatable workflow on the OpenMinion 0.1 Python
SDK (verified against `openminion==0.1.23` from PyPI):

1. **Facts first, in plain code.** `briefsmith.py` collects a Wikipedia
   evidence bundle (summary + search hits, exact-title first, search
   fallback recorded) and writes it to `facts.json` before any model
   call. The brief must be traceable to that file.
2. **Agent with read-only tools.** The model runs as an OpenMinion
   `Agent` context manager with fixed instructions and two tools
   decorated `@tool(min_scope="READ_ONLY", idempotent=True,
   tags=("read_only",))` — `lookup_wikipedia` and `fetch_page_text`.
   The declared scope is what lets the generated action policy
   (`default_action: "require_confirm"`,
   `allow_read_only_without_prompt: true`) run them unattended.
3. **One `agent.run(prompt)` call** returns `.text` and `.session_id`;
   `ProviderError` is caught and mapped to a clean exit code. Sessions
   are durable and local, so re-running with the same `--session` id
   continues the stored session.
4. **Provider outside the code.** Model/provider come from the agent
   profile written by `openminion setup` (`agents.json`), never from
   the script. The identical code ran against the echo provider
   (smoke test), a local Ollama model (`qwen2.5:1.5b`, offline, $0,
   shown in the demo), and up to the credential boundary of the
   OpenRouter preset. Swapping to a hosted free model or the Cortensor
   Portal is one setup command, zero code changes.

Honest caveat, documented in the feedback notes: the small local model
answered from the prompt facts and never invoked the tools
(`tool_request_count=0`), so tool invocation is verified as
registration/offering under the action policy, not yet as a live call.
