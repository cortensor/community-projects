# Release Notes – MinionProbe

## v0.1.0 update – 2026-12-06 (community-projects submission)

- Pinned to `openminion==0.1.25`. Re-run of the original probes: the 5 offline failures of 21 Oct now PASS (6/6), and `skill ingest` keeps the declared `skill_id`; the same probe code still fails on 0.1.8 (control run included).
- Probe and triage lookup tools are declared `@tool(min_scope="READ_ONLY", idempotent=True)`: since OpenMinion 0.1.11 a tool that declares no risk is confirmed before it runs.
- `session_agent_binding` accepts the upstream #325 fix (the mismatch is rejected before provider I/O) and fails only on a silent run on the wrong model.
- Regression tests for #324, #325, #326 and #329 assert PASS; 23 offline tests.
- Notes updated: `BUILDING_BLOCKS_TESTED.md`, `WHAT_WE_LEARNED.md`, `results/2026-12-06/README.md`.

## v0.1.0 – 2026-10-21

- Initial release for Cortensor Hackathon #5: 18 deterministic probes across the 10 OpenMinion building blocks, an offline fake OpenAI-compatible provider, real runs on Groq and Gemini (`openminion==0.1.8`), a provider × building-block matrix and a triage agent built with OpenMinion.
- 7 original bugs found and filed upstream after human review (#323–#329).
