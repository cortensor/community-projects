# Building Blocks Tested

Reference environment: OpenMinion 0.1.26, Python 3.12, Linux x86_64 and
llama.cpp b13146. The project uses a local Qwen model over an OpenAI-compatible
endpoint. See the demo transcript for the concrete model, tool call and session.

| Component | What the app exercises |
| --- | --- |
| Python SDK | `APIRuntime.from_config_path`, the `Agent` context manager, and `Agent.run`. |
| Provider configuration | An OpenAI-compatible base URL and model alias, with an API key sourced from an environment variable. |
| Tools and permissions | A single idempotent `READ_ONLY` SDK tool, constrained to the requested weekday and synthetic roster. Business writes require a terminal approval outside the agent. |
| Session and diagnostics | `AgentRunResult.session_id` and `run_state` correlate the visible CLI result with the SDK run. |
| Application state | Separate CLI processes observe the same SQLite board. The transition tests cover denial, uncovered tasks, and reminders that clear after acceptance. |

Portal, Gemma4, delegation, persistent conversation resumption, and SDK task
scheduling were outside the tested scope.

## Rough edges reproduced

### Automatic fact extraction adds a blocking model step

Run the Wednesday sample after removing
`brain.auto_fact_extraction.enabled: false` from the generated configuration.
Inspect outbound model request bodies with a local development proxy. Expect
the first request for this small workflow to concern caregiver availability.
We observed a preceding forced `submit_output` call asking for
`UserMessageCandidateReport` candidates. This auxiliary request delayed the
lookup and made the small-model integration harder to diagnose. Setting
`brain.auto_fact_extraction.enabled=false` removed this request.
This is documented SDK behavior. See
[Understanding turn budgets and token cost](https://github.com/openminion/openminion/blob/main/docs/turn-budgets.md#automatic-fact-extraction).

### Local native tool compatibility

With fact extraction off, set the provider's `tool_call_strategy` to
`native`, use Qwen2.5-1.5B-Instruct with llama.cpp b8200 and `--jinja`,
and run the Wednesday sample with an empty state directory. Expect the
available model-backed lookup to produce a proposed assignment. The server
logged a grammar parsing failure and the SDK returned `completed` without
executing the application tool in that run. CareRelay rejected the empty
proposal. This is a compatibility observation for this provider/model pair.

Safe evidence from the local server log:

```text
parse: error parsing grammar: number of repetitions exceeds sane defaults, please reduce the number of repetitions
llama_grammar_init_impl: failed to parse grammar
```

With llama.cpp b13146 the SDK successfully dispatched the lookup. On the
two-CPU reference environment, the subsequent SDK turn exceeded a 240-second
deadline during follow-up inference. The app uses a seven-minute overall
deadline for the CPU reference, while still aborting on timeout and requiring
a human approval before assignments are written.

The b13146 run also recorded one HTTP 500 with the message
`The model produced output that does not match the expected peg-native format`.
The runtime retried and then dispatched the correct lookup. The affected
model phase was `freshness_classify`, before the availability call. A concise
phase-by-phase diagnostic would distinguish this provider parser error from
failures in app tools.
