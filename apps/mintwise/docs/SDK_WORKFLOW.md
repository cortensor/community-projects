# How Mintwise uses the OpenMinion SDK

Mintwise is a thin application around one OpenMinion `Agent`. The SDK runs the model and the tools. Mintwise owns the facts, the checks and the output.

```text
user asks  ->  Agent (local model, read-only tools)  ->  tool results go into a ledger
                                  |                              |
                                  v                              v
                         model writes a brief  ->  grounding check against the ledger
                                                      |             |
                                                   passes        fails twice
                                                      |             |
                                               brief printed   plain template brief
                                                               built from the ledger
```

## The pieces

| Step | OpenMinion part | Code |
|---|---|---|
| Runtime from a config file | `APIRuntime.from_config_path` | `agent.py`, `Mintwise.__init__` |
| One agent per request | `Agent(runtime, instructions, tools)` | `Mintwise._agent` |
| Read-only tools | `@tool(min_scope="READ_ONLY", idempotent=True)` | `tools.py`: `check_token`, `scan_wallet` |
| A tool that changes a file | `@tool` with no scope, so it needs approval | `tools.py`: `watch_token` |
| One turn | `Agent.run(message, session_id, timeout_seconds)` | `Mintwise.brief` |
| A correction turn in the same conversation | the `session_id` from the first result | `Mintwise.brief` |
| A follow-up question later | `Agent(session_id=...)` | `Mintwise.follow_up` |
| Human approval | `approval_callback=` on `run` | `cli.py`, `_approve` |
| Timeouts | `TurnTimeoutError` | `Mintwise.brief` |

## What the application adds

1. **Facts stay outside the model.** Each tool returns a short text block and also records structured entries in a ledger. The final printout always shows those facts, straight from the data.
2. **Address guard.** A small model sometimes changes the case of a letter or drops a character when it copies a 44-character address. Tools only act on addresses the user supplied. A near match (up to three edits) is corrected, and anything else is refused (`tools.snap`).
3. **Grounding check.** Every figure in the model's brief must appear in the tool output, the brief must name each token that has warnings, it must admit when an address could not be checked, and it must not give advice or call a token safe (`grounding.py`).
4. **One correction turn, then a fallback.** A brief that fails gets one correction turn in the same session. If it fails again, or the model times out, Mintwise prints a plain brief built from the same facts and says why.
5. **Headline from the data.** The headline and the "look first" pick come from the rule engine (`flags.py`), not from the model.

## Data sources

Read-only and keyless: CoinGecko onchain data (GeckoTerminal API) for token info and pools, and a public Solana RPC (`getTokenAccountsByOwner`) for the tokens in a public wallet address. Mintwise never asks for a wallet connection, a key or a signature.

## Rules behind the flags

The same rules as the Secondlook Android app. They are in `flags.py`: mint and freeze authority, liquidity, holder spread, market age, sell pressure, trust score and holder count. A signal the data source does not report is shown as "not reported" and never counted as safe.
