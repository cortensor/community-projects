# SDK Workflow — BriefAgent

BriefAgent is built on the OpenMinion 0.1 Python SDK (0.1.24) as the core
runtime, not as a wrapper around a hand-rolled loop.

- Tools are Python `@tool` functions (`brief_agent/tools.py`): `search_web`,
  `fetch_url`, `save_brief`, `list_briefs`. The model calls them natively.
- The agent is constructed with `Agent(config_path=..., agent_id=...,
  instructions=..., tools=[...])` (`brief_agent/agent.py`) and driven with
  `agent.run(prompt)`.
- Workflow: topic -> `search_web` (exactly once) -> `fetch_url` (2-3 sources)
  -> structured, source-cited Markdown brief -> `save_brief`
  (approval-gated; an approval callback gates the only write) -> `briefs/*.md`.
- Provider switching is one command via `agents.json` presets:
  `--agent brief` / `brief-minimax` / `brief-seek` / `brief-cortensor`.
  The Cortensor Portal preset (`https://api.cortensor.app/v1`, model `oss-20b`,
  key via `CORTENSOR_API_KEY`) is wired and key-ready. Portal is optional for
  qualification and participants without access are not penalized, per the
  official Hackathon #5 docs; the verified runs below used free
  OpenAI-compatible lanes through the same SDK provider path.

## Verified runs (29 Nov 2026, real inference, no mocks)

- `BRIEF_AGENT_LIVE=1 pytest tests/` — 5 passed in 25.01s
  (live search/fetch/save against the real network).
- E2E "Python programming language history": 1 search, 3 fetches, brief saved
  (3,868 bytes), every fact cited with a URL. See
  `examples/python-programming-language-history.md`.
- E2E "Cortensor Hackathon #5" (MiniMax lane): 1 search, 5 fetches, brief
  saved (5,920 bytes); the agent reports what it could not verify instead of
  inventing dates or prizes. See `examples/cortensor-hackathon-5.md`.

Demo video (3:10, captions): `docs/demo/briefagent-demo.mp4`.
