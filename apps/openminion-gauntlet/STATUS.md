# Project Status: Gauntlet

**Maintainer:** @codeswithroh
**Current Version:** v0.1.0
**Status:** Active

## Current state

- Full suite has run on Groq gpt-oss-20b, gpt-oss-120b, Gemini 3.5 Flash-Lite, Gemma 4 and offline echo
- Live snapshot: https://openminion-gauntlet.vercel.app
- Offline tests and the echo suite run in CI with no keys

## Next steps

- Run the Cortensor Portal target once the Portal key arrives, then compare it with Groq gpt-oss-20b (same weights)
- Re-run every target when OpenMinion ships a fix for a linked issue

## Known issues

- Groq's free tier allows 200,000 tokens per day per model, less than one full suite. Errored probes are finished with `gauntlet run --retry`
- Gemma 4 can take more than 150 seconds per turn; those probes are recorded as `error` (timeout), not `fail`
