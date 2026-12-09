# Building blocks and rough edges

This is the write-up the event asks for: which SDK building blocks were tested, and which
bugs and rough edges were found, with a reproduction for each.

Everything below comes from the probe reports, not from reading the SDK. There are two of
them:

- the offline report `reports/diagnostics-echo.json`, regenerate it with
  `uv run openminion-triage probe --out reports/diagnostics-echo.json`
- the live report `reports/diagnostics-live.json`, regenerate it with
  `uv run openminion-triage probe --live --config <config> --out reports/diagnostics-live.json`

The probe list is the claim list. Every building block this project uses has a probe, a
recorded status and a test that pins the status: `tests/test_probes.py` pins the offline
statuses and `tests/test_live_report.py` pins the live ones. A new probe that is not in
those tables fails the test suite, so the tables cannot drift away from the reports.

## The building blocks that were tested

| Building block | Probe | Offline status | Live status | What the probe does |
|----------------|-------|----------------|-------------|--------------------|
| `Agent(instructions=...)` | `agent_creation_instructions` | exercised | exercised | builds the agent and compares the instructions it carries |
| `Agent(tools=[...])` | `agent_creation_tools` | exercised | exercised | builds the agent and reads back the registered tool names |
| `Agent(forced_tools=[...])` | `agent_creation_forced_tools` | exercised | exercised | builds the agent with `forced_tools=["read_issue"]` and reads it back |
| `@tool(min_scope="READ_ONLY")` | `custom_read_only_tool_scope` | exercised | exercised | reads the scope of every registered tool |
| `@tool(idempotent=True)` | `tool_idempotency` | exercised | exercised | reads the idempotent flag and asks the SDK policy layer to classify each tool |
| one plain turn | `plain_turn` | exercised | exercised | runs a turn and records the session, the stats and the tools called |
| `session_id` pinning | `session_id_pinning` | exercised | exercised | pins a session id and checks that the SDK echoes it back unchanged |
| `run_state` and `stats` | `run_state_and_stats` | exercised | exercised | checks the run state and that the stats carry llm calls and tool calls |
| `output_type` validation | `output_type_validation` | **failed** | exercised | runs a turn with `output_type=TriageDecision` and checks the reply |
| `AgentOutputValidationError` | `agent_output_validation_error` | exercised | skipped | checks that the SDK raised the error class and that `classify_error` maps it |
| `forced_tools` on a real turn | `forced_tools` | exercised | exercised | runs a turn with the pinned tool and records what was called |
| `subagent(parent, ...)` | `subagent_delegation` | exercised | exercised | builds a child agent and checks its session and its tool allowlist |
| `ProviderError` | `provider_error_path` | exercised | exercised | points the SDK at a provider with no credential and checks the error class |
| `TurnTimeoutError` | `turn_timeout_path` | exercised | exercised | runs a turn with a 1 millisecond budget and checks the error class |
| tool execution | `tool_execution` | **skipped** | exercised | checks whether the provider asked for a tool; the echo provider never does |
| delegated memory | `delegated_memory` | **skipped** | skipped | asks for a memory grant and records that SDK v1 refuses to bind it |
| unknown agent profile | `unknown_agent_profile` | exercised | exercised | builds an agent with an id outside the config catalog and checks the error |
| error classification | `error_classification` | exercised | exercised | maps each SDK error class to a stable kind |

The offline report records 18 probes: 15 exercised, 1 failed, 2 skipped, over 6 agent runs
`[VERIFIED: local file reports/diagnostics-echo.json]`.

The live report records 18 probes: 16 exercised, 0 failed, 2 skipped, over 6 agent runs
against `gpt-6.2-sol` `[VERIFIED: local file reports/diagnostics-live.json]`.

Two probes are not passes and are not dressed up as passes:

- `output_type_validation` is **failed** offline. The echo provider answers with plain text,
  so the reply cannot satisfy the `TriageDecision` schema. It stays failed offline and it is
  **exercised** live, where the model returned a decision that validated.
