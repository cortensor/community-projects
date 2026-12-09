# Submission package

Everything the event asks for, in the order the checklist asks for it, ready to paste into the
Hackathon #5 pull request and into the DoraHacks build submission
`[VERIFIED: https://docs.cortensor.network/community-and-ecosystem/hackathon/hackathon-5]`.

The Hackathon #5 pull requests go to `cortensor/community-projects`, one `apps/<name>/` folder per
entry, titled `[Hackathon #5] feat(apps): add <name> (<version>, MIT, openminion==<version>)`
`[VERIFIED: https://github.com/cortensor/community-projects/pulls]`.

The demo video is recorded and public to anyone with the link `[VERIFIED: https://youtu.be/MsJ6ud71jJY]`.

## Public project

- Repository: https://github.com/vincentofweb3/openminion-triage-lab
- License: MIT
- Setup and run: `README.md`
- Demo video: https://youtu.be/MsJ6ud71jJY

## Short explanation of the OpenMinion SDK workflow

The lab is one workflow: triage one issue from a tracker. The SDK does the work, the project
adds the receipt.

The SDK is `openminion` 0.1.24, pinned `[VERIFIED: local file pyproject.toml]`, and the live
evidence below was recorded on it. The offline probe statuses are identical on 0.1.24 and
0.1.25 `[VERIFIED: local file reports/diagnostics-echo.json]`. The project does not run on
0.1.25 because that release stops every live structured-output turn at the closure judge,
rough edge 14 `[VERIFIED: https://github.com/openminion/openminion/issues/1050]`.

1. `Agent(instructions=..., tools=[...], output_type=TriageDecision, session_id=...)` is built
   from an OpenMinion config file, so the SDK owns the provider, the runtime and the policy
   layer `[VERIFIED: local file src/openminion_triage/agent.py]`.
2. The three tools are registered with the SDK decorator and declared `READ_ONLY` and
   `idempotent`, so the SDK policy layer classifies them as read only and runs them without an
   approval prompt `[VERIFIED: local file src/openminion_triage/tools.py]`.
3. One `agent.run(prompt)` call drives the turn. The SDK dispatches the tool calls, the model
   answers, and the reply is validated against `TriageDecision` after the turn
   `[VERIFIED: local file src/openminion_triage/agent.py]`.
4. The project records the result: the run state, the stats, the tool observations and the SDK
   facts, and links every claim of the decision back to the tool call that produced the fact
   `[VERIFIED: local file src/openminion_triage/receipt.py]`.
5. The same probe list runs the same agent against the SDK building blocks one by one and writes
   a diagnostics report with a status for each `[VERIFIED: local file src/openminion_triage/probes.py]`.

One command:

```bash
uv run openminion-triage run --issue ISS-101
```

## Building blocks tested

Full table with an offline status and a live status per block, and a reproduction per rough
edge: `docs/BUILDING-BLOCKS.md`.

| Building block | Probe | Offline | Live |
|----------------|-------|---------|------|
| `Agent(instructions=...)` | `agent_creation_instructions` | exercised | exercised |
| `Agent(tools=[...])` | `agent_creation_tools` | exercised | exercised |
| `Agent(forced_tools=[...])` | `agent_creation_forced_tools` | exercised | exercised |
| `@tool(min_scope="READ_ONLY")` | `custom_read_only_tool_scope` | exercised | exercised |
| `@tool(idempotent=True)` | `tool_idempotency` | exercised | exercised |
| one plain turn | `plain_turn` | exercised | exercised |
| `session_id` pinning | `session_id_pinning` | exercised | exercised |
| `run_state` and `stats` | `run_state_and_stats` | exercised | exercised |
| `output_type` validation | `output_type_validation` | **failed** | exercised |
| `AgentOutputValidationError` | `agent_output_validation_error` | exercised | skipped |
| `forced_tools` on a real turn | `forced_tools` | exercised | exercised |
| `subagent(parent, ...)` | `subagent_delegation` | exercised | exercised |
| `ProviderError` | `provider_error_path` | exercised | exercised |
| `TurnTimeoutError` | `turn_timeout_path` | exercised | exercised |
| tool execution | `tool_execution` | **skipped** | exercised |
| delegated memory | `delegated_memory` | **skipped** | skipped |
| unknown agent profile | `unknown_agent_profile` | exercised | exercised |
| error classification | `error_classification` | exercised | exercised |

The offline report records 18 probes, 15 exercised, 1 failed, 2 skipped, over 6 agent runs
`[VERIFIED: local file reports/diagnostics-echo.json]`. The live report records 18 probes, 16
exercised, 0 failed, 2 skipped, over 6 agent runs against `gpt-6.2-sol`
`[VERIFIED: local file reports/diagnostics-live.json]`.

Two probes are not passes and are not dressed up as passes. `output_type_validation` fails
offline because the SDK echo provider answers with plain text that cannot satisfy the schema,
and it is exercised live where the model returned a decision that validated. `delegated_memory`
is skipped in both modes because SDK v1 refuses to bind a developer subagent memory grant.

## What we learned

Full note with the action for each finding: `docs/WHAT-WE-LEARNED.md`.

1. One wrong field in the task sidecar silently turns a good turn into a clarification. A
   `question_quote` that is not the pending clarification question makes the SDK raise
   `ValueError: Answer context must match the pending clarification question`, and the turn
   degrades into "I could not safely update the task conditions". The SDK should report the
   contract violation instead of silently degrading `[VERIFIED: local file
   openminion/modules/brain/loop/context/task_delta.py]`.
