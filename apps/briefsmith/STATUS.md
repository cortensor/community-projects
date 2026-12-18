# Status — BriefSmith

- Version: v0.1.0
- Status: active, submitted for Cortensor Hackathon #5 (Dec 2026)
- Verified: echo smoke run and a real local-model run (Ollama
  `qwen2.5:1.5b`, fully offline, $0) end to end on `openminion==0.1.23`;
  fresh re-run 2026-12-18 for the demo video.
- Known issues: small local models sometimes ignore the "only use the
  facts" instruction and may not invoke the read-only tools
  (`tool_request_count=0` observed) — see `docs/WHAT_WE_LEARNED.md`.
  A hosted free model (OpenRouter route in the README) follows
  instructions better.
- Roadmap: source-citation checker that flags any URL in the brief that
  is not in `facts.json`; Portal provider run once a key is available.