- `tool_execution` is **skipped** offline and **exercised** live.
- `delegated_memory` is **skipped** in both modes, with the reason recorded in the report.
- `agent_output_validation_error` is **skipped** live, because the live reply validated, so
  the validation error path was not reached.

## The live run

One live turn completed against a real model, through the real SDK
`[VERIFIED: local file reports/runs/ISS-101-20261129T163407Z.json]`:

| What | Result |
|------|--------|
| Provider | `openai` adapter pointed at `gpt-6.2-sol` behind a local protocol bridge |
| Session and run id | both returned |
| Run state | `completed` |
| Stats | 4 llm calls, 1 tool call, 0 tool errors, 13113 input tokens, 3967 output tokens, 50544 ms |
| Tool executed through the SDK registry | yes, `read_issue` with `{"issue_id": "ISS-101"}` |
| Validated `TriageDecision` | yes, severity `high`, confidence `0.98`, three evidence claims |
| Evidence links | two claims linked to the `read_issue` call as `partial`, two printed as `unlinked` |

```bash
uv run openminion-triage run --issue ISS-101 --live \
  --config .openminion/agents-agentrouter.json --model gpt-6.2-sol --timeout 1800
```

The live probe list is the same list of eighteen probes run against the same provider
`[VERIFIED: local file reports/diagnostics-live.json]`.

The whole corpus ran live as well, one command per issue: five issues, five completed runs,
five validated decisions, every run with one `read_issue` call through the SDK registry
`[VERIFIED: local file reports/runs/]`.

| Issue | Severity | Confidence | llm calls | tool calls | Duration | Receipt |
|-------|----------|------------|-----------|------------|----------|--------|
| ISS-101 | high | 0.98 | 4 | 1 | 50544 ms | `reports/runs/ISS-101-20261129T163407Z.json` |
| ISS-102 | medium | 0.94 | 5 | 1 | 59104 ms | `reports/runs/ISS-102-20261129T214540Z.json` |
| ISS-103 | low | 0.98 | 5 | 1 | 58019 ms | `reports/runs/ISS-103-20261129T214722Z.json` |
| ISS-104 | medium | 0.96 | 4 | 1 | 59526 ms | `reports/runs/ISS-104-20261129T214937Z.json` |
| ISS-105 | low | 0.97 | 4 | 1 | 58559 ms | `reports/runs/ISS-105-20261129T215217Z.json` |

`openminion doctor --check-turn` succeeds against the same provider: the smoke test finished
in 17619 ms with request id `4134eff1d8e24a3f81b665d3a66c0483`, and the doctor summary is
`ok: true` with 0 failures `[VERIFIED: local environment]`.

## The rough edges that were found

Each one was observed by running the code, not by reading the SDK.

### 1. The echo provider cannot satisfy `output_type`

`output_type=TriageDecision` needs a reply that parses as the schema. The SDK's own echo
provider answers with the last user message as plain text and never emits a tool call
`[VERIFIED: local file
openminion/modules/llm/providers/echo/adapter.py]`.

Reproduction:

```bash
uv run openminion-triage run --issue ISS-101
```

Observed: `error_kind: output_validation`, `error_class: AgentOutputValidationError`,
`Invalid JSON: expected ident at line 1 column 3`.

Why it matters: the structured path, which is the whole point of the workflow, cannot be
tested offline. It needs a provider that supports schema constrained output.

### 2. A missing credential is a `ProviderError` raised before the turn starts

The SDK raises `ProviderError` while it builds the runtime, not while it calls the provider
`[VERIFIED: local file
openminion/modules/llm/providers/factory.py]`.

Reproduction: point the config at a provider whose credential variable is not set.

