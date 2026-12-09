# What we learned

The submission checklist asks for a note with actionable product feedback
`[VERIFIED: https://docs.cortensor.network/community-and-ecosystem/hackathon/hackathon-5]`.
This is that note. Every finding below was observed by running the SDK, and every one has a
reproduction that another builder can run without our project.

The upstream issue tracker was checked before writing this note, and the check changed three of
the nine findings: finding 1 is already reported upstream
`[VERIFIED: https://github.com/openminion/openminion/issues/719]` and
`[VERIFIED: https://github.com/openminion/openminion/issues/870]`, and finding 2 is already
reported upstream `[VERIFIED: https://github.com/openminion/openminion/issues/853]`. They are
kept here with our own reproduction, and they are not claimed as new. Finding 9 was reported
upstream by another builder before this project hit it `[VERIFIED:
https://github.com/openminion/openminion/issues/1050]`, and it is not claimed as new
either. Finding 7 is the one original bug this project found, and it is reported upstream with a self contained
reproduction `[VERIFIED: https://github.com/openminion/openminion/issues/912]`.

Environment of findings 1 to 8: `openminion` 0.1.24 from PyPI, Python 3.12.3, Linux
`[VERIFIED: local environment]`. Finding 9 was observed on 0.1.25, and it is why the project is
pinned to 0.1.24 `[VERIFIED: local file pyproject.toml]`. The offline probe statuses are
identical on both versions `[VERIFIED: local file reports/diagnostics-echo.json]`.

The full evidence, with every status and every run, is in `docs/BUILDING-BLOCKS.md` and in
`reports/diagnostics-live.json`.

## 1. One wrong field in the task sidecar silently turns a good turn into a clarification

**Severity: high for model compatibility, medium for the builder.**

The brain asks the model for a `task_update` sidecar on the entry response and validates it
before the tool call is replayed. A condition in that sidecar may carry a `question_quote`,
and the SDK accepts it only when it is exactly the pending clarification question
`[VERIFIED: local file
openminion/modules/brain/loop/context/task_delta.py]`.

Two models that follow the contract well enough to call `read_issue` with the right
arguments still put a `question_quote` on a condition. The SDK then rejects the whole
sidecar, and the turn ends with the answer `I could not safely update the task conditions.
Please restate the current task and its required conditions.` The structured output then
fails to validate, even though the model had already done the work.

Steps to reproduce:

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

Expected: a condition without a pending clarification is accepted, or the mismatch is
reported as a contract violation.

Actual: `ValueError: Answer context must match the pending clarification question`
`[VERIFIED: local file
openminion/modules/brain/loop/context/task_delta.py]`.

**Product feedback.** Either drop a `question_quote` that is not the pending question instead
of rejecting the whole sidecar, or report the rejected sidecar as a model contract
violation with the offending field named. Today the same model error is reported to the user
as a request for clarification, which is the one answer that is guaranteed to be wrong: the
user did ask clearly, and the agent did read the issue.

This is not a new report. The upstream tracker holds two reports of the same failure, one
from a first turn with an incomplete sidecar
`[VERIFIED: https://github.com/openminion/openminion/issues/719]` and one from a tool list
that mixes a search tool with an approval gated tool
`[VERIFIED: https://github.com/openminion/openminion/issues/870]`. Our reproduction is a
third angle on the same class, and it is here because the reproduction is what another builder
can run.

## 2. `output_type` is validated after the turn and never shown to the model

**Severity: medium.**

`Agent(output_type=TriageDecision)` validates the final text after the turn. The schema is
not sent to the provider; the model is asked for the SDK's own finalization shape
(`final_answer`, `next_action`, `satisfied`) instead
`[VERIFIED: local file
openminion/api/agent.py]`.

A model that answers correctly in prose fails the turn:

```text
Reply did not validate against TriageDecision: 1 validation error for TriageDecision
Invalid JSON: expected ident at line 1 column 3 [type=json_invalid,
input_value='triage: I could not safe...ts required conditions.', input_type=str]
```

**Product feedback.** When `output_type` is a pydantic model, either pass its JSON schema to
the provider as a response format, or add it to the system prompt. The caller should not
have to restate the schema in the instructions and get a validation error that does not
mention the schema at all.

This is already reported upstream `[VERIFIED:
https://github.com/openminion/openminion/issues/853]`. Our note adds the reproduction that a
correct prose answer turns into `AgentOutputValidationError`, and the workaround this project
uses: the instructions ask for the exact JSON object.

## 3. No provider adapter can talk to a Responses API gateway

**Severity: medium.**

Every adapter posts to a chat completions endpoint: the OpenAI adapter to
`{base_url}/chat/completions`, the OpenRouter adapter to `{base_url}/chat/completions`, the
Cortensor adapter to `{base_url}/chat/completions` or `{base_url}/completions`, the Anthropic
adapter to `{base_url}/messages` `[VERIFIED: local file
openminion/modules/llm/providers/openai/adapter.py]`.

The gateway we tested serves the Responses API only and answers a chat completions request
with `400` and `模型 gpt-6.2-sol 不支持 /v1/chat/completions 接口，请改用 /v1/responses`,
request id `20261129202333609067603p2cgpuIKycSYK` `[VERIFIED: local environment]`.

