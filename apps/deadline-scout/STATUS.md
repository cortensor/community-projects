# Status

- v0.1.0: registry parser + ranked table (deterministic, tested), OpenMinion
  Agent brief turn with two read-only tools.
- Known issue: free-tier OpenAI-compatible endpoints with a 16k-character
  prompt cap reject the SDK's default system prompt (see
  docs/BUILDING_BLOCKS_TESTED.md). Use a provider without that cap, or the
  bundled relay adapter.
