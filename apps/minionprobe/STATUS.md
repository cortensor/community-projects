# Project Status – MinionProbe

**Maintainer:** @AliceMessi
**Current Version:** v0.1.0 (updated 2026-12-06)
**Status:** Active (Cortensor Hackathon #5 submission)

## Current State

- Probe suite for the OpenMinion Python SDK: 18 deterministic probes across the 10 building blocks, a provider × building-block matrix with redacted evidence, and a triage agent (OpenMinion `Agent` + read-only `@tool`s + `SKILL.md` rubric + `output_type` + an issue-writer `subagent`) that drafts issues for human review.
- Built on `openminion==0.1.25` (first runs on 0.1.8, 21 Oct 2026). Real model-backed runs: Groq `openai/gpt-oss-120b` / `gpt-oss-20b` and Gemini `gemini-3.1-flash-lite` (21 Oct); offline re-run on 0.1.25 on 6 Dec 2026.
- 23 offline tests (`pytest -q`), no keys needed.
- Upstream impact: 46 issues filed on openminion/openminion (43 closed as completed), 59 PRs by us merged.
- Demo video: https://youtu.be/5aBN0y6YQeA (2:10).

## Next Steps

- Re-run the Groq and Gemini columns on 0.1.25 (the 6 Dec re-run is offline only).
- Add a Cortensor Portal / Router column if access is granted.
- Feed the triage agent the list of already-filed issues automatically, so it never drafts a duplicate.

## Known Issues

- A `Handoff` stops at a policy confirmation unless an `approval_callback` allows it (OpenMinion #526, not ours); the `delegation.handoff` probe reports it.
- On free tiers, OpenMinion's hidden control calls and default tool catalog hit Groq's 8K tokens/minute limit; MinionProbe reports those probes as BLOCKED, not FAIL.
- The triage agent agreed with the verified evidence on 12 of 24 failures; every draft needs a human review (MinionProbe never files anything itself).
