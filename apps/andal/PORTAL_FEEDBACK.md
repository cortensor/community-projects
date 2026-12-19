# Cortensor Portal: product feedback from live agent traffic

These are findings from running OpenMinion 0.1.27 agents through Andal against the Cortensor Portal API
(`https://api.cortensor.app/v1/chat/completions`). The traffic came from a free-plan account on 2026-12-18,
17:56–21:04 UTC+7. That evening the Portal status page reported "Partial service disruption".

The evidence is the gateway ledger, which has one line per request. The bench evidence is in `evidence/portal-*/`,
and the full traces are in the local `runs/`. Portal error bodies carry no request id, so each row below is
identified by the timestamp and the Andal ledger id.

## What Portal returned: single-attempt calls

The table counts single upstream attempts only, so Andal's retries do not inflate the latency figures. There are 50 calls.

| Outcome | Calls | Median latency | Max |
|---|---|---|---|
| HTTP 200 | 16 | 68 s | 222 s |
| 502 `model_tool_contract_violation`: "Model tool arguments do not match the advertised schema." | 10 | 80 s | 141 s |
| 503 `router_capacity_full` | 10 | 4 s | 5 s |
| client timeout at 300 s | 8 | 300 s | 302 s |
| 502 `model_tool_contract_violation`: "Model response did not contain the required tool call." | 3 | 39 s | 64 s |
| 502 `model_tool_contract_violation`: "Model returned a function that was not advertised in this request." | 1 | 196 s | 196 s |
| 500 `router_v4_internal_error` | 1 | 170 s | 170 s |
| 502 `model_completion_error` | 1 | 67 s | 67 s |

Example ledger ids, for anyone who wants to correlate them with Portal logs:
- `0410c91cf06e`, 18:03:40: arguments did not match the schema, after 141 s.
- `068f36beb76d`, 18:25:58: `router_capacity_full`.
- `7051f66fadfc`, 18:27:50: unadvertised function.
- `fe9b4ec63320`, 18:32:26: `router_v4_internal_error`.
- `3e704003820d`, 19:00:27: required tool call missing.

## Findings and suggestions

1. **Server-side tool-contract validation discards the model's answer.** Portal checks tool arguments and
   tool names against the request's schema, which is good. When the check fails, though, it returns a 502
   without the rejected message, so the client cannot repair it.
   - Most of these failures are easy to repair: a null optional field, a stringified number, an extra key, or a
     tool name in the wrong case. `andal fuzz` repairs 60 of 60 such mutations deterministically.
   - Through Portal, that same output is lost, and the client pays the whole generation (median 80 s) for nothing.
   - **Suggestion:** return the rejected message in the error body, for example
     `error.rejected_message`. Alternatively, offer a request flag such as `tool_validation: "off" | "report"`
     so the client can validate and repair the message itself.
   - **What Andal does meanwhile (`forced_tool_emulated`):** it re-asks the same model without tools for plain JSON
     arguments, then builds and schema-conforms the call itself. This worked live: the agent got a valid call
     after Portal had 502'd.

2. **Tool-contract failures cost a full generation and still count against quota.** Failed upstream
   requests count toward the 200k-token per 2 h window. A client that retries a contract failure two or three
   times can spend its quota on answers it never sees.
   - **Suggestion:** do not charge for, or charge less for, responses that Portal itself rejected.

3. **Capacity errors are fast and well-labelled. Keep that.** `router_capacity_full` arrives in about 4 s with a
   clear code, which makes it easy to fail over to another model. On 18 Dec, `oss-20b` returned it repeatedly while
   `gemma4` answered in about 32 s.
   - **Suggestion:** add a `Retry-After` header, and advertise which models currently have capacity, for
     example in `/v1/models`, so routers can pick a model before sending.

4. **Error bodies carry no request id.** This makes support requests and correlation impossible from the
   client side.
   - **Suggestion:** add an `X-Request-Id` header, or an `id` field in the error object.

5. **Latency makes OpenMinion's default turn budgets unusable.** One OpenMinion turn makes 7–10 LLM calls.
   - At a median of 68 s per successful call, with timeouts at 300 s, a single turn takes 10–30 minutes.
   - With a 900 s turn timeout, all 4 bench tasks timed out on both arms (`evidence/portal-oss-20b-t900/`).
   - **Suggestion:** publish p50 and p95 latency per model on the status page. Also document recommended
     client timeouts for agent frameworks.

## Suggestion: expose /validate through Portal

Cortensor's `/validate` v2 (verdicts VALID / INVALID / RETRY / NEEDS_SPEC, `policy.redundancy`) is what an agent's permission check wants: redundant judgment by the network itself, with a verdict contract. Portal returns 404 for every `/validate` and `/delegate` path we tried, so Portal users rebuild it at application level with several pinned models (our trust gate). Exposing `/v1/validate` on Portal, with the same key and metering, would let builders swap that panel for one call. Andal ships a `CortensorValidator` for the v2 request shape, ready for it.

## Status page versus observed behaviour

On 2026-12-18 the 7-day status page showed a success rate of 45.9% (1,564 of 3,409 requests), p50 latency of
23.6 s and p95 latency of 436.6 s. Our single-attempt sample is small (50 calls). It is consistent with that page:
16 of 50 attempts returned HTTP 200 (32%).

## Later the same evening (21:00–22:35)

- At 21:23 and 21:26, all three models (`oss-20b`, `qwen` and `gemma4`) returned `503 router_capacity_full` at the same time. Failing over between Portal models cannot help in that case.
  - **Suggestion:** say in the error body whether the capacity limit is per model or router-wide, so clients know whether failing over is worth trying.
- `qwen` failed every one of our 12 trust-gate requests between 21:31 and 22:31: timeouts, then 503s. In the same window, `oss-20b` and `gemma4` answered most requests in 40–60 s.
  - **Suggestion:** show per-model availability on the status page.

## Reliability cards

`evidence/PORTAL_CARD.md` gives per-model numbers from every committed ledger. On a single attempt, Portal's error mix was as follows:

| Model | Router capacity | Tool contract (502) | Network or timeout |
|---|---|---|---|
| gemma4 | 11 | 10 | 4 |
| oss-20b | 4 | 12 | 10 |

Of these, the tool-contract 502 is the error clients can do the most about. The gateway already turns it into a delivered call by emulating the forced tool call. It would be cheaper still if Portal returned the rejected arguments in the error body.