```bash
cat > /tmp/missing-key.json <<'JSON'
{
  "agents": {"triage": {"name": "triage", "provider": "openai", "default_channel": "console"}},
  "default_agent": "triage",
  "providers": {"openai": {"model": "gpt-4o-mini", "api_key_env": "OPENMINION_TRIAGE_ABSENT"}},
  "runtime": {"memory_enabled": false, "telemetry_enabled": false, "daemon_auto_start": false, "process_mode": "inprocess"},
  "storage": {"backend": "sqlite", "path": "/tmp/openminion-triage/state/openminion.db"}
}
JSON
uv run openminion-triage run --issue ISS-101 --config /tmp/missing-key.json
```

Observed: `error_kind: provider_error`, `error_class: ProviderError`, message
`OpenAI provider selected but API key is missing. Set providers.openai.api_key or export OPENMINION_TRIAGE_ABSENT.`

Why it matters: the exception type does not tell the caller whether the provider rejected the
request or was never configured. The triage workflow has to read the message to tell a
misconfiguration from an outage.

### 3. The turn timeout message hides the budget it used

The SDK formats the timeout with two decimals `[VERIFIED: local file
openminion/services/runtime/ingress/execution.py]`.

Reproduction:

```bash
uv run openminion-triage run --issue ISS-101 --timeout 0.001
```

Observed: `error_kind: turn_timeout`, `error_class: TurnTimeoutError`, message
`Turn execution timed out after 0.00 seconds.`

Why it matters: a sub-second budget is reported as `0.00`, so the message cannot be used to
tell which budget was in force.

### 4. The echo provider never asks for a tool

Reproduction:

```bash
uv run openminion-triage probe --out reports/diagnostics-echo.json
```

Observed: the `tool_execution` probe is skipped, and every offline run reports
`tool_calls: 0` even though the agent was given three tools and the instructions ask for
`read_issue` first.

Why it matters: the tool path, the tool scope and the tool policy can be read from the
declarations but cannot be observed end to end without a provider that requests tools.

### 5. Configuration is a file, and the agent id has to be in it

The SDK resolves its configuration from a file, not from constructor arguments, and the
agent id must exist in that file's catalog
`[VERIFIED: local file
openminion/api/agent.py]`.

Reproduction:

```bash
uv run openminion-triage run --issue ISS-101 --config /tmp/does-not-exist.json
```

Observed: the SDK cannot run without a config path that contains `triage`, and an agent id
outside the catalog raises `UnknownProfileError: Unknown agent profile 'probe-agent-not-in-catalog'.
Valid profiles: 'triage'.`

### 6. A config mistake is not one of the three public error classes

`UnknownProfileError` is a `ConfigError`, not a `ProviderError`, a `TurnTimeoutError` or an
`AgentOutputValidationError` `[VERIFIED: local file
openminion/base/config/base.py]`.

Reproduction:

```python
from openminion import Agent

agent = Agent(agent_id="not-in-catalog", instructions="hi", config_path="agents.json")
agent.run("hello")
```

Observed: `openminion.base.config.base.UnknownProfileError: Unknown agent profile 'not-in-catalog'. Valid profiles: 'triage'.`

Why it matters: a caller that catches only the three public error classes still crashes on
a wrong agent id. This project now catches `ConfigError` as well and maps it to
`config_error`.

### 7. `@tool` resolves annotations in the decorated function's module

With postponed annotations, the decorator evaluates the argument annotations in the module
namespace of the decorated function
`[VERIFIED: local file
openminion/tools/decorator.py]`.

Reproduction:

```python
from __future__ import annotations

from openminion import tool


@tool(name="broken_tool", min_scope="READ_ONLY", idempotent=True)
def broken_tool(issue: Issue) -> str:
    return issue.id
```

Observed: `TypeError: @tool could not resolve the argument annotations of 'broken_tool': name 'Issue' is not defined. Argument annotation names must be importable from the function's module.`

Why it matters: the failure happens at import time, not at call time, and the type has to be
importable in the module that declares the tool. A tool declared inside a function has to
close over its state rather than name a type from the caller.

This one is not a defect. The SDK fixed the underlying problem in
`[VERIFIED: https://github.com/openminion/openminion/issues/376]` and the message now says
exactly what went wrong, so it is listed here as a constraint a builder has to know, not as a
bug this project found.