**Product feedback.** A `responses` API mode on the OpenAI adapter, or a configurable
request path, would remove the need for the 250 line protocol bridge in this project. The
bridge itself is in `src/openminion_triage/bridge.py` and is a fair amount of code to
maintain for a feature every Responses API user needs.

## 4. The SDK sends no client marker, and one gateway refuses the request

**Severity: low, but it blocks a whole class of providers.**

The gateway answers a request without a client marker with
`401 {"type":"unauthorized_client_error","message":"unauthorized client detected, contact
support for assistance at https://discord.gg/HgekCyHJqB"}`. The same request with an
`originator` header is served `[VERIFIED: local environment]`. The SDK sends
`User-Agent: OpenMinion/1.0` and no other marker `[VERIFIED: local file
openminion/modules/llm/providers/transport/http.py]`.

**Product feedback.** Let the provider config carry extra headers, for example
`providers.openai.headers`, and send them with every request. The same request would then
work against gateways that identify their clients.

## 5. A named `tool_choice` is a shape that some gateways reject

**Severity: low.**

The SDK pins a single tool with `tool_choice={"type": "function", "function": {"name":
"submit_output"}}` when it asks the model for a structured output. The gateway answers `500`
with `json: cannot unmarshal object into Go struct field OpenAIResponsesResponse.tool_choice
of type string`, request id `20261129221412804548964hcz7gsBRFW0Be`
`[VERIFIED: local environment]`.

**Product feedback.** The error should name the field it objected to in a form the caller
can act on, and the SDK could accept `tool_choice` in the Responses shape as well, so the
same payload works on both wire formats.

## 6. A missing credential and a rejected request are the same exception

**Severity: low.**

A provider without a credential raises `ProviderError` while the runtime is being built,
before any request is sent: `OpenAI provider selected but API key is missing. Set
providers.openai.api_key or export OPENMINION_TRIAGE_ABSENT.`
`[VERIFIED: local file
openminion/modules/llm/providers/factory.py]`.

**Product feedback.** A configuration error and a provider error are different failures and
should not share an exception class, or the message should carry a machine readable reason.
This project maps them by reading the message, which is fragile.

## 7. The provider config cannot carry a custom request header

**Severity: medium. This is the original bug this project found.**

Every adapter builds its request headers itself. The OpenAI adapter sends `Authorization`,
`Content-Type` and `Accept`, and no adapter reads a header list from the provider config
`[VERIFIED: local file
openminion/modules/llm/providers/openai/adapter.py]`.

A provider that requires a header of its own therefore refuses every turn. The reproduction
needs no credential and no network: a local server answers `401` unless the request carries a
marker header.

```text
--- without a headers block
    ProviderError: AUTH_ERROR: The configured model provider rejected authentication for this turn (openai auth failed: unauthorized client detected).
    marker header received: False
--- with a headers block
    ProviderError: AUTH_ERROR: The configured model provider rejected authentication for this turn (openai auth failed: unauthorized client detected).
    marker header received: False
```

Observed: the two requests carry the same header names, and the provider refuses both.

**Product feedback.** Let the provider config carry a `headers` mapping and let the adapters
send it. The provider config is a typed dataclass per provider, so this is a config field per
provider plus one parser row, and the adapter merges the configured headers under its own.
The report is upstream `[VERIFIED:
https://github.com/openminion/openminion/issues/912]`. The maintainer reproduced the bug
independently and invited a bounded fix `[VERIFIED:
https://github.com/openminion/openminion/issues/912#issuecomment-7295339732]`, and the fix pull
request against `dev` received a changes-requested review on 2026-12-03 `[VERIFIED:
https://github.com/openminion/openminion/pull/975]`. It is not merged. The review points and the
revision are in `docs/UPSTREAM-PR.md`.

This project hit the same wall as finding 4 and 5, which are gateway behaviours rather than
SDK defects, but this one is inside the SDK: there is no configuration path for a header.

## 8. A one-tool read-only turn costs four to five model calls

**Severity: medium. Cost and latency, not correctness.**

Each live triage reads one issue of about 95 characters with one tool call. The live probe
runs recorded 4 to 5 LLM calls, 11,501 to 16,042 input tokens and 38.9 to 50.4 seconds per turn
`[VERIFIED: local file reports/diagnostics-live.json]`.

The bridge logged the 63 requests the SDK sent during the live work. Every turn mixed three
kinds of call, and the system text of each kind dwarfs the 889 characters of our own
instructions `[VERIFIED: local file .openminion/logs/bridge-debug.jsonl, kept out of git;
reproduce with openminion-triage bridge --debug-log]`:

| Call | Requests | System text per request |
|------|----------|-------------------------|
| tool loop, with the tool-calling contract | 33 | 8,979 to 17,963 characters |
| judge, with safety, identity, task header, judge context, policy and budget sections | 15 | 8,662 to 9,486 characters |
| freshness-routing classifier | 14 | 1,090 characters |

