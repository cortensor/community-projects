# Finding: `CortensorProvider._looks_like_offchain_result_pending` Scans Valid Assistant Answer Text

- **Package / Version:** `openminion==0.1.27` (PyPI) and `dev` HEAD `9240d6d7673e79846eb6714c0e7451fc4306984f`
- **File:** `src/openminion/modules/llm/providers/cortensor/adapter.py` lines 771–800
- **Severity:** Medium (false-positive retry storm whenever a valid assistant reply mentions `"not found"`, `"no content"`, or `"s3"` alongside a `urn:blob` field)
- **Upstream Issue:** https://github.com/openminion/openminion/issues/1210
- **Proposed Fix Patch:** [`patches/0002-cortensor-pending-check-skip-answer-text.patch`](./patches/0002-cortensor-pending-check-skip-answer-text.patch)

## Summary

`CortensorProvider._looks_like_offchain_result_pending(self, payload)` serializes the entire response dict with `json.dumps(payload, sort_keys=True, default=str).lower()`. Even after `self._response_has_text_or_tool_calls(payload)` returns `True` (proving the payload already contains valid assistant text or tool calls), lines 790–800 still scan the full serialized payload for tokens such as `"not found"`, `"no content"`, `"does not exist"`, and `"s3"`.

In meeting-note workflows like Promise Ledger, ordinary assistant answers such as `"The draft runbook was not found in the shared folder."` trigger `True` when `result_urn` (`urn:blob:...`) is present in the router response.

## Minimal Reproduction

```python
from openminion.modules.llm.providers.cortensor.adapter import CortensorProvider

payload = {
    "result_urn": "urn:blob:week3-runbook",
    "choices": [
        {
            "message": {
                "content": "The draft runbook was not found in the shared folder."
            }
        }
    ],
}
inst = CortensorProvider.__new__(CortensorProvider)
assert inst._looks_like_offchain_result_pending(payload) is True  # Bug: should be False
```

## Expected vs Actual

- **Expected:** Once `_response_has_text_or_tool_calls(payload)` is `True`, the response is complete and `_looks_like_offchain_result_pending(payload)` returns `False`.
- **Actual:** Returns `True`, causing `_post_with_retries` to treat a completed answer as pending and send up to `_OFFCHAIN_RESULT_MIN_WAIT_ATTEMPTS` (6) POSTs total (5 retries).

## Regression Test in This Repo

`tests/test_router_path.py::test_upstream_bf2_not_found_in_answer_text_is_not_pending` (`xfail(strict=True)`).
