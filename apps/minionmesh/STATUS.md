# Status — MinionMesh

**Version:** 0.1.0 (Cortensor Hackathon #5 submission)
**State:** Working, with documented limits. Runs fully locally (OpenMinion 0.1.24 + Ollama, Qwen2.5 1.5B).

## What works (verified)
- Grounded tool execution: a plain `Agent` with native tool strategy called `list_sources` + `read_source` and quoted the corpus verbatim; tool dispatch independently confirmed via the `run.waiting_tool` event in OpenMinion's SQLite state store (`examples/grounded_tool_test.py`, transcript in `examples/run_transcript.txt`).
- A complete 4-stage pipeline run (Researcher → Critic → Coordinator) finished end-to-end (transcript preserved, including its failure modes).
- Error-handling probes: unknown model → clean `ProviderError`; missing-file tool call → `FileNotFoundError` relayed accurately by the agent.
- Single-agent smoke Q&A answered correctly.

## Known issues / roadmap
- The multi-stage desk is slow on CPU-only hardware with a 1.5B model; the final "desk v2" configuration did not complete stage 1 within 18 minutes in our environment.
- Subagent()-based Researchers sometimes answer from parametric memory instead of calling tools (see WHAT_WE_LEARNED.md, finding 1).
- Next: re-run the full desk with a 3B+ local model, add a forced-tool policy for the Researcher stage, and pin the Critic's freshness gate behaviour for offline corpora.