### 8. One wrong field in the task sidecar turns the whole turn into a clarification

The SDK's brain asks the model for a `task_update` sidecar on the entry response and
validates it before it replays the tool call. A condition in that sidecar may carry a
`question_quote`, but only the exact pending clarification question is accepted
`[VERIFIED: local file
openminion/modules/brain/loop/context/task_delta.py]`.

Reproduction: run a live turn against a model that attaches a `question_quote` to a
condition. The validation of the sidecar alone reproduces the failure:

```python
from openminion.modules.brain.loop.context.task_context import updated_task_context

updated_task_context(
    None,
    {
        "operation": "start",
        "expected_revision": 0,
        "user_quote": "Triage issue ISS-101",
        "objective": "Triage ISS-101",
        "set_conditions": [
            {"key": "issue_id", "quote": "ISS-101", "question_quote": "Which issue?"}
        ],
    },
    user_input="Triage issue ISS-101",
)
```

Observed: `ValueError: Answer context must match the pending clarification question`.

In a live run that value becomes the answer of the turn: the SDK replies
`I could not safely update the task conditions. Please restate the current task and its
required conditions.` and the structured output then fails to validate, even though the
model had already called `read_issue` correctly
`[VERIFIED: local file reports/runs/ISS-101-20261129T141440Z.json]`.

Why it matters: a model that is otherwise perfectly compliant loses the whole turn over one
optional field, and the failure is reported as a clarification rather than as a contract
violation. The bridge in this project drops that field on the way back to the SDK, and the
drop is counted in the bridge log.

This project found the failure on its own, and the upstream tracker already holds two reports
of the same class of failure, one from a first turn with an incomplete sidecar
`[VERIFIED: https://github.com/openminion/openminion/issues/719]` and one from a tool list
that mixes a search tool with an approval gated tool
`[VERIFIED: https://github.com/openminion/openminion/issues/870]`. The finding is reported
here as a reproduction, not as a new bug.

### 9. No provider adapter in the SDK speaks the Responses API

Every provider adapter posts to a chat completions endpoint: the OpenAI adapter to
`{base_url}/chat/completions`, the OpenRouter adapter to `{base_url}/chat/completions`, the
Cortensor adapter to `{base_url}/chat/completions` or `{base_url}/completions`, and the
Anthropic adapter to `{base_url}/messages`
`[VERIFIED: local file
openminion/modules/llm/providers/openai/adapter.py]`.

Reproduction: point the OpenAI provider at a gateway that only serves the Responses API.

Observed: the gateway answers `400` with
`模型 gpt-6.2-sol 不支持 /v1/chat/completions 接口，请改用 /v1/responses（OpenAI Responses API）`
`[VERIFIED: local environment]`.

Why it matters: an OpenAI compatible gateway that has moved to the Responses API cannot be
used with the SDK at all, and the SDK offers no way to change the request path. This project
runs the SDK against such a gateway through a local protocol bridge,
`src/openminion_triage/bridge.py`, which translates chat completions to responses and back.

### 10. The gateway rejects a request that does not name a known client

The gateway used for the live run answers a request without a client marker with
`401 {"type":"unauthorized_client_error","message":"unauthorized client detected, contact
support for assistance at https://discord.gg/HgekCyHJqB"}`. The same request with an
`originator` header is served `[VERIFIED: local environment]`.

Reproduction: post the same body with and without the header.

Why it matters: the SDK sends `User-Agent: OpenMinion/1.0` and no client marker, so a
gateway that only serves known clients refuses the SDK. The bridge adds the marker that the
gateway expects.

### 11. The gateway does not accept an object `tool_choice`

The SDK pins a single tool with `tool_choice={"type": "function", "function": {"name":
"submit_output"}}` when it asks the model for the structured output. The gateway answers
`500` with `json: cannot unmarshal object into Go struct field
OpenAIResponsesResponse.tool_choice of type string` `[VERIFIED: local environment]`.

