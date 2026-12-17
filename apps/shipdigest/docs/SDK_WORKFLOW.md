# SDK workflow — ShipDigest

Project: release-digest agent on OpenMinion 0.1.24 (PyPI), Python 3.12.

1. **Configure once** — `openminion config init` (or `setup`) writes
   `.openminion/agents.json` with the chosen provider connection.
   `Agent()` picks this config up automatically from the project tree;
   no explicit config path is passed in code.
2. **One agent, one job** — `agent.py` builds
   `openminion.api.Agent(instructions=..., name="shipdigest")` and calls
   `agent.run(prompt)` with the changelog text. The instructions pin a
   three-section output (Highlights / Breaking changes / Fixes) and
   forbid inventing entries not present in the changelog.
3. **A turn is more than one call** — the runtime classifies freshness,
   extracts memory, reflects, then answers. With the echo provider one
   trivial turn reported `llm_call_counts_by_purpose` = entry 1,
   freshness_classify 2, reflect 1, act/decide 0. The returned
   `AgentRunResult` carries `text`, `stats`, `run_state`, the session id
   and full turn metadata.
4. **State persists** — sessions and memory captures are stored under
   `.openminion/state/`, so follow-up runs continue with context. The
   echo run completed in 814 ms with a persisted session and memory
   capture.

Provider note: the echo path is the verified end-to-end path on our
test machine. Every real provider (Ollama, OpenAI) currently fails
before the first HTTP request with an SDK `InvalidURL` error — see
`REPRO-invalid-url.md` in this folder.
