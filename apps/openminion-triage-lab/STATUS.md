# Project Status – OpenMinion Triage Lab

**Maintainer:** @vincentofweb3
**Current Version:** v0.1.0
**Status:** Active
**Source:** https://github.com/vincentofweb3/openminion-triage-lab, copied here from commit `959cf6f`
**Demo video:** https://youtu.be/MsJ6ud71jJY

---

## Current state

- Runs on `openminion` 0.1.24, pinned in `pyproject.toml`.
- 78 offline tests pass, with ruff and strict mypy clean, and the same checks run in CI.
- The live probe report records 18 building blocks: 16 exercised, 0 failed, 2 skipped, with 6
  agent runs (`reports/diagnostics-live.json`).
- The offline probe report records 15 exercised, 1 failed and 2 skipped, and needs no key and no
  network (`reports/diagnostics-echo.json`).
- Every run writes a receipt that ties each claim of the decision to the tool call behind it
  (`reports/runs/`).

## Next steps

- Run the probe list against the Cortensor Portal once a Portal key is available. The SDK ships
  a `cortensor-portal` preset for `https://api.cortensor.app/v1`.
- Move past 0.1.24 once a release carries the fix for openminion#1050, after a live re-run.
- Land the provider header fix, openminion#975.

## Known issues

- `openminion` 0.1.25 stops every live structured-output turn at the closure judge
  `[VERIFIED: https://github.com/openminion/openminion/issues/1050]`, so the project pins 0.1.24.
- The live gateway used so far serves only the OpenAI Responses API, so live runs go through a
  local protocol bridge, `openminion-triage bridge`.
- Delegated memory stays skipped: SDK v1 refuses to bind a developer subagent memory grant.
- The provider header fix is in review with changes requested and is not merged
  `[VERIFIED: https://github.com/openminion/openminion/pull/975]`.
