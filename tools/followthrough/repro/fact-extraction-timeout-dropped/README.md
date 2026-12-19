# Auto fact extraction's `timeout_seconds` never reaches its provider request

**Version:** openminion 0.1.27 (also on `dev` at `fb0095b2`) · Python 3.12 · Linux

**Upstream:** [#1293](https://github.com/openminion/openminion/issues/1293) (filed by this project on 18 December 2026; open; an opt-in fix is proposed in [#1296](https://github.com/openminion/openminion/pull/1296), a draft, not merged). Related: [#634](https://github.com/openminion/openminion/issues/634) (filed 5 November 2026 by another reporter, on the same setting; open), which traces the setting to a per-read socket timeout. This folder shows an earlier step: the value is dropped before the request is built, so no timeout from this setting is applied at all.

## Steps

1. Set `brain.auto_fact_extraction` to `{"enabled": true, "timeout_seconds": 5}` (the default is 20).
2. Point the `openai` provider at an OpenAI-compatible endpoint that is slow on the fact-extraction request
   only: it sends nothing for 45 s, then answers HTTP 503 with the Cortensor Portal's own
   `router_capacity_full` body. Every other request gets that 503 at once.
3. Run one turn whose message is long enough for extraction (8 characters or more), with a 120 s turn timeout.
4. Control: the same turn with `enabled: false`.

`uv run python repro/fact-extraction-timeout-dropped/repro.py` does both against a local server on 127.0.0.1.
The agent uses the Cortensor provider identity, so OpenMinion sends each request once, as it does for the
Portal.

## Expected

The extraction request ends about 5 s in (the endpoint is silent, so even a per-read timeout would trip),
extraction is skipped with a warning, and the agent's own request starts about 5 s into the turn.

## Actual

```
openminion 0.1.27, extraction request held 45 s, auto_fact_extraction.timeout_seconds=5, turn timeout 120 s
    context.phase_hints.filtered purpose=reflect dropped_keys=['afe_user_message', 'structured_timeout_seconds']
    context.phase_hints.filtered purpose=decide dropped_keys=['entry_bootstrap_act_profile', 'entry_bootstrap_execution_target', 'entry_clarify_available', 'entry_supports_seed_response']
auto_fact_extraction.enabled=True: turn ProviderError after 46.7 s
    {'at_s': 0.5, 'fact_extraction': True, 'held_s': 45.0, 'client_still_waiting': True}
    {'at_s': 46.1, 'fact_extraction': False, 'held_s': 0.0, 'client_still_waiting': True}
    context.phase_hints.filtered purpose=decide dropped_keys=['entry_bootstrap_act_profile', 'entry_bootstrap_execution_target', 'entry_clarify_available', 'entry_supports_seed_response']
auto_fact_extraction.enabled=False: turn ProviderError after 1.3 s
    {'at_s': 1.0, 'fact_extraction': False, 'held_s': 0.0, 'client_still_waiting': True}
```

The client waited the full 45 s for the extraction answer, and the agent's own request started 46 s into
the turn. The SDK's own `context.phase_hints.filtered` event names the cause: the hint that carries the
setting is removed for the `reflect` phase.

The path, at the pinned version:

1. [`afe.py` line 112](https://github.com/openminion/openminion/blob/v0.1.27/src/openminion/modules/brain/execution/runtime/memory/afe.py#L112) reads `timeout_seconds` (default 20) and
   [line 165](https://github.com/openminion/openminion/blob/v0.1.27/src/openminion/modules/brain/execution/runtime/memory/afe.py#L165) puts it in the hints as `structured_timeout_seconds`.
2. `build_context` keeps only the hint keys allowed for the phase:
   [`context.py` line 779](https://github.com/openminion/openminion/blob/v0.1.27/src/openminion/modules/brain/runtime/context.py#L779) calls
   [`_is_phase_hint_allowed`](https://github.com/openminion/openminion/blob/v0.1.27/src/openminion/modules/brain/runtime/context.py#L141).
   `structured_timeout_seconds` is in neither
   [`_COMMON_HINT_KEYS`](https://github.com/openminion/openminion/blob/v0.1.27/src/openminion/modules/brain/runtime/context.py#L37) nor the
   [`reflect` list](https://github.com/openminion/openminion/blob/v0.1.27/src/openminion/modules/brain/runtime/context.py#L117), so it is deleted.
3. [`request.py` line 252](https://github.com/openminion/openminion/blob/v0.1.27/src/openminion/modules/brain/adapters/llm/request.py#L252) would copy it into the request's
   `timeout_seconds`, but finds nothing. The provider's own `timeout_seconds` applies instead, capped by what
   is left of the turn.

## On the Cortensor Portal

One diagnostic turn on 18 December 2026 (13:31 UTC; preset `cortensor-portal`, `oss-20b`, 480 s turn; the
"typed tool arguments" probe from `scripts/provider_matrix.py`):

| Request | Tools offered | Sent with timeout | Answer |
|---|---|---|---|
| fact extraction (`reflect`) | `submit_output`, forced | 477 s | HTTP 504 `router_timeout` after 438 s |
| the agent's own request | the probe's tool, `auto` | 39 s | HTTP 503 `router_capacity_full` after 4 s |

The run's `context.phase_hints.filtered` event listed the same two dropped keys. The extraction failure
was recorded only as `brain.auto_fact_extraction.skipped` (`TIMEOUT: openai timeout: HTTP 504`); the turn
ended with `ProviderError`, whose `details` carry the Portal's `upstream_code` and the gateway request id.
This is one run, not a rate.

## Safe evidence

No key, no network beyond 127.0.0.1; a temporary home deleted on exit; the agent has no tools. The 503
body is the Portal's public error format; no account data.

## In Follow-Through

Follow-Through leaves `brain.auto_fact_extraction` at its default, so each reading turn also sends one
extraction request first. On the hosted model that request answers in seconds; on the Portal it took most
of the turn ([`LEARNED.md`](../../LEARNED.md#cortensor-portal)).
