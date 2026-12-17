# Project Status — Minion Sentinel

**Maintainer:** @Yarram-Koushik
**Current Version:** v0.1.0
**Status:** Active (Cortensor Hackathon #5 Submission)
**Source Repo:** https://github.com/Yarram-Koushik/minion-sentinel

---

## Current State

- Built on **OpenMinion 0.1 Python SDK** (`openminion==0.1.26`).
- Exercises all 10 OpenMinion building blocks (`Agent`, `APIRuntime.submit_turn()`, `@tool`, `ActionPolicy` + `approval_callback`, `session_id` + `resume=True`, `MemoryBundle`, `.agents/skills/cortensor-audit/SKILL.md`, `subagent`, `TurnChunk`/`TurnResponse`/`TurnTelemetry`, and `runtime_posture()`).
- Verified with `8/8` passing `pytest` tests and live Gemini (`gemini-3.1-flash-lite`) end-to-end runs (`--approval deny` block + `--resume --approval allow_once` write of `RELEASE_AUDIT.md`).
- Filed upstream OpenMinion issues: [#1087](https://github.com/openminion/openminion/issues/1087) (maintainer-confirmed `bridge.py` JSON-string double-parse bug) and [#1088](https://github.com/openminion/openminion/issues/1088).

## Next Steps

- Track upstream fix for `openminion/openminion#1087` (`bridge.py` normalization).
- Add live Cortensor Portal / Gemma4 run telemetry once Portal capacity/key access is available.

## Known Issues

- Returning bare JSON in `Agent(output_type=...)` triggers `openminion#1087` on OpenAI-compatible adapters; `minion-sentinel` works around this by requesting a ```` ```json ```` fenced reply.
- `TurnResponse.telemetry.tokens_in/out` stays `0` on `APIRuntime.submit_turn()` even when `telemetry.db` records provider token counts.
