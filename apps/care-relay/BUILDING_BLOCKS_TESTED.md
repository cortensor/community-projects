# Building Blocks Tested

Reference environment: OpenMinion 0.1.26, Python 3.12, Linux x86_64 and
llama.cpp b13146. The project uses a local Qwen model over an OpenAI-compatible
endpoint. See the demo transcript for the concrete model, tool call and session.

| Component | What the app exercises |
| --- | --- |
| Python SDK | `APIRuntime.from_config_path`, the `Agent` context manager, and `Agent.run`. |
| Provider configuration | An OpenAI-compatible base URL and model alias, with an API key sourced from an environment variable. |
| Tools and permissions | A single idempotent `READ_ONLY` SDK tool, constrained to the requested weekday and synthetic roster. Business writes require a terminal approval outside the agent. |
| Turn metadata | `tool_execution_count` and `tool_verified` are read from `AgentRunResult.metadata` to confirm the lookup actually ran (see Finding 3). |
| Session and diagnostics | `AgentRunResult.session_id`, `run_state` and the metadata counters correlate the visible CLI result with the SDK run. |
| Application state | Separate CLI processes observe the same SQLite board. Eight unit tests cover the metadata gate, denial, uncovered tasks, ambiguous proposals, and reminders that clear after acceptance. |

Portal, Gemma4, delegation, persistent conversation resumption, and SDK task
scheduling were outside the tested scope.

## Findings

### 1. Automatic fact extraction adds a blocking model step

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

### 2. Local native tool compatibility

With fact extraction off, set the provider's `tool_call_strategy` to `native`,
use Qwen2.5-1.5B-Instruct with llama.cpp b8200 and `--jinja`, and run the
Wednesday sample with an empty state directory. Expected: an available
model-backed lookup produces a proposed assignment. Actual: the server logged a
grammar parsing failure and the SDK returned `completed` without executing the
application tool in that run. CareRelay rejected the empty proposal. This is a
compatibility observation for this provider/model pair.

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

### 3. Executed-tool evidence already exists in turn metadata but is undocumented

Filed upstream as [openminion/openminion#1095](https://github.com/openminion/openminion/issues/1095);
a substantive fix attempt is open as
[openminion/openminion#1096](https://github.com/openminion/openminion/pull/1096).

`AgentRunResult.run_state == "completed"` does not mean the application tool
ran (Finding 2). While diagnosing that gap we found that 0.1.26 already
attaches per-turn tool evidence to the result, although the docs and the
dataclass only advertise `run_state` and `session_id`:

- `result.metadata["tool_execution_count"]` — how many tool executions the
  runtime performed.
- `result.metadata["tool_verified"]` — `"true"` when every executed tool
  result was verified.
- `result.metadata["tool_results"]` — a JSON array with each executed call's
  name, arguments and outcome.

Reproduce: run any workflow that dispatches a `@tool` and print
`result.metadata`. Expected per the docs: no tool-activity fields documented.
Actual: the fields above are present and stable within the turn lifecycle
(`services/brain/post_execution/postprocess_metadata.py`,
`_attach_tool_result_metadata`).

CareRelay uses these fields as corroborating evidence, not as a success
gate: `evaluate_result` in `care_relay.py` rejects a turn that reports
`completed` with zero executed or unverified tools **and** requires the
application's own tool handler to have recorded exactly one matching
invocation — the metadata records observed activity (an executed-but-failed
call is still activity, and absent metadata is not proof of no execution),
so the required effect is validated in the app. `test_metadata_gate.py` pins
that behavior. After the #1095 maintainer review, fix PR #1096 was narrowed
to this observed-evidence contract (the proposed boolean gate was withdrawn).

## Suggested fixes we would like to see upstream

1. Document `tool_execution_count`, `tool_verified` and `tool_results`, or
   expose them as typed fields on `AgentRunResult` (for example
   `result.tools_executed`). Reported upstream in
   [openminion/openminion#1095](https://github.com/openminion/openminion/issues/1095),
   fix attempt [openminion/openminion#1096](https://github.com/openminion/openminion/pull/1096).
2. Emit a compact per-phase request summary (phase, duration, outcome) so the
   fact-extraction detour in Finding 1 is visible without a proxy.
3. Publish a provider/model/tool-strategy compatibility matrix and surface
   provider-side grammar errors through `AgentRunResult` instead of only the
   server log.
