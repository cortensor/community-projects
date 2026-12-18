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