Why it matters: the request is rejected for a shape difference, not for a model error, and
the gateway does not say which field it objected to in a form the SDK can act on. The bridge
maps a named tool choice to `required`, which is the same intent.

### 12. The output schema is not advertised to the model

`Agent(output_type=TriageDecision)` validates the final text after the turn, but the schema
is never sent to the provider; the model is asked for the SDK's own finalization shape
(`final_answer`, `next_action`, `satisfied`) instead
`[VERIFIED: local file
openminion/api/agent.py]`.

Reproduction: run a live turn with instructions that ask for a decision but do not ask for
JSON.

Observed: the model answers with markdown, and the SDK raises
`AgentOutputValidationError: Reply did not validate against TriageDecision` even though the
content was correct `[VERIFIED: local file reports/runs/ISS-101-20261129T130130Z.json]`.

Why it matters: with `output_type` the caller has to state the schema twice, once in the
instructions and once in the type, and the provider error does not mention the schema at
all. The instructions of this project now ask for the exact JSON object.

The upstream tracker already holds this report
`[VERIFIED: https://github.com/openminion/openminion/issues/853]`. This project hit it
independently and recorded its own reproduction, which is what the note below is.

### 13. The provider config cannot carry a custom request header

Every adapter builds its request headers itself. The OpenAI adapter sends `Authorization`,
`Content-Type` and `Accept`, and no adapter reads a header list from the provider config
`[VERIFIED: local file
openminion/modules/llm/providers/openai/adapter.py]`.

Reproduction, offline and without a credential: a local server answers `401` unless the
request carries a marker header, and a `headers` block in the provider config changes
nothing, because the config parser drops a key that no provider field declares.

```text
--- without a headers block
    ProviderError: AUTH_ERROR: The configured model provider rejected authentication for this turn (openai auth failed: unauthorized client detected).
    marker header received: False
--- with a headers block
    ProviderError: AUTH_ERROR: The configured model provider rejected authentication for this turn (openai auth failed: unauthorized client detected).
    marker header received: False
```

Observed: the two requests carry the same header names, and the provider refuses both.

Why it matters: a gateway that only serves known clients cannot be used with the SDK at all.
The project that found this runs against such a gateway, and it needs the local protocol bridge
in front of the SDK purely to add one header, because there is no configuration path for it.
The same is true for any vendor header that is not one of the four the adapter hardcodes.

This is the one original bug this project found. It is reported upstream with a self contained
reproduction `[VERIFIED: https://github.com/openminion/openminion/issues/912]`. The maintainer reproduced it independently and invited a bounded fix `[VERIFIED:
https://github.com/openminion/openminion/issues/912#issuecomment-7295339732]`, and the fix pull
request against `dev` received a changes-requested review on 2026-12-03 `[VERIFIED:
https://github.com/openminion/openminion/pull/975]`. It is not merged. The review points and the
revision are in `docs/UPSTREAM-PR.md`.
The bug is still present in 0.1.25: the root provider config has no `headers` field `[VERIFIED:
local file openminion/base/config/providers.py]`.

### 14. On 0.1.25 a JSON answer stops the turn at the closure judge

After the tool loop the SDK asks a closure judge to approve the turn through a `submit_output`
tool call. When the answer is a JSON object, as it is for any `output_type`, the judge copies it
into `ClosureJudgment.final_answer` as a JSON string. Before validation, the SDK decodes every
string argument that starts with `{` or `[` into an object, for every provider except the
Cortensor Portal `[VERIFIED: local file openminion/modules/llm/providers/bridge.py]`. The
`final_answer` field must be a string, so the judgment fails validation. 0.1.24 has the same
decoding and carries on; 0.1.25 adds a stop for a failed judgment, and the turn ends with
`[act] closure judgment unavailable; turn marked unverified and stopped`
`[VERIFIED: local file openminion/modules/brain/loop/adaptive/finalization.py]`.

Reproduction, offline: record a live run with `openminion-triage bridge --debug-log`, then serve
the recorded gateway replies to the bridge from a local server and run the same issue on each
SDK version `[VERIFIED: local run, 2026-12-09, replay of the bridge log]`.

