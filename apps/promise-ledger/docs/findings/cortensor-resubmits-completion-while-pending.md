# Finding: `CortensorProvider._post_with_retries` Re-POSTs Full Completions on Pending / Timeout Instead of Polling Off-Chain Result

- **Package / Version:** `openminion==0.1.27` (PyPI) and `dev` HEAD `9240d6d7673e79846eb6714c0e7451fc4306984f`
- **File:** `src/openminion/modules/llm/providers/cortensor/adapter.py` lines 372–418
- **Related Issue:** `#888` (Portal opt-in resubmission policy)
- **Upstream Issue:** https://github.com/openminion/openminion/issues/1211
- **Severity:** Medium (amplifies load and latency on Cortensor Router during slow or off-chain responses)

## Summary

In `CortensorProvider._post_with_retries`:
1. When `exc.code == "TIMEOUT"` (line 388), the loop unconditionally re-POSTs the full completion request up to `max_attempts` times without requiring an opt-in flag.
2. When `retry_reason == "offchain_result_pending"` or `_looks_like_offchain_result_pending(response_payload)` is `True` (lines 396–417), the loop sleeps and re-POSTs the full completion request to `/api/v2|v3/completions` instead of polling `/api/v3/offchain/result` for the already-issued `result_urn`.

## Expected vs Actual

- **Expected:**
  - Do not re-POST on `TIMEOUT` unless explicitly enabled (matching the opt-in pattern established for Portal in `#888`).
  - When a response carries an off-chain `result_urn` with no content yet, poll the router's off-chain result endpoint instead of queueing a brand-new inference task.
- **Actual:** Full completion payload is re-POSTed repeatedly, multiplying router queue pressure during incidents.

## Regression Test in This Repo

`tests/test_router_path.py::test_upstream_bf3_post_with_retries_polls_offchain_endpoint` (`xfail(strict=True)`).
