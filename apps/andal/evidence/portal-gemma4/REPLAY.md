# Andal offline replay

Recorded upstream answers replayed through the gateway, no network: 11 calls.

| | usable answers |
|---|---|
| first upstream reply as-is (what the agent gets without Andal) | 4/11 (36%) |
| Andal, same recorded replies | 10/11 (91%) |

Replayed answer identical to the one delivered live: 11/11.

## Calls Andal rescued

| call | model | what the gateway did |
|---|---|---|
| 2d0383fc4642 | portal/gemma4 | retry:upstream_tool_contract, forced_tool_emulated, retry:forced_tool_missing, reask_with_error, tool_call_recovered_from_text |
| 3ae13a9b9960 | portal/gemma4 | retry:upstream_tool_contract, forced_tool_emulated, retry:network, failover:portal/oss-20b, forced_tool_call_from_content |
| 51d1631beee1 | portal/gemma4 | retry:upstream_tool_contract, forced_tool_emulated, forced_tool_call_from_content |
| 59efe83f17f4 | portal/gemma4 | retry:network, failover:portal/oss-20b, retry:http_502, failover:portal/qwen, retry:network, failover:portal/gemma4, retry:upstream_tool_contract, forced_tool_emulated, tool_call_recovered_from_text, tool_args_schema_conformed, tool_args_extra_dropped |
| 62ec75a2d3f9 | portal/gemma4 | retry:upstream_tool_contract, forced_tool_emulated, forced_tool_call_from_content |
| 8d01c18af216 | portal/gemma4 | retry:network, failover:portal/oss-20b, retry:upstream_tool_contract, forced_tool_emulated, forced_tool_call_from_content |

# Strict vs default, replayed offline

11 recorded calls through today's gateway, once with the default profile and once with `strict: true` (lossless and transport repairs only).

| | usable answers |
|---|---|
| first upstream reply as-is | 4/11 |
| Andal, default | 10/11 |
| Andal, strict | 9/11 (+0 that strict would have re-asked; no recorded answer to replay) |

| call | model | default | strict | lenient repairs the default used |
|---|---|---|---|---|
| 2d0383fc4642 | portal/gemma4 | usable | usable | - |
| 3ae13a9b9960 | portal/gemma4 | usable | usable | - |
| 51d1631beee1 | portal/gemma4 | usable | usable | - |
| 59efe83f17f4 | portal/gemma4 | usable | not usable | tool_args_extra_dropped |
| 62ec75a2d3f9 | portal/gemma4 | usable | usable | - |
| 7e139fc4115a | portal/gemma4 | usable | usable | - |
| 8d01c18af216 | portal/gemma4 | usable | usable | - |
| a1c92c2669f3 | portal/gemma4 | usable | usable | - |
| d2d97b4f7cb6 | portal/gemma4 | not usable | not usable | - |
| e689bdfc51dc | portal/gemma4 | usable | usable | - |
| e70fd5658712 | portal/gemma4 | usable | usable | - |
