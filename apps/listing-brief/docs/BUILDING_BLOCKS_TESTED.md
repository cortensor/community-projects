# Building Blocks Tested

Listing Brief on OpenMinion 0.1.26 (Python 3.13.5), 14 Dec 2026, Asia/Nicosia. Real-model runs used Ollama 0.40.22 on a CPU-only 8-core box with qwen2.5:3b and qwen2.5:7b. No Cortensor Portal or Gemma4 access was available, so neither was tested.

| Building block | What we did | What worked | What did not |
|---|---|---|---|
| Agent execution | `Agent` context manager, `run(..., timeout_seconds=...)`, `result.stats["tool_calls"]`, `result.run_state` | qwen2.5:7b completed a 4-tool run in 415 s with `run_state=completed` | qwen2.5:3b did not finish a useful run (see below). One run ended with `Stopped: turn time limit reached` under the default 300 s turn limit |
| Models / providers | `ollama` provider, `tool_call_strategy` `fallback` (default) and `native` | `native` made qwen2.5 call tools correctly and quickly | `fallback` with qwen2.5:3b: the model wrote the tool call as text with a wrong argument name (`file_name` instead of `path`), then repeated it until `repeated identical tool calls detected` |
| Tools | five `@tool(min_scope="READ_ONLY")` functions taking a file name, not note text | 7B called all four useful tools in a sensible order | 3B and 7B both sometimes invented a directory in front of the file name, so the tools now strip absolute paths to a file name |
| Permissions / approval | `READ_ONLY` scope with the default policy | no approval prompt appeared for read-only tools | `submit_brief` only stores a value in memory and is also marked `READ_ONLY` (`idempotent=False`). We did not exercise a write-scope tool or an approval callback |
| Sessions | explicit `session_id` | the id is honoured and returned | re-using one id across runs carried the earlier tool results into the next run; the model then answered without calling any tool. The CLI now defaults to a fresh id per run |
| Memory | switched off in the demo config (`memory_enabled: false`) to shorten prompts | n/a | not tested |
| Structured output | `output_type=ListingBrief` | n/a | with qwen2.5:3b the final reply was prose, so the run ended in `AgentOutputValidationError`. We moved the hand-in to a `submit_brief` tool and validate it with Pydantic |
| `forced_tools` | `forced_tools=["extract_fields"]` | n/a | after the forced call, the next model request listed only `extract_fields`, so the model could not call `submit_brief`; the run failed with `EMPTY_PROVIDER_RESPONSE`. We removed `forced_tools` |
| Diagnostics | caught `ProviderError` (code `EMPTY_PROVIDER_RESPONSE`), `TurnTimeoutError`, other exceptions; a local proxy logged model calls | the error codes and the run stats were enough to find each failure | `EMPTY_PROVIDER_RESPONSE` does not say whether the model returned nothing or returned something the adapter could not parse |
| Echo provider | two wiring tests | tests pass on 0.1.26: `forced_tools` still gives zero tool calls on echo; `model="echo:echo"` raises a configuration error | an echo run can look like a success |
| Skills, tasks, scheduling, delegation, handoffs, MCP | not used | | |

## Run log

| Model | Tool strategy | Tries | Result |
|---|---|---|---|
| qwen2.5:3b | fallback | 3 | no valid brief (looped, or turn limit) |
| qwen2.5:3b | native, `output_type` | 1 | tools called correctly; final reply was prose, validation error |
| qwen2.5:3b | native, `submit_brief` tool | 5 | two failed because `forced_tools` hid `submit_brief`; one reused an old session and called no tool; one ended with an empty provider response; one ended with repeated identical calls |
| qwen2.5:7b | native, `submit_brief` tool | 2 (Cortensor note, regional sample) | both completed (415 s and 263 s); a brief was handed in and 8 of 8 compared fields matched the deterministic brief each time |

Both 7B runs are the only 7B runs we made; we have no larger sample, so this shows it can work, not how often.
