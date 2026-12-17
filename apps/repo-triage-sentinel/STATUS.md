# Project Status — RepoTriageSentinel v2

**Maintainer:** `@LHorTL`
**Current Version:** `v2.0.0` (verified on `openminion==0.1.27`)
**Status:** Active
**Standalone Repo:** https://github.com/LHorTL/openminion-repo-sentinel
**Technical Showcase:** https://lhortl.github.io/openminion-repo-sentinel/

---

## Current State

- Upgraded and verified end-to-end against PyPI **`openminion==0.1.27`**.
- **3/3 upstream Fix PRs merged** into `OpenMinion/openminion` and shipped on PyPI in `v0.1.25–0.1.27`:
  - [`#862`](https://github.com/openminion/openminion/pull/862) (`836ecccb`): Cortensor `/api/v2/completions` fallback tool-call parsing & `http_client` connection reuse (cited in official `v0.1.25` release notes).
  - [`#863`](https://github.com/openminion/openminion/pull/863) (`4b701c32`): Windows `openminion doctor` POSIX `S_IWOTH` world-writable false-positive fix.
  - [`#864`](https://github.com/openminion/openminion/pull/864) (`13ba201c`): Programmatic `APIRuntime.from_config()` default `default_channel="console"`.
- **12/12 automated unit & E2E tests pass** (`PYTHONPATH=src python -m unittest discover -s tests -v`), including regression tests confirming PRs `#862`, `#863`, and `#864` are live in `0.1.27`.
- **Live model audit run verified & archived** under [`examples/live_run_0_1_27/`](./examples/live_run_0_1_27/README.md) (`gemini-2.5-flash` via OpenAI-compatible endpoint, `20` HTTP 200 calls, `56` `run_stream()` events, `27s`, zero leaked secrets).
- Bundled offline deterministic harness (`--demo-local`) and 78s HD demo video (`v2.0.0` GitHub Release) allow zero-key reproduction.

## Next Steps

- Add optional SARIF report export for GitHub Code Scanning / PR annotations.
- Add upstream follow-up PRs for newly observed `0.1.27` findings (`ClosureJudgment.final_answer` JSON string double-decoding and `event_writes.py:29` depth-6 Handoff payload truncation).

## Known Issues

- Under `openminion==0.1.27`, returning raw `{...}` JSON without a prefix triggers `ClosureJudgment.final_answer` string-to-dict double-decoding; `RepoTriageSentinel` mitigates this via a `TRIAGE_JSON:` header parsed by `Agent._coerce_output()`.
- Denying `write_triage_report` via `approval_callback` still surfaces plain-text denial text before Pydantic coercion (`AgentOutputValidationError`, documented in Finding #3 & Patch `0005`).
- `Handoff` targets with decorated `@tool`s still require a dedicated peer `APIRuntime` to avoid cross-thread `temporary_registration_scope()` deadlocks.
