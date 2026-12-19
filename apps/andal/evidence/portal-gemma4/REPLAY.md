# Andal offline replay

Recorded upstream answers replayed through the gateway, no network: 37 calls.

| | usable answers |
|---|---|
| first upstream reply as-is (what the agent gets without Andal) | 13/37 (35%) |
| Andal, same recorded replies | 29/37 (78%) |

Replayed answer identical to the one delivered live: 37/37.

## Calls Andal rescued

| call | model | what the gateway did |
|---|---|---|
| 2d0383fc4642 | portal/gemma4 | retry:upstream_tool_contract, forced_tool_emulated, retry:forced_tool_missing, reask_with_error, tool_call_recovered_from_text |
| 2ebd6fa74301 | portal/gemma4 | retry:upstream_tool_contract, forced_tool_emulated, forced_tool_call_from_content |
| 3ae13a9b9960 | portal/gemma4 | retry:upstream_tool_contract, forced_tool_emulated, retry:network, failover:portal/oss-20b, forced_tool_call_from_content |
| 51d1631beee1 | portal/gemma4 | retry:upstream_tool_contract, forced_tool_emulated, forced_tool_call_from_content |
| 59efe83f17f4 | portal/gemma4 | retry:network, failover:portal/oss-20b, retry:http_502, failover:portal/qwen, retry:network, failover:portal/gemma4, retry:upstream_tool_contract, forced_tool_emulated, tool_call_recovered_from_text, tool_args_schema_conformed, tool_args_extra_dropped |
| 5a040e7b1799 | portal/gemma4 | retry:network, failover:portal/oss-20b, retry:upstream_tool_contract, forced_tool_emulated, tool_call_recovered_from_text, tool_args_schema_conformed, tool_args_extra_dropped |
| 5ab442e62eb3 | portal/gemma4 | retry:upstream_tool_contract, forced_tool_emulated, retry:forced_tool_missing, reask_with_error, retry:forced_tool_missing, reask_with_error, retry:forced_tool_missing, reask_with_error, forced_tool_call_from_content, tool_args_schema_conformed, tool_args_extra_dropped |
| 62ec75a2d3f9 | portal/gemma4 | retry:upstream_tool_contract, forced_tool_emulated, forced_tool_call_from_content |
| 8d01c18af216 | portal/gemma4 | retry:network, failover:portal/oss-20b, retry:upstream_tool_contract, forced_tool_emulated, forced_tool_call_from_content |
| 9a3ef3f163ef | portal/gemma4 | retry:upstream_tool_contract, forced_tool_emulated, retry:forced_tool_missing, reask_with_error, forced_tool_call_from_content |
| 9fca9b4fd383 | portal/gemma4 | retry:upstream_tool_contract, forced_tool_emulated, retry:forced_tool_missing, reask_with_error, forced_tool_call_from_content |
| c54d6030573b | portal/gemma4 | retry:network, failover:portal/oss-20b |
| c5dfb52a0c13 | portal/gemma4 | retry:network, failover:portal/oss-20b, retry:upstream_tool_contract, forced_tool_emulated, forced_tool_call_from_content |
| dd8066a49f86 | portal/gemma4 | retry:upstream_tool_contract, forced_tool_emulated, forced_tool_call_from_content |
| debbaea68840 | portal/gemma4 | retry:upstream_tool_contract, forced_tool_emulated, forced_tool_call_from_content |
| e066f4cd071c | portal/gemma4 | retry:upstream_tool_contract, forced_tool_emulated, forced_tool_call_from_content |

# Strict vs default, replayed offline

37 recorded calls through today's gateway, once with the default profile and once with `strict: true` (lossless and transport repairs only).

| | usable answers |
|---|---|
| first upstream reply as-is | 13/37 |
| Andal, default | 29/37 |
| Andal, strict | 26/37 (+1 that strict would have re-asked; no recorded answer to replay) |

| call | model | default | strict | lenient repairs the default used |
|---|---|---|---|---|
| 059d6fd5935e | portal/gemma4 | usable | usable | - |
| 2ab96b83c241 | portal/gemma4 | usable | usable | - |
| 2d0383fc4642 | portal/gemma4 | usable | usable | - |
| 2ebd6fa74301 | portal/gemma4 | usable | usable | - |
| 3ae13a9b9960 | portal/gemma4 | usable | usable | - |
| 51d1631beee1 | portal/gemma4 | usable | usable | - |
| 5704baef88f9 | portal/gemma4 | not usable | not usable | - |
| 59037552a2ad | portal/gemma4 | not usable | not usable | - |
| 59efe83f17f4 | portal/gemma4 | usable | not usable | tool_args_extra_dropped |
| 5a040e7b1799 | portal/gemma4 | usable | needs a new sample | tool_args_extra_dropped |
| 5ab442e62eb3 | portal/gemma4 | usable | not usable | tool_args_extra_dropped |
| 5e4e3a5c97d1 | portal/gemma4 | usable | usable | - |
| 62ec75a2d3f9 | portal/gemma4 | usable | usable | - |
| 77e945f38032 | portal/gemma4 | usable | usable | - |
| 7e139fc4115a | portal/gemma4 | usable | usable | - |
| 8928ad001532 | portal/gemma4 | not usable | not usable | - |
| 8d01c18af216 | portal/gemma4 | usable | usable | - |
| 9a3ef3f163ef | portal/gemma4 | usable | usable | - |
| 9adb8155fb06 | portal/gemma4 | not usable | not usable | - |
| 9fca9b4fd383 | portal/gemma4 | usable | usable | - |
| a1c51c975eae | portal/gemma4 | usable | usable | - |
| a1c92c2669f3 | portal/gemma4 | usable | usable | - |
| a3779f7f0d1c | portal/gemma4 | usable | usable | - |
| c54d6030573b | portal/gemma4 | usable | usable | - |
| c5dfb52a0c13 | portal/gemma4 | usable | usable | - |
| ca22db3602db | portal/gemma4 | usable | usable | - |
| ccc233d82fe1 | portal/gemma4 | usable | usable | - |
| d2d97b4f7cb6 | portal/gemma4 | not usable | not usable | - |
| da325f33eb11 | portal/gemma4 | not usable | not usable | - |
| dd7bce4c6d67 | portal/gemma4 | usable | usable | - |
| dd8066a49f86 | portal/gemma4 | usable | usable | - |
| debbaea68840 | portal/gemma4 | usable | usable | - |
| e066f4cd071c | portal/gemma4 | usable | usable | - |
| e32f4327bf57 | portal/gemma4 | not usable | not usable | - |
| e689bdfc51dc | portal/gemma4 | usable | usable | - |
| e70fd5658712 | portal/gemma4 | usable | usable | - |
| f499914e352d | portal/gemma4 | not usable | not usable | - |
