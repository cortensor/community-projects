# VetMinion — status

- Version: 0.1.0 (MIT), `openminion==0.1.26`, Python 3.11+.
- Source: https://github.com/muse-ebyy-agent/vetminion (public, main).
- DoraHacks BUIDL: https://dorahacks.io/build/54176 (Under Review).
- Tests: 8 passed (extraction/rubric fixtures + full echo runs: approved
  write, denied write, fee-trap skip). Re-verified 2026-12-17.
- Demo: `demo/vetminion-demo.mp4` (72s) rendered from real run transcripts,
  including a real-model (GLM-4.7-flash via Z.ai free tier) verdict.
- Known limits: echo provider never emits tool calls, so offline mode uses a
  disclosed deterministic completer (see BUILDING_BLOCKS_TESTED.md); local
  Ollama was impractical on the build VM (tight RAM), so the realistic
  zero-budget real-model path is a hosted free tier.
- Submitted for Cortensor Hackathon #5.