The classifier runs as a fallback when the entry response carries no typed freshness contract,
and it is skipped only for an empty request or an explicit `tool <name>` request `[VERIFIED:
local file openminion/modules/brain/loop/orchestration.py]` `[VERIFIED: local file
openminion/modules/brain/bootstrap/freshness_classify.py]`. We did not find a setting that
skips the classifier or the judge.

**Product feedback.** Report the calls of a turn by purpose in `stats`, so a builder sees where
the tokens go without a proxy, and offer a lean profile for deterministic read-only workflows:
no freshness classifier when the agent has no time-sensitive tool, and no judge call when
`output_type` already validates the answer.

## 9. On 0.1.25 a JSON answer stops the turn at the closure judge

**Severity: high for any agent with `output_type`. Already reported upstream.**

After the tool loop the SDK asks a closure judge to approve the turn through a `submit_output`
tool call. When the answer is a JSON object, as it is for any `output_type`, the judge copies it
into `ClosureJudgment.final_answer` as a JSON string. Before validation, the SDK decodes every
string argument that starts with `{` or `[` into an object, for every provider except the
Cortensor Portal `[VERIFIED: local file openminion/modules/llm/providers/bridge.py]`. The
`final_answer` field must be a string, so the judgment fails validation. 0.1.24 has the same
decoding and carries on; 0.1.25 adds a stop for a failed judgment, and the turn ends with
`[act] closure judgment unavailable; turn marked unverified and stopped`
`[VERIFIED: local file openminion/modules/brain/loop/adaptive/finalization.py]`.

Observed on 2026-12-09, on 0.1.25 against `gpt-6.2-sol`: three live rehearsals of ISS-101 ended
in `output_validation` with that message
`[VERIFIED: local file reports/runs/ISS-101-20261209T080048Z.json]`
`[VERIFIED: local file reports/runs/ISS-101-20261209T080325Z.json]`
`[VERIFIED: local file reports/runs/ISS-101-20261209T082223Z.json]`.
The bridge log shows a `200` for every call and a judge reply with `satisfied: true` and
`next_action: close` `[VERIFIED: local file .openminion/logs/bridge-debug.jsonl, kept out of
git]`. Replaying the recorded gateway replies through the bridge gives
`final_answer: Input should be a valid string` on 0.1.25 and a completed run with a validated
decision on 0.1.24 `[VERIFIED: local run, 2026-12-09, replay of the bridge log]`.
After the pin, a live run of the same issue on 0.1.24 completed with a validated decision
`[VERIFIED: local file reports/runs/ISS-101-20261209T102130Z.json]`.

Another builder reported this bug upstream before this project hit it `[VERIFIED:
https://github.com/openminion/openminion/issues/1050]`, and a fix pull request is open `[VERIFIED:
https://github.com/openminion/openminion/pull/1053]`. It is not claimed as new. This project pins `openminion==0.1.24`
until a release carries the fix `[VERIFIED: local file pyproject.toml]`.

**Product feedback.** Decode a string argument only where the schema expects an object. A
closure judge whose reply cannot be parsed should not stop a turn that already produced its
answer: retry the judge once, or hand the answer to `output_type` validation and mark the turn
as unjudged.

## What worked

Worth saying, because the point of a builder round is to find out what to keep.

- `Agent`, `instructions`, `tools`, `forced_tools`, `session_id`, `output_type`, `run_state`
  and `stats` behave exactly as documented. The live report records 16 of 18 probes
  exercised, 0 failed `[VERIFIED: local file reports/diagnostics-live.json]`.
- Custom read-only tools are classified correctly by the policy layer: risk class `read`, no
  side effects, no confirmation, and the tool call runs without an approval prompt
  `[VERIFIED: local file reports/diagnostics-live.json]`.
- `subagent(parent, ...)` gave the child its own session id and its own tool allowlist in one
  live run `[VERIFIED: local file reports/diagnostics-live.json]`.
- The session id is echoed back unchanged when it is pinned, and every run returns a run id,
  a run state and stats that add up.
- The error classes are usable: `ProviderError`, `TurnTimeoutError` and
  `AgentOutputValidationError` all arrive with enough detail to act on, and the one config
  error is a `ConfigError`, which the SDK exports publicly.
- `openminion doctor --check-turn` succeeds against a live provider: the smoke test finished
  in 17619 ms with request id `4134eff1d8e24a3f81b665d3a66c0483`, and the doctor summary is
  `ok: true` with 0 failures `[VERIFIED: local environment, output of
  openminion-triage doctor --config .openminion/agents-agentrouter.json --check-turn]`.
- The whole corpus ran live: five issues, five completed runs, five validated decisions, one
  command each `[VERIFIED: local file reports/runs/]`.

## What we would like to see next

- A Responses API mode on the OpenAI adapter, so the same agent can run against a gateway
  that has moved on.
- A structured output path that tells the provider about the schema, so `output_type` stops
  being a post-hoc text check.
- A closure judge that cannot stop a turn over its own parsing failure, so a release does not
  silently break every agent that returns JSON.
- A clearer error when a model violates the task sidecar contract, instead of a clarification
  request to a user who did nothing wrong.
