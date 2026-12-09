# Audit — OpenMinion triage lab

## What was built

A triage workflow on the OpenMinion 0.1 Python SDK, plus a diagnostics harness that exercises
eighteen SDK building blocks and records the outcome of each one, plus a run receipt that ties
every claim in a decision back to the tool call that produced the fact, plus a small protocol
bridge so the SDK can talk to a gateway that only serves the OpenAI Responses API.

## Validation observed in this environment

| Command | Result |
|---------|--------|
| `uv sync --all-groups` | installed openminion 0.1.24, pinned, and the dev group; the live evidence below was recorded on 0.1.24 |
| `uv run pytest -q` | 78 tests passed |
| `uv run ruff check .` | all checks passed |
| `uv run mypy src` | success, no issues in 12 source files |
| `uv run openminion-triage probe --out reports/diagnostics-echo.json` | 18 probes: 15 exercised, 1 failed, 2 skipped; 6 agent runs |
| `uv run openminion-triage probe --live --config .openminion/agents-agentrouter.json --out reports/diagnostics-live.json` | 18 probes: 16 exercised, 0 failed, 2 skipped; 6 agent runs |

Python 3.12.3, uv 0.13.7 `[VERIFIED: local environment]`.

The offline probe run used the SDK's own `echo` provider through a generated `agents.json`. No
network call and no API key were involved. The turns returned a session id, a run id, a
`completed` run state and populated stats, which confirms the SDK path really ran.

## Building blocks exercised offline

| Building block | Probe | Status | Note |
|----------------|-------|--------|------|
| `Agent(instructions=...)` | `agent_creation_instructions` | exercised | |
| `Agent(tools=[...])` | `agent_creation_tools` | exercised | three tools registered |
| `Agent(forced_tools=[...])` | `agent_creation_forced_tools` | exercised | `forced_tools=["read_issue"]` |
| `@tool(min_scope="READ_ONLY")` | `custom_read_only_tool_scope` | exercised | all three tools are `READ_ONLY` |
| `@tool(idempotent=True)` | `tool_idempotency` | exercised | the SDK policy classifies all three as risk `read`, no confirmation |
| plain turn | `plain_turn` | exercised | session id, run id, stats returned |
| session pinning | `session_id_pinning` | exercised | a supplied session id is echoed back |
| run state and stats | `run_state_and_stats` | exercised | `run_state` `completed`, stats populated |
| `output_type` validation | `output_type_validation` | **failed** | the echo provider cannot emit the decision schema |
| `AgentOutputValidationError` | `agent_output_validation_error` | exercised | the SDK raised it and `classify_error` mapped it |
| `forced_tools` on a turn | `forced_tools` | exercised | a turn with `forced_tools=["read_issue"]` completed |
| `subagent(parent, ...)` | `subagent_delegation` | exercised | a child agent returned its own session and tool allowlist |
| `ProviderError` | `provider_error_path` | exercised | a provider without a credential raises it |
| `TurnTimeoutError` | `turn_timeout_path` | exercised | a 1 millisecond budget raises it |
| delegated memory | `delegated_memory` | **skipped** | grants are not bindable in SDK v1 |
| tool execution | `tool_execution` | **skipped** | the echo provider never requests a tool |
| unknown agent profile | `unknown_agent_profile` | exercised | `UnknownProfileError` outside the config catalog |
| error classification | `error_classification` | exercised | four error classes map to four stable kinds |

The probe list is the claim list: `tests/test_probes.py` pins the status of every probe, so a
building block cannot be claimed without a recorded status and a test.

## The live path

The whole corpus ran live, one command per issue:

| Issue | Severity | Confidence | llm calls | tool calls | Duration | Receipt |
|-------|----------|------------|-----------|------------|----------|--------|
| ISS-101 | high | 0.98 | 4 | 1 | 50544 ms | `reports/runs/ISS-101-20261129T163407Z.json` |
| ISS-102 | medium | 0.94 | 5 | 1 | 59104 ms | `reports/runs/ISS-102-20261129T214540Z.json` |
| ISS-103 | low | 0.98 | 5 | 1 | 58019 ms | `reports/runs/ISS-103-20261129T214722Z.json` |
| ISS-104 | medium | 0.96 | 4 | 1 | 59526 ms | `reports/runs/ISS-104-20261129T214937Z.json` |
| ISS-105 | low | 0.97 | 4 | 1 | 58559 ms | `reports/runs/ISS-105-20261129T215217Z.json` |

