# Project Status - NodeBrief

**Version:** v0.1.0
**Status:** alpha, works on the deterministic path, live-model run under repair

## Current state

- Metric math, tools, typed brief schema and the reconciliation gate are done and
  tested against the fixture (`2026-12-12` vs `2026-12-11`: error rate 5.5% vs
  1.0%, p95 2077.7 ms vs 1314.3 ms).
- Write tool approval path verified: without an approval callback the runtime
  returns its policy prompt as the assistant text.
- Live end-to-end run is blocked by the runtime's freshness verifier, which
  replaces the answer with a canned refusal for date-bearing data analysis. See
  `findings/WHAT_WE_LEARNED.md`.

## Next steps

- Re-run the demo against a paid provider and record the demo video.
- Add a second fixture with a healthy window so the "healthy" verdict path is
  covered.
- Ship a `--json` output mode for CI use.

## Known issues

- Free OpenRouter models are slow enough to hit the turn deadline and some
  return canned refusals.
- A killed run leaves a session turn lease for about 40 seconds.

## Live model call: pending quota

The deterministic path is verified end to end: metric math on the fixture
(error rate 5.5% vs 1.0%, p95 2077.7 ms vs 1314.3 ms), the four read tools, the
typed Brief schema, the reconciliation gate, and the approval prompt for the
write tool. The live model call itself is pending: the free OpenRouter account
hit its per-day free-model cap ("free-models-per-day") before a full turn could
complete. Nothing in the app is stubbed; only the provider call is outstanding.

## What changed after the first review

- The reconciliation gate used to flag the digits inside identifiers such as
  `p95` as stray numbers. It now ignores numbers that are part of a word, so a
  clean brief passes and a tampered one still fails.
- The four runtime issues are fixed rather than only documented: see the patch
  set in `patches/` and the before/after notes in FINDINGS.md.
