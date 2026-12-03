# MinionMesh — Cortensor Hackathon #5 submission

- **Project:** MinionMesh — a multi-agent research desk built on the OpenMinion 0.1 Python SDK
- **Builder:** Devin Rico (@devinricho on DoraHacks, GitHub Devinricho22)
- **Project repo:** https://github.com/Devinricho22/minionmesh
- **Demo video (2:39):** https://www.youtube.com/watch?v=cQyP7AWx54A
- **SDK:** openminion==0.1.24 · Python 3.12 · Ollama (local Qwen2.5-1.5B) — no API keys, no Portal, no tokens

## Summary
Three agents share a bundled corpus: a Researcher extracts source-cited claims through custom tools (`list_sources`, `read_source`, declared read-only with the SDK's `@tool` decorator), a Critic grades claims SUPPORTED / UNSUPPORTED / CONTRADICTED and fact-checks five "popular claims" from a deliberately unverified clippings file, and a Coordinator merges only what survives into a brief.

What the recorded runs show (all transcripts in this folder, verified against OpenMinion's own SQLite event store): a focused Researcher run DID execute both tools and quote its source verbatim; the full `subagent()` pipeline completed end-to-end but its Researcher silently answered from memory with invented facts, and the Critic was refused by the runtime's freshness gate on an offline task. Probes additionally show `run_stream` returning a finished result instead of streaming, an exemplary `ProviderError` path, and clean tool-error surfacing.

See `BUILDING_BLOCKS_TESTED.md` and `WHAT_WE_LEARNED.md` for ten specific findings with evidence and suggestions. Setup and run instructions are in `README.md`; the evidence index is `examples/run_transcript.txt`.