Every run state is `completed`, every run called `read_issue` once through the SDK
registry and every decision validated against `TriageDecision`
`[VERIFIED: local file reports/runs/]`.

`openminion doctor --check-turn` also succeeds against the live provider: the smoke test
finished in 17619 ms with request id `4134eff1d8e24a3f81b665d3a66c0483`, and the doctor
summary is `ok: true` with 0 failures `[VERIFIED: local environment]`.

A live turn completed against a real model, not the echo provider
`[VERIFIED: local file reports/runs/ISS-101-20261129T163407Z.json]`:

| What | Result |
|------|--------|
| Provider | `openai` adapter, model `gpt-6.2-sol`, reached through the local protocol bridge |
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

The live probe list is recorded too: 18 probes, 16 exercised, 0 failed, 2 skipped, 6 agent runs
against the same model `[VERIFIED: local file reports/diagnostics-live.json]`. The two skipped
probes are `agent_output_validation_error`, because the live reply validated, and
`delegated_memory`, which SDK v1 refuses to bind.

`tests/test_live_report.py` pins those live statuses, so the live claim cannot drift away from
the recorded report.

Earlier, three live runs were attempted against a real local model, not the echo provider: an
Ollama server on `http://127.0.0.1:11434` serving `qwen2.5:3b`, configured through
`.openminion/agents-live.json`.

| Attempt | Command | Result |
|---------|---------|--------|
| 1 | `openminion-triage run --issue ISS-101 --live --config .openminion/agents-live.json --force-tools --timeout 3600` | `TurnTimeoutError` after 3600 s, but the model called `read_issue` through the SDK and the receipt records the tool observation `[VERIFIED: local file reports/runs/ISS-101-20261128T140311Z.json]` |
| 2 | the same command | `TurnTimeoutError` after 3600 s, again with a recorded `read_issue` observation `[VERIFIED: local file reports/runs/ISS-101-20261128T154950Z.json]` |
| 3 | the same command with `--timeout 7200` | `TurnTimeoutError` after 7200 s, again with a recorded `read_issue` observation `[VERIFIED: local file reports/runs/ISS-101-20261128T181332Z.json]` |

Those turns did not finish because the model server on this machine is a single slot shared
with other work, and a trivial request to it took minutes while the machine load was above 20
on 4 cores `[VERIFIED: local environment]`.

## The protocol bridge

The gateway used for the live run serves the OpenAI Responses API only, and every provider
adapter in the SDK posts to a chat completions endpoint
`[VERIFIED: local file
openminion/modules/llm/providers/openai/adapter.py]`.
`src/openminion_triage/bridge.py` translates the two wire formats and adds the client marker
the gateway requires.

- It forwards the `Authorization` header it receives and never reads, stores or logs a key.
- It writes no key into any file: the config holds only the name of the environment variable.
- It is a transport, not an agent: the agent, the tool loop, the policy layer and the session
  handling all stay in the SDK.
- It has its own unit tests in `tests/test_bridge.py`, and it is not part of the probe list,
  because it is not an SDK building block.

## Rough edges found

Fourteen, each with a reproduction in `docs/BUILDING-BLOCKS.md`. Four of them were checked
against the upstream issue tracker, and that check changed what this project claims:

| # | Rough edge | Status upstream |
|---|------------|-----------------|
| 1 | `output_type` validation cannot be satisfied by the echo provider, so the structured path is only testable with a provider that honours the schema | not reported, an echo provider limit |
| 2 | A `ProviderError` for a missing credential is raised while the runtime is being built, before the turn is dispatched, so the exception type alone does not tell a caller whether the provider rejected the request or was never configured | not reported |
| 3 | The turn timeout message formats the budget with two decimals, so a sub-second budget is reported as `timed out after 0.00 seconds` | not reported |
| 4 | Tool calls cannot be exercised with the echo provider because it never emits tool calls | not reported, an echo provider limit |
| 5 | Configuration comes from a file, not from constructor arguments, and the agent id must be in the file's agent catalog or the run fails with `UnknownProfileError` | design, not a defect |
| 6 | A config mistake raises `UnknownProfileError`, a `ConfigError`, which is not one of the three public error classes, so a caller that catches only those three still crashes | design, the SDK exports `ConfigError` |
| 7 | The `tool` decorator resolves argument annotations in the decorated function's module namespace and raises a clear `TypeError` when a name is not importable there | intended behaviour, fixed in the issue the SDK already closed `[VERIFIED: https://github.com/openminion/openminion/issues/376]` |
| 8 | One wrong field in the task sidecar turns the whole turn into a clarification, because the SDK accepts a `question_quote` only when it is the exact pending clarification question | already reported upstream, twice: `[VERIFIED: https://github.com/openminion/openminion/issues/719]` and `[VERIFIED: https://github.com/openminion/openminion/issues/870]` |
| 9 | No provider adapter in the SDK speaks the Responses API, so a Responses only gateway cannot be used directly and the request path cannot be configured | a feature gap, no upstream issue found |
| 10 | The gateway used for the live run refuses a request that does not name a known client with `401 unauthorized_client_error`, and the SDK sends no such marker | the SDK has no way to send a custom request header, reported by this project as `[VERIFIED: https://github.com/openminion/openminion/issues/912]` |
| 11 | The same gateway rejects an object `tool_choice` with `500 ... tool_choice of type string`, which is the shape the SDK uses to pin a single tool | a gateway shape difference, not an SDK defect |
| 12 | The `output_type` schema is never advertised to the provider, so the caller has to state the schema in the instructions as well, and the validation error does not mention the schema | already reported upstream `[VERIFIED: https://github.com/openminion/openminion/issues/853]` |
| 13 | The provider config cannot carry a custom request header, so a provider that needs one refuses every turn | found by this project and reported upstream `[VERIFIED: https://github.com/openminion/openminion/issues/912]`; the maintainer reproduced it and invited a bounded fix `[VERIFIED: https://github.com/openminion/openminion/issues/912#issuecomment-7295339732]`; the fix pull request has a changes-requested review and is not merged `[VERIFIED: https://github.com/openminion/openminion/pull/975]` |
| 14 | On 0.1.25 the SDK decodes the closure judge's JSON string `final_answer` into an object, the judgment fails validation and the turn stops, so every live structured-output turn of this project failed | already reported upstream by another builder `[VERIFIED: https://github.com/openminion/openminion/issues/1050]`, fix pull request open `[VERIFIED: https://github.com/openminion/openminion/pull/1053]`; this project pins 0.1.24 |

Number 13 is the one original bug this project found. The reproduction is offline and needs no
credential: a local server answers `401` unless the request carries a marker header, and the
provider config has no key that can add it.

## What is NOT verified

- The live probe list and the live run were recorded against one provider and one model. The
  same probe list has not been run against a provider that speaks plain chat completions
  `[UNKNOWN]`.
- The clarification resume path, where a `question_quote` is meaningful, was not exercised
  live, because the bridge drops that field `[UNKNOWN]`.
- Delegated memory stays skipped: SDK v1 refuses to bind a developer subagent memory grant.
- The Cortensor provider was not reachable from this environment `[UNKNOWN]`.

## Next steps for a human

1. The demo is recorded with the script in `docs/DEMO.md` `[VERIFIED: https://youtu.be/MsJ6ud71jJY]`; the event
   asks for a 1 to 5 minute video `[VERIFIED:
   https://docs.cortensor.network/community-and-ecosystem/hackathon/hackathon-5]`.
2. Submit the build. The paste ready text is in `docs/SUBMISSION.md`. The public repository is
   https://github.com/vincentofweb3/openminion-triage-lab and the event asks for a public
   source repository, a README, one working example, the building blocks note and the
   what we learned note `[VERIFIED:
   https://docs.cortensor.network/community-and-ecosystem/hackathon/hackathon-5]`.
3. Open the submission pull request against `cortensor/community-projects`, the Hackathon #5
   repository, as an `apps/<name>/` folder; 61 entries were open there on 2026-12-09
   `[VERIFIED: https://github.com/cortensor/community-projects/pulls]`.
4. Optionally file the findings of `docs/WHAT-WE-LEARNED.md` as upstream OpenMinion issues, then
   wait for the team to acknowledge the report before opening the fix pull request, which is the
   order the event asks for `[VERIFIED:
   https://docs.cortensor.network/community-and-ecosystem/hackathon/hackathon-5]`.
5. Run the same probe list against a provider that speaks chat completions natively, without
   the bridge, and compare the live statuses.
