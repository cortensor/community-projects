# Project Status: docdrift-minion

**Maintainer:** @krisnamic
**Current Version:** v0.1.0
**Status:** Active

## Current State

- The scan runs without a model or an API key.
- Against the `v0.1.25` docs (105 files, 237 checks) it finds nothing missing.
  Against the `v0.0.2` docs (55 files, 27 checks) it finds 6 missing names.
- 27 tests pass.
- The agent pass runs on a real model (OpenRouter free tier, 2026-12-04). A
  denied `write_patch` wrote nothing and an approved one wrote the patch.
  The same held on `claude-sonnet-5` through the `anthropic` provider.
- Model findings are advisory. The model guessed two names wrong on a correct
  page, so only scan findings set exit status 1.

## Next Steps

- Measure upstream issues #853, #811, #804, #790 and #852 on 0.1.25.
- Regenerate `reports/agent-pass.md` with the current report layout.
- Run once through Cortensor Portal and record the differences.
- Follow the review of openminion/openminion#1001, the fix for
  openminion/openminion#990.
- Report the approval-before-validation behaviour (FINDINGS.md, entry 20)
  upstream after a duplicate search.

## Known Issues

- A turn that runs out of token budget returns a normal reply, and docdrift
  counts that chunk as reviewed.
- docdrift skips short flags and flag values.
- The scan misses commands after `&&`, `;` or a pipe, commands behind `sudo` or
  `uvx`, a path-qualified interpreter, and fences inside blockquotes.
- A flag declared on a parent command reports `MISSING` on the child.
- An unwritable `--out` path exits `1` with a traceback.
- A full scan takes about three minutes, because each `--help` call costs 0.6
  seconds.
