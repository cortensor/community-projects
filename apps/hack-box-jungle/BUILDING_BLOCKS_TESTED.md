# Building Blocks Tested

OpenMinion 0.1.27 from PyPI, Python 3.12, Linux x86_64. Models through Cortensor Portal unless noted.

Sixteen findings. Three were new, and we reported them with a script that reproduces each one with no key and no network: [#1272](https://github.com/openminion/openminion/issues/1272), [#1273](https://github.com/openminion/openminion/issues/1273) and [#1274](https://github.com/openminion/openminion/issues/1274). For #1272 the maintainers accepted a fix in the documentation, and we sent it: [#1298](https://github.com/openminion/openminion/pull/1298). For the other two they asked us to wait while they decide how it should behave. Where a finding was already reported by someone else, we link that report. The rest is what we measured on Portal.

| Block | How we used it | Result |
|---|---|---|
| `Agent` | Two roles: one compares with no tools and answers one number, the other one writes the list with a tool. A new agent for each question | Works |
| Several `Agent` at once | Two questions at the same time, and for the hands the same question twice: the first good answer wins | Works in our tests. `cancel_event` stops the slower one |
| `timeout_seconds` | A limit for each turn | It covers the retries inside the turn too. See 7 |
| `@tool` with `READ_ONLY` | `submit_groups`; also `read_code` and `submit_review` in the optional judge | Works, and runs with no approval prompt |
| `forced_tools` | In the judge, makes the first step read the code | Works |
| `instructions` | The method and the safety rule | Cut short without a warning. See 1 |
| `context.identity_budget` | Tried to fit longer instructions | Cannot go above the limit of the purpose; a larger value only changes how the sections share it. See 2 |
| `task_update` | Added by the runtime to the first tool call | Gemma4 filled it wrong and the tool did not run. See 3 |
| `brain.auto_fact_extraction` | Turned off | The switch works and saves one model call per turn. Related: [#746](https://github.com/openminion/openminion/issues/746) |
| Freshness check | Not chosen, runs by itself | Finished answers were lost behind it. We replaced the function. See 4 |
| `cancel_event` | Stops the turn when the decision is saved | Works, but raises a plain `RuntimeError`. See 5 |
| Closure judge | Not chosen, runs by itself | Can replace the model's answer. See 6 |
| `ProviderError`, `TurnTimeoutError` | Another try, and then the report comes out without the AI | Works |
| Portal setup preset | `openminion setup --provider cortensor-portal` | Works on the first try |
| `provider_config_overrides` of a model connection | The timeout and the address of the provider | Used only when the run names that connection. A default run reads `providers.openai`. See 11 |
| The entry prompt | Not chosen, written by the runtime | It names tools that the request does not offer. See 10 |
| `providers.openai.max_tokens` | Left at 0 | Nothing is sent, so the model has no limit of ours. See 12 |
| Memory, skills, delegation, approvals | Not used | Not tested |

## Details

**1. Long instructions are cut.** Our solved examples and half of the rules never reached the model. Already reported as [#811](https://github.com/openminion/openminion/issues/811). Workaround: keep `instructions` under about 600 characters and put the method in the message. Our test `test_full_turn_hides_secrets_and_keeps_every_instruction` fails if this comes back.

**2. `context.identity_budget.total_tokens` cannot go above the limit of the purpose.** Reported by us as [#1272](https://github.com/openminion/openminion/issues/1272). There are two numbers here: the budget you configure, and the fixed limit of the purpose (160 tokens for `decide`). The code takes the smaller of the two, so 1200 still means 160. A larger value is not ignored, though: each section gets its share from the configured number before the limit is applied, so one section can then take the whole 160 instead of its usual 64. That is why 1200 keeps 647 characters below and not 246. It is more, and still less than half of the text.

```bash
python docs/repros/identity_budget_only_lowers.py
```

```text
total_tokens=None: kept 246 characters, truncated=True, cap used=160
total_tokens=80: kept 129 characters, truncated=True, cap used=80
total_tokens=1200: kept 647 characters, truncated=True, cap used=160
```

Expected: 1200 fits all 1,621 characters, or loading the config warns that the value is above the limit of the purpose. The maintainers corrected our first wording, which said that a larger value changes nothing. They then scoped the fix to the documentation, with no change to the limit, and that is pull request [#1298](https://github.com/openminion/openminion/pull/1298).

**3. A wrong optional `task_update` stops the tool.** Gemma4 sent `"operation": "start"` with no objective, and `read_code` never ran. Already reported as [#719](https://github.com/openminion/openminion/issues/719). Workaround: give the model the exact value to send.

**4. The freshness call can lose a finished answer.** When the model calls a tool without freshness data, OpenMinion holds that call and first asks the model whether the request depends on current facts. On Portal this second call failed all six times we logged it: five with 502 `model_tool_contract_violation` after 32 to 118 seconds, and one with no answer in 400 seconds. Twice, OSS-20B had already written a good tool call, and it was lost while the turn waited. Our tools are local, so the question is never useful here, and we found no setting to turn it off. Workaround: [quiet.py](src/check_audit/quiet.py) replaces the function, and `test_the_answer_is_not_held_by_another_question` fails if the call comes back. Related: [#635](https://github.com/openminion/openminion/issues/635), [#718](https://github.com/openminion/openminion/issues/718).

**5. Cancel has no error type of its own.** The caller has to catch `RuntimeError`. Already reported as [#952](https://github.com/openminion/openminion/issues/952).

**6. The answer can be replaced.** When the closure judge failed, the text became "closure judgment unavailable" and `run_state` stayed `completed`. Already reported as [#1021](https://github.com/openminion/openminion/issues/1021) and [#1207](https://github.com/openminion/openminion/issues/1207).

**7. The limit of a turn includes its own retries.** We gave a turn 420 seconds, a little more than the slowest good answer. The provider returned 502 after 176 seconds, OpenMinion asked again inside the same turn, and the second answer was right but arrived 21 seconds after the limit. This is how it is documented, but it is easy to miss: the limit has to cover two or three requests, not one.

**8. Some right answers come as text.** With one tool and clear instructions, OSS-20B wrote the arguments of the call as plain JSON text, with `"operation": "submit_groups"`. The text was right for five of six pairs, and we threw it away. Now `AgentRunResult.text` goes through the same checks as the tool.

**9. Cancel frees the agent, not the network.** `cancel_event` stops our turn at once. On Portal, the question we left behind seems to keep its place: after a few cancelled questions, new ones got `router_capacity_full` for several minutes. So asking again has a price, and we send the same question twice at most.

**10. The prompt names tools that the request does not offer.** With `Agent(tools=[submit_groups])` the request offers one function. The system prompt of the same request says "Use respond(answer=..., freshness=...) for a direct answer" and "Use the clarify tool", and lists `enabled_tools: agent.get, agent.list, browser, ... exec.run`. None of them is in `tools`. A model that obeys the prompt calls `respond`, and the turn ends with `ProviderError (openai response returned an unsupported tool)`. With `tools=[]` the request has no tools at all, and the prompt says the same. Reported by us as [#1273](https://github.com/openminion/openminion/issues/1273).

```bash
python docs/repros/prompt_names_tools_not_offered.py
```

```text
the turn failed with ProviderError: ... (openai response returned an unsupported tool)
functions offered in the main request: ['submit_number']
the system prompt of that request says 'Use respond(': True
```

On Portal this is the likely cause of an error we could not explain: `oss-20b` got 502 "Model returned a function that was not advertised in this request" four times, each after 156 to 182 seconds. Portal hides the name of the function, so we cannot prove that it was `respond`.

**11. Settings of the default model connection are not used.** The config that `openminion setup` writes has each value in two places: in `providers.openai`, and in the `provider_config_overrides` of the agent's model connection, which is marked `"default": true`. When the two are different, the provider wins, so a setting written only in the connection does nothing. Workaround: [configure.py](src/check_audit/configure.py) writes every value in both places. Reported by us as [#1274](https://github.com/openminion/openminion/issues/1274).

```bash
python docs/repros/default_connection_overrides_ignored.py
```

```text
connection 'cortensor-portal': default=True, its base_url is server A
requests to A (the connection): 0
requests to B (the provider):   4
```

**12. Gemma4 thinks for about 500 tokens before every answer.** We first read this as a limit of 500. It is not: `finish_reason: "length"` is in none of our logs, and OpenMinion sent no `max_tokens` in any of the 78 requests we logged. Asked directly, with no tools, for an answer of one digit, Gemma4 answered 5 of 7 questions, all right, in 51 to 72 seconds, and each answer cost 481 to 707 completion tokens. The other two gave nothing in 120 seconds. With streaming, the first byte came after 20.7 seconds, and then about ten tokens a second of reasoning. So a one-digit answer takes a minute, and a question that needs more thinking runs out of time. This is why the comparer gets one small question at a time.

**13. Gemma4 can stop with nothing.** Once it ended with `finish_reason: "stop"`, 354 completion tokens, empty content and no tool call, after 156 seconds. Its reasoning ended with "I will submit the review based on my findings", and then nothing came. OpenMinion turns an empty answer into `EMPTY_PROVIDER_RESPONSE ... after configured retries`. Related: [#602](https://github.com/openminion/openminion/issues/602).

**14. `task_update.user_quote` costs Gemma4 a minute.** The schema asks for the user's words "verbatim". Gemma4 copied our whole message into the tool call: 1,144 characters of arguments, 613 completion tokens, 87 seconds. OSS-20B, on the same call, wrote 31 characters in 143 tokens. With a slow model, an optional field that asks for a copy is expensive. Related: [#719](https://github.com/openminion/openminion/issues/719).

**15. A short question becomes a long prompt.** The same question costs 2,580 prompt tokens through OpenMinion and 203 when sent directly. The user text is sent twice (in the system message as `[TASK HEADER] query:` and as the user message), and the `Active state` JSON is cut in the middle of a string. The size is already known: [#619](https://github.com/openminion/openminion/issues/619). We did not find a report for the repeated text or the cut JSON.

**16. An answer that says 200 can be an error.** With `stream: true`, Portal sent this inside an HTTP 200 stream, after 31.5 seconds: `{"error":{"code":"router_v4_stream_incomplete","message":"Router V4 stream ended without a terminal frame."}}`. A client that only checks the status sees an empty answer. We did not test OpenMinion with streaming on Portal.

## What Portal answered

Every request that went through OpenMinion to Portal in our logs (`runs/`, not in the repository because they hold whole prompts):

| Model | What came back | Times | Seconds |
|---|---|---|---|
| `oss-20b` | 200 | 11 | 75 to 301 |
| `oss-20b` | 503 `router_capacity_full` | 31 | 4 to 7 |
| `oss-20b` | 502 `model_tool_contract_violation` | 7 | 32 to 182 |
| `oss-20b` | nothing, until our own limit | 19 | 400 to 602 |
| `gemma4` | 200 (one of them empty) | 4 | 87 to 156 |
| `gemma4` | 502 `model_tool_contract_violation` | 3 | 74 to 96 |
| `gemma4` | nothing, until our own limit | 3 | 400 |

All 31 answers of "capacity full" came in one window of 16 minutes. It began while the last of nine hanging requests of ours were still open, and went on after we had stopped waiting for them. We had filled the places of the model ourselves: see 9.

The strict tool check does not need OpenMinion to fail. Sent directly to `oss-20b`, four tries each: a plain "hello" passed 4 of 4, our small `submit_review` tool passed 1 of 4, and the same with `reasoning_effort: low` passed 0 of 4. Every failure was a 502 after 22 to 82 seconds. The forced `submit_output` call of OpenMinion never passed in our logs: 0 of 14. That side is already reported as [#1257](https://github.com/openminion/openminion/issues/1257).

## How we measured

`tools/measure_proxy.py` sits between OpenMinion and the provider and logs each request without the key. `tools/show_log.py` prints the summary.
