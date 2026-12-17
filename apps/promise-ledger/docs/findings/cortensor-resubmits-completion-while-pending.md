# Finding: `CortensorProvider._post_with_retries` Unconditionally Re-POSTs Full Completions on Pending / Timeout Without an Opt-In Gate

- **Package / Version:** `openminion==0.1.27` (PyPI) and `dev` HEAD `9240d6d7673e79846eb6714c0e7451fc4306984f`
- **File:** `src/openminion/modules/llm/providers/cortensor/adapter.py` lines 372-418
- **Related Issue:** `#888` (Portal opt-in resubmission policy)
- **Upstream Issue:** https://github.com/openminion/openminion/issues/1211
- **Severity:** Medium (amplifies load and latency on Cortensor Router during slow or pending responses)

## Summary

In `CortensorProvider._post_with_retries`:
1. When `exc.code == "TIMEOUT"` (line 388), the loop unconditionally re-POSTs the full completion request up to `max_attempts` times without requiring an opt-in flag.
2. When `retry_reason == "offchain_result_pending"` or `_looks_like_offchain_result_pending(response_payload)` is `True` (lines 396-417), the loop sleeps and re-POSTs the same full completion payload up to `_OFFCHAIN_RESULT_MIN_WAIT_ATTEMPTS` times.

> Contract clarification (updated after maintainer triage on `openminion/openminion#1211`): Cortensor public v2/v3 docs define `POST /api/v3/offchain/result` as a signed miner result write path rather than a client `GET` read-polling contract. This finding therefore focuses strictly on bounding unconditional client re-POSTs on `TIMEOUT` / pending status under an opt-in gate (matching `#888`), and does not assert a client read-poll route.

## Expected vs Actual

- **Expected:**
  - Do not re-POST on `TIMEOUT` or pending completion responses unless explicitly enabled via opt-in configuration (matching the resubmission policy in `#888`, or a documented Router status contract if added upstream).
- **Actual:** Full completion payload is re-POSTed repeatedly up to `max_attempts` / `_OFFCHAIN_RESULT_MIN_WAIT_ATTEMPTS`, multiplying router queue pressure during incidents.

## Regression Test in This Repo

`tests/test_router_path.py::test_upstream_post_with_retries_does_not_repost_on_timeout_by_default` (`xfail(strict=True)`).
