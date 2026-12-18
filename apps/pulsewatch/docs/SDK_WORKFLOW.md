# SDK workflow

PulseWatch is built on the OpenMinion 0.1 Python SDK (`openminion==0.1.20`).

- Five `@tool`-decorated run-scoped tools: Kraken spot price, Crypto Fear &
  Greed index, read watch notes, save watch note, write brief. Read tools are
  declared `@tool(min_scope="READ_ONLY")`; the two local write tools run
  through an `approval_callback` that approves only workspace-local writes.
- The `Agent` facade runs with a fixed durable `session_id`, so turn 2 (and
  later processes) continue the same thread and can recall the previous
  run's watch note.
- Turn 1 fetches live prices + sentiment and reads prior notes; turn 2
  re-reads, writes `briefs/brief-<date>.md`, and saves a fresh note.
- Typed `AgentRunResult` diagnostics (`run_id`, `run_state`) are printed on
  every run. No API keys: the default model is local via Ollama
  (qwen2.5:3b, verified to tool-call; see BUILDING_BLOCKS_TESTED.md).
