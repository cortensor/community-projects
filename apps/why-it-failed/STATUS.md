# Project Status: Why It Failed

**Maintainer:** @bongbongcrypto
**Current version:** v0.1.0
**Status:** Active

## Current state

- Finds recent failed transactions on chain 4485770, decodes the call, re-runs it before its block, reads the call trace, and writes a JSON and Markdown report.
- Three model-written reports so far, each with a working tool call made by the model: two with Gemini 3.6 Flash, one with a local Granite 4.0 H Tiny. The Granite one has the right cause and wrong advice.
- 223 unit tests on recorded real failures and made-up traces; installs come from a hash lock.

## Known issues

- The public RPC keeps about half an hour of state, so the re-run and the trace need a recent failure.
- The Gemini free tier allowed one or two reports before HTTP 429.
- Contract names are inferred from method IDs, because no protocol contract is verified.
- Cortensor Portal is wired in but untested: we had no access.

## Next steps

- A fix for openminion/openminion#1229, if the maintainers confirm it is in scope.
- A Cortensor Portal run when access opens.
