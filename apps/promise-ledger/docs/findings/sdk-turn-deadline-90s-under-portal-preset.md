# Finding (Comment for #1148): SDK Turn Deadline Hits 90.00s Default Under Portal Preset

- **Package / Version:** `openminion==0.1.27` (PyPI)
- **Related Issue / PR:** `#1148` / `#1149`
- **Upstream Comment:** https://github.com/openminion/openminion/issues/1148#issuecomment-7768663096
- **Environment:** Windows 10 Pro (10.0.19045), Python 3.14.7

## Summary

Issue `#1148` documented a `45s` cap coming from `gateway.api_turn_timeout_seconds`. When testing the Python SDK paths (`Agent.run` and `APIRuntime.submit_turn`) against a slow server simulating Cortensor Portal latency (`p95 ~ 436.7s` in live `/public/stats/summary`), both SDK paths timed out at **90.00s**, matching `runtime.chat_turn_timeout_seconds: 90.0` rather than the `45s` gateway cap or the provider's configured `timeout_seconds: 480`.

## Actionable Note for Maintainers

Any fix for `#1148` (such as `#1149`) should verify both:
1. Gateway turn timeout (`gateway.api_turn_timeout_seconds`, 45s), and
2. SDK default turn timeout (`runtime.chat_turn_timeout_seconds`, 90s) when `Agent.run` or `APIRuntime.submit_turn` is called without an explicit `timeout_seconds` kwarg.

## Workaround Used in Promise Ledger

`src/promise_ledger/runtime.py` sets `chat_turn_timeout_seconds` per preset AND passes an explicit `timeout_seconds=TURN_TIMEOUT_S[preset]` (`180s` baseline, `900s` Portal/Router) on every `Agent.run` and `APIRuntime.submit_turn` call.