2. `output_type` is validated after the turn and never shown to the model, so the caller has to
   restate the schema in the instructions `[VERIFIED: local file openminion/api/agent.py]`.
3. No provider adapter in the SDK speaks the Responses API, so a gateway that serves only
   `/v1/responses` cannot be used without a transport in front of it
   `[VERIFIED: local file openminion/modules/llm/providers/openai/adapter.py]`.
4. The SDK sends no client marker, and one gateway refuses the request with
   `401 unauthorized_client_error`. The provider config could not carry a custom request header
   either, which is the upstream bug in issue 912.
5. A named `tool_choice` is an object, and one gateway rejects that shape with
   `500 ... tool_choice of type string`, which is the shape the SDK uses to pin a single tool.
6. A missing credential and a rejected request arrive as the same exception class, so the
   exception alone does not tell a caller whether the provider refused the request or was never
   configured `[VERIFIED: local file openminion/modules/llm/providers/factory.py]`.
7. One read-only triage with one tool call costs 4 to 5 model calls and 11,501 to 16,042 input
   tokens for an issue body of about 95 characters `[VERIFIED: local file
   reports/diagnostics-live.json]`. In the 63 requests the bridge logged, every turn mixed
   tool-loop calls (8,979 to 17,963 characters of system text each), a freshness-routing
   classifier call (1,090) and a judge call (8,662 to 9,486), against 889 characters of our own
   instructions `[VERIFIED: local file .openminion/logs/bridge-debug.jsonl, kept out of git;
   reproduce with openminion-triage bridge --debug-log]`. We did not find a setting that skips
   the classifier or the judge for a deterministic read-only workflow.

What worked: `Agent`, `instructions`, `tools`, `forced_tools`, `session_id`, `output_type`,
`run_state` and `stats` behave as documented, custom read-only tools are classified correctly
by the policy layer, `subagent(parent, ...)` gave the child its own session id and its own tool
allowlist, the error classes are usable, and `openminion doctor --check-turn` succeeds against a
live provider.

## The live run

One live turn, real model, real SDK `[VERIFIED: local file
reports/runs/ISS-101-20261129T163407Z.json]`:

| What | Result |
|------|--------|
| Provider | `openai` adapter pointed at `gpt-6.2-sol` behind a local protocol bridge |
| Run state | `completed` |
| Stats | 4 llm calls, 1 tool call, 0 tool errors, 13113 input tokens, 3967 output tokens, 50544 ms |
| Tool executed through the SDK registry | yes, `read_issue` with `{"issue_id": "ISS-101"}` |
| Validated `TriageDecision` | yes, severity `high`, confidence `0.98`, three evidence claims |
| Evidence links | two claims linked to the `read_issue` call as `partial`, two printed as `unlinked` |

The whole corpus ran live, one command per issue: five issues, five completed runs, five
validated decisions, one `read_issue` call per run `[VERIFIED: local file reports/runs/]`.

## Reproduce it

```bash
uv sync --all-groups
uv run pytest -q
uv run ruff check .
uv run mypy src

# offline, no key, no network
uv run openminion-triage run --issue ISS-101
uv run openminion-triage probe --out reports/diagnostics-echo.json

# live, needs a provider key in the environment
export OPENAI_API_KEY=...
uv run openminion-triage bridge --port 8765 --upstream https://agentrouter.org/v1
cp examples/agents-agentrouter.example.json .openminion/agents-agentrouter.json
uv run openminion-triage run --issue ISS-101 --live \
  --config .openminion/agents-agentrouter.json --model gpt-6.2-sol --timeout 1800
```

The repository never stores a key. The config names the key environment variable and the SDK
reads the value itself.

## Optional bonus

The original bug this project found is reported upstream: the provider config cannot carry a
custom request header, so a provider that needs one refuses every turn
`[VERIFIED: https://github.com/openminion/openminion/issues/912]`.

1. Report: issue 912, with an offline reproduction that needs no credential.
2. Acknowledgement: the maintainer reproduced the bug independently at `a54d854c`, corrected
   the report, and invited a bounded fix proposal
   `[VERIFIED: https://github.com/openminion/openminion/issues/912#issuecomment-7295339732]`.
   Our scope proposal answered each requirement
   `[VERIFIED: https://github.com/openminion/openminion/issues/912#issuecomment-7371247602]`,
   and the maintainer moved the issue to `status:contributor-in-progress`.
3. Fix attempt: pull request 975 against `dev`
   `[VERIFIED: https://github.com/openminion/openminion/pull/975]`. It received a
   changes-requested review on 2026-12-03 and a follow-up review on 2026-12-04. It is not
   merged. The review points and the revision are in `docs/UPSTREAM-PR.md`.

The fix pull request lives in the OpenMinion repository, which is where the event asks for it;
the Hackathon #5 pull request links the report and the fix pull request.

## Portal and Gemma4

Portal and Gemma4 were not available to this project, so no finding is claimed about them
`[VERIFIED: local environment]`. The provider that was used is reported instead: model
behaviour, the tool call, the latency and the failure modes are all in
`reports/diagnostics-live.json` and in `docs/BUILDING-BLOCKS.md`.
