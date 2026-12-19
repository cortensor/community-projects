> **Not filed:** this bug was already reported upstream as [#1293](https://github.com/openminion/openminion/issues/1293) (draft fix [#1296](https://github.com/openminion/openminion/pull/1296)). This draft is kept as independent evidence; the repro and patch here can be offered as a comment on #1293.

# Pull request: open against `OpenMinion/openminion` branch `dev`

**Title:** `fix(brain): keep auto fact extraction timeout through phase-hint filtering`

---

Fixes #<ISSUE_NUMBER>

### What

`brain.auto_fact_extraction.timeout_seconds` reaches the reflect call as the `structured_timeout_seconds` hint, which `adapters/llm/request.py::_request_metadata` turns into the request's `timeout_seconds`. The phase-hint filter allowed that key for no purpose, so it was always dropped (`context.phase_hints.filtered` lists it on every turn) and the documented 20 s transport timeout never reached the provider.

This PR adds `structured_timeout_seconds` to `_COMMON_HINT_KEYS`, with a comment naming its producer and consumer, and adds a regression test.

### Why common, not `reflect` only

It's a transport hint, not prompt content. The AFE model tier is configurable (`model_tier`), so the purpose isn't always `reflect`. AFE is the only producer today, so no other call changes behaviour.

### Validation

- `pytest tests/brain/test_structured_timeout_hint.py`: **7 passed** with the fix; **6 failed, 1 passed** without it (the request-metadata case already passed; every filter case failed).
- No-key repro with the echo provider (`repro_afe_timeout.py`, in the issue):
  - before: `reflect` request `timeout_seconds = None`, `dropped_keys: ['afe_user_message', 'structured_timeout_seconds']`
  - after: `reflect` request `timeout_seconds = 20`, `dropped_keys: ['afe_user_message']`
- `make` gates: <PASTE THE RESULT OF `make lint test` OR WRITE "not run locally (Windows), relying on CI">

### Self-review

- One owner changed (`modules/brain/runtime/context.py`); no new wrapper, config or env.
- Public behaviour: only the AFE request now carries its documented timeout.
- Telemetry: `context.phase_hints.filtered` no longer lists the key.

Found while building PhishCheck for Cortensor Hackathon #5 (FINDINGS_LOG R1).