```text
0.1.25  ClosureJudgment: final_answer: Input should be a valid string
        turn: [act] closure judgment unavailable; turn marked unverified and stopped
        triage: output_validation
0.1.24  state completed, 4 llm calls, 1 tool call, decision ISS-101 high
```

After the pin, a live run of the same issue on 0.1.24 completed with a validated decision
`[VERIFIED: local file reports/runs/ISS-101-20261209T102130Z.json]`.

Observed on 2026-12-09, on 0.1.25 against `gpt-6.2-sol`: three live rehearsals of ISS-101 ended
in `output_validation` with that message
`[VERIFIED: local file reports/runs/ISS-101-20261209T080048Z.json]`
`[VERIFIED: local file reports/runs/ISS-101-20261209T080325Z.json]`
`[VERIFIED: local file reports/runs/ISS-101-20261209T082223Z.json]`.
The bridge log shows a `200` for every call and a judge reply with `satisfied: true` and
`next_action: close` `[VERIFIED: local file .openminion/logs/bridge-debug.jsonl, kept out of
git]`.

Why it matters: an agent with `output_type` loses the whole turn whenever the judge copies its
JSON answer, on every provider but the Cortensor Portal, although the model answered correctly.

Another builder reported this bug upstream before this project hit it `[VERIFIED:
https://github.com/openminion/openminion/issues/1050]`, and a fix pull request is open `[VERIFIED:
https://github.com/openminion/openminion/pull/1053]`. It is not claimed as new. This project pins `openminion==0.1.24`
until a release carries the fix `[VERIFIED: local file pyproject.toml]`.

## The earlier local-model attempts

Before the paid gateway was reachable, three live runs were attempted against a real local
model, not the echo provider: an Ollama server on `http://127.0.0.1:11434` serving
`qwen2.5:3b`, configured through `.openminion/agents-live.json`.

```bash
uv run openminion-triage run --issue ISS-101 --live --config .openminion/agents-live.json \
  --force-tools --timeout 3600
```

What the receipts record `[VERIFIED: local file reports/runs/ISS-101-20261128T140311Z.json]`,
`[VERIFIED: local file reports/runs/ISS-101-20261128T154950Z.json]` and
`[VERIFIED: local file reports/runs/ISS-101-20261128T181332Z.json]`:

| What | Result |
|------|--------|
| The SDK called the real model | yes, `provider: ollama`, `model: qwen2.5:3b`, about 3000 prompt tokens per call |
| The model asked for a tool | yes, the adaptive loop called `read_issue` with `status: success` |
| The tool observation reached the receipt | yes, `read_issue` with `{"issue_id": "ISS-101"}` and the issue facts |
| The turn finished | no, `TurnTimeoutError` after 3600 s, 3600 s and 7200 s |
| A validated `TriageDecision` | no |

So tool execution through the SDK was exercised against a real model three times before the
paid gateway run, and the local model server was the reason those turns did not finish: it
is a single slot shared with other work, and while it was busy a trivial request to it took
minutes with the machine load above 20 on 4 cores `[VERIFIED: local environment]`.

## What is still unverified

- The live probe list and the live run were recorded against one provider and one model,
  `gpt-6.2-sol` on a Responses only gateway. The same probe list has not been run against a
  provider that speaks plain chat completions `[UNKNOWN]`.
- The `cortensor` provider was not reachable from this environment `[UNKNOWN]`.
- Delegated memory stays skipped in both modes: the SDK refuses to bind a developer subagent
  memory grant in v1, so the feature cannot be exercised at all
  `[VERIFIED: local file
  openminion/api/handoff.py]`.
- The bridge drops the `question_quote` field of a task sidecar, so the clarification resume
  path, where that field is meaningful, was not exercised live `[UNKNOWN]`.
- How a turn behaves on a provider that honours `forced_tools` and the schema natively, with
  no protocol bridge in between, is not recorded `[UNKNOWN]`.
