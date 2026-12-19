# Andal offline replay

Recorded upstream answers replayed through the gateway, no network: 2 calls.

| | usable answers |
|---|---|
| first upstream reply as-is (what the agent gets without Andal) | 0/2 (0%) |
| Andal, same recorded replies | 1/2 (50%) |

Replayed answer identical to the one delivered live: 2/2.

## Calls Andal rescued

| call | model | what the gateway did |
|---|---|---|
| 7551f2e3e153 | portal/oss-20b | retry:upstream_tool_contract, forced_tool_emulated, retry:upstream_tool_contract, reask_with_error, forced_tool_call_from_content |

# Strict vs default, replayed offline

2 recorded calls through today's gateway, once with the default profile and once with `strict: true` (lossless and transport repairs only).

| | usable answers |
|---|---|
| first upstream reply as-is | 0/2 |
| Andal, default | 1/2 |
| Andal, strict | 1/2 (+0 that strict would have re-asked; no recorded answer to replay) |

| call | model | default | strict | lenient repairs the default used |
|---|---|---|---|---|
| 7551f2e3e153 | portal/oss-20b | usable | usable | - |
| ce0aed534b28 | portal/oss-20b | not usable | not usable | - |
