# Status

**v0.1.0 — submitted for Cortensor Hackathon #5 (2026-12-05).**

Working end to end on a fully local stack (OpenMinion 0.1.25 + Ollama
qwen2.5:3b): feeds are fetched and deduped by the app, the agent reads new
items through read-only tools, writes a Markdown digest, and the file is
saved only through the approval-gated `save_digest` tool. Items are marked
seen only after a saved digest; every failure mode we hit (provider
timeout, turn-budget stop, guardrail refusal, denied approval) leaves no
file and no state change. 7 offline tests pass.

Known limits (all measured, details in BUILDING_BLOCKS_TESTED.md):

- The runtime's freshness guardrail intermittently refuses this
  application-provided-data workflow with a canned reply that looks like a
  normal answer; the app detects it only by the missing side effect and
  retries with same-session continuation turns.
- On a CPU-only 3B model a full turn takes minutes to tens of minutes and
  needs the timeout raises documented in the README.
- Digest prose quality is bounded by the small local model; the sample in
  `examples/` is a real, unedited output.
