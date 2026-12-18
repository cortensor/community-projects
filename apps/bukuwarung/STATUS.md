# Status

- Version: v0.1.0 (2026-12-19)
- State: working. Offline parser + OpenMinion agent path verified live
  against Groq free tier (`openai/gpt-oss-120b`, openminion==0.1.27).
- Known issues: tool-using agent turns did not close cleanly on this
  model/config (see BUILDING_BLOCKS_TESTED.md), so the shipped agent runs
  with `tools=[]`. Portal/Gemma4 untested (no access).
- Roadmap: voice-note input, stock alerts, Portal provider once access opens.
