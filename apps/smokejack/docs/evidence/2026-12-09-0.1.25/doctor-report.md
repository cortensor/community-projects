# Smokejack report: OpenMinion

Generated 2026-12-09T04:37:57Z. Mode: no-model.

## Environment

- openminion: 0.1.25
- smokejack: 0.1.0
- python: 3.12.3
- os: Linux 6.8.0-151-generic (x86_64)
- interpreter: python
- target_commit: 19ec40c
- provider: openrouter / xiaomi/mimo-v2.6-flash

## Summary

6 passed, 3 failed, 0 could not run.

| Step | Status | Exit | Time | Triage | Failed assertions |
| --- | --- | --- | --- | --- | --- |
| `doctor_check_turn` | PASS | 0 | 14.4s | - | - |
| `quickstart` | PASS | 0 | 10.3s | fixed in 0.1.5: #248 | - |
| `tool_agent` | PASS | 0 | 14.2s | fixed in 0.1.5: #248 | - |
| `structured_output` | FAIL | 2 | 46.7s | policy confirmation: exec.run (Risk: destructive) | exit code == 0; stdout matches /"decision":\s*"/; stdout matches /"reason":\s*"/; output does not match /invalid model output/provider failed/ |
| `sessions` | PASS | 0 | 91.4s | - | - |
| `delegation_handoff` | FAIL | 0 | 19.0s | unexplained (fixed in 0.1.5: #257) | telemetry tool.execution.completed where tool_name == 'transfer_to_researcher', status == 'succeeded' present |
| `delegation_subagent` | PASS | 0 | 20.8s | - | - |
| `error_handling` | FAIL | 2 | 21.0s | model-dependent | exit code == 0; stdout matches /"answer":\s*"/; stdout matches /"confidence":\s*[0-9]/ |
| `error_handling_bad_key` | PASS | 1 | 6.1s | fixed in 0.1.5: #251 | - |

## doctor_check_turn: PASS

openminion doctor --check-turn runs one real turn

Command: `openminion doctor --check-turn --json`

| Assertion | Result | Observed |
| --- | --- | --- |
| exit code == 0 | ok | exit code 0 |
| telemetry llm.call.completed where purpose == 'entry' present | ok | 2 of 2 'llm.call.completed' events matched (purpose seen: ['entry']) |
| telemetry agent.turn.completed present | ok | 1 of 1 'agent.turn.completed' events matched |
| telemetry agent.turn.failed is absent | ok | 0 of 0 'agent.turn.failed' events matched |

## quickstart: PASS

Starter quickstart: one turn with a decorated tool

Command: `python examples/starter/quickstart.py`

| Assertion | Result | Observed |
| --- | --- | --- |
| exit code == 0 | ok | exit code 0 |
| stdout matches /quickstart turn/ | ok | pattern found |
| stdout matches /reply: \S/ | ok | pattern found |
| telemetry llm.call.completed where purpose == 'entry', tool_schema_count >= 1 present | ok | 1 of 3 'llm.call.completed' events matched (purpose seen: ['reflect', 'entry', 'freshness_classify']; tool_schema_count seen: [None, 1]) |
| telemetry agent.turn.failed is absent | ok | 0 of 0 'agent.turn.failed' events matched |

## tool_agent: PASS

SDK example: decorated tool with a forced first call

Command: `python examples/sdk/tool_agent.py`

| Assertion | Result | Observed |
| --- | --- | --- |
| exit code == 0 | ok | exit code 0 |
| stdout matches /session=sdk-tool-example/ | ok | pattern found |
| telemetry llm.call.completed where purpose == 'entry', tool_schema_count >= 1 present | ok | 1 of 5 'llm.call.completed' events matched (purpose seen: ['reflect', 'entry', 'freshness_classify', 'act', 'judge']; tool_schema_count seen: [None, 1]) |
| telemetry tool.execution.completed where tool_name == 'lookup_order', status == 'succeeded' present | ok | 1 of 1 'tool.execution.completed' events matched (tool_name seen: ['lookup_order']; status seen: ['succeeded']) |
| telemetry agent.turn.failed is absent | ok | 0 of 0 'agent.turn.failed' events matched |

## structured_output: FAIL

SDK example: Pydantic-validated output

Command: `python examples/sdk/structured_output.py`

| Assertion | Result | Observed |
| --- | --- | --- |
| output does not match /TurnTimeoutError/ | ok | forbidden pattern absent |
| exit code == 0 | FAILED | exit code 2 |
| stdout matches /"decision":\s*"/ | FAILED | pattern not found |
| stdout matches /"reason":\s*"/ | FAILED | pattern not found |
| output does not match /invalid model output/provider failed/ | FAILED | forbidden pattern found: 'invalid model output' |
| telemetry llm.call.completed where purpose == 'entry' present | ok | 2 of 13 'llm.call.completed' events matched (purpose seen: ['reflect', 'entry', 'plan', 'act']) |
| telemetry agent.turn.failed is absent | ok | 0 of 0 'agent.turn.failed' events matched |

Triage: **policy confirmation: exec.run (Risk: destructive)**. exec.run stopped at an action-policy confirmation (risk destructive, reason HIGH_RISK); the tool was exposed to the model (exposed_tool_count=8)

<details><summary>Evidence</summary>

stdout (tail):
```
invalid model output: openminion: Policy confirmation required.
exec.run (command=sqlite3 .openminion/task/task.db ".tables")
Risk: destructive
Side effects: local
Reversibility: irreversible
Reason: HIGH_RISK
Choices: allow_once, allow_session, deny
Reply exactly yes or allow_once to allow once, session or allow_session to allow this tool for the session, or no or deny to cancel.
```
Telemetry facts:
```
t=6.95 event=llm.call.completed purpose=reflect provider=openrouter model=xiaomi/mimo-v2.6-flash
t=15.15 event=llm.call.completed purpose=entry provider=openrouter model=xiaomi/mimo-v2.6-flash tool_schema_count=8 exposed_tool_count=8 entry_tool_spec_count=8 finish_reason=tool_calls
t=20.42 event=llm.call.completed purpose=entry provider=openrouter model=xiaomi/mimo-v2.6-flash tool_schema_count=8 exposed_tool_count=8 entry_tool_spec_count=8 finish_reason=tool_calls
t=29.25 event=llm.call.completed purpose=plan provider=openrouter model=xiaomi/mimo-v2.6-flash
t=30.73 event=llm.call.completed purpose=act provider=openrouter model=xiaomi/mimo-v2.6-flash
t=30.74 event=policy.applied outcome=ALLOW
t=30.77 event=tool.execution.completed tool_name=file.list_dir status=succeeded
t=30.78 event=tool.call.completed status=success
t=31.76 event=llm.call.completed purpose=act provider=openrouter model=xiaomi/mimo-v2.6-flash
t=31.79 event=policy.applied outcome=ALLOW
t=31.81 event=policy.applied outcome=ALLOW
t=31.85 event=tool.execution.completed tool_name=file.list_dir status=succeeded
t=31.9 event=tool.call.completed status=success
t=33.31 event=llm.call.completed purpose=act provider=openrouter model=xiaomi/mimo-v2.6-flash
t=33.35 event=policy.applied outcome=ALLOW
t=33.4 event=tool.execution.completed tool_name=file.list_dir status=succeeded
t=33.42 event=tool.call.completed status=success
t=34.47 event=llm.call.completed purpose=act provider=openrouter model=xiaomi/mimo-v2.6-flash
t=34.54 event=policy.applied outcome=ALLOW
t=34.57 event=policy.applied outcome=ALLOW
```

</details>

## sessions: PASS

SDK example: shared and isolated sessions

Command: `python examples/sdk/sessions.py`

| Assertion | Result | Observed |
| --- | --- | --- |
| output does not match /TurnTimeoutError/ | ok | forbidden pattern absent |
| exit code == 0 | ok | exit code 0 |
| stdout matches /shared first: sdk-shared-session/ | ok | pattern found |
| stdout matches /shared second: sdk-shared-session/ | ok | pattern found |
| stdout matches /isolated: sdk-isolated-session/ | ok | pattern found |
| telemetry agent.turn.completed present (>= 2) | ok | 2 of 2 'agent.turn.completed' events matched |
| telemetry agent.turn.completed present | ok | 1 of 1 'agent.turn.completed' events matched |
| telemetry agent.turn.failed is absent | ok | 0 of 0 'agent.turn.failed' events matched |

## delegation_handoff: FAIL

SDK example: peer handoff through transfer_to_researcher

Command: `python examples/sdk/delegation.py --mode handoff`

| Assertion | Result | Observed |
| --- | --- | --- |
| exit code == 0 | ok | exit code 0 |
| telemetry llm.call.completed where purpose == 'entry', tool_schema_count >= 1 present | ok | 1 of 3 'llm.call.completed' events matched (purpose seen: ['reflect', 'entry', 'freshness_classify']; tool_schema_count seen: [None, 1]) |
| telemetry tool.execution.completed where tool_name == 'transfer_to_researcher', status == 'succeeded' present | FAILED | 0 of 0 'tool.execution.completed' events matched (tool_name seen: []; status seen: []) |
| telemetry agent.turn.failed is absent | ok | 0 of 0 'agent.turn.failed' events matched |

Triage: **unexplained (fixed in 0.1.5: #257)**. the old problem is fixed here, the failing assertion is a different one

<details><summary>Evidence</summary>

stdout (tail):
```
openminion: I don't see the launch plan itself — your message came through without any attached content, and I don't have a document to open on my side.

Paste the plan (or point me to the file/path) and I'll review it. If it's helpful, I'll assess it along these lines:

- **Goals & success metrics** — is the launch objective concrete and measurable?
- **Timeline & milestones** — dependencies, critical path, and realistic dates
- **Ownership** — clear owners for each workstream
- **Risks & contingencies** — what's missing a backup plan
- **Go-to-market alignment** — messaging, channels, and readiness

Share the text and I'll get started.
```
Telemetry facts:
```
t=10.08 event=llm.call.completed purpose=reflect provider=openrouter model=xiaomi/mimo-v2.6-flash
t=15.87 event=llm.call.completed purpose=entry provider=openrouter model=xiaomi/mimo-v2.6-flash tool_schema_count=1 exposed_tool_count=1 entry_tool_spec_count=1 finish_reason=stop
t=17.64 event=llm.call.completed purpose=freshness_classify provider=openrouter model=xiaomi/mimo-v2.6-flash
t=17.75 event=agent.turn.completed status=completed duration_ms=13223.68534305133
```

</details>

## delegation_subagent: PASS

SDK example: bounded subagent

Command: `python examples/sdk/delegation.py --mode subagent`

| Assertion | Result | Observed |
| --- | --- | --- |
| exit code == 0 | ok | exit code 0 |
| stdout matches /\S/ | ok | pattern found |
| telemetry agent.turn.completed present | ok | 1 of 1 'agent.turn.completed' events matched |
| telemetry agent.turn.failed is absent | ok | 0 of 0 'agent.turn.failed' events matched |

## error_handling: FAIL

SDK example: structured answer with error handling

Command: `python examples/sdk/error_handling.py`

| Assertion | Result | Observed |
| --- | --- | --- |
| output does not match /TurnTimeoutError/ | ok | forbidden pattern absent |
| exit code == 0 | FAILED | exit code 2 |
| stdout matches /"answer":\s*"/ | FAILED | pattern not found |
| stdout matches /"confidence":\s*[0-9]/ | FAILED | pattern not found |
| telemetry agent.turn.failed is absent | ok | 0 of 0 'agent.turn.failed' events matched |

Triage: **model-dependent**. the question invites a web search and the schema is not sent to the model, so the reply may be prose instead of JSON; on 0.1.7 the run ended with "internal decision error"

<details><summary>Evidence</summary>

stdout (tail):
```
invalid output: openminion: **OpenMinion** is a local-first, Python-first runtime for building and running tool-using AI agents. Here's what that means in practice:

- **Agent runtime:** It provides a shared runtime that spans a CLI, Python API, HTTP API, and daemon-backed workflows — so the same agent can be driven in multiple ways.
- **Local-first & inspectable:** Agents run on your own machine, with durable sessions, structured tools, and inspectable run state built in — giving the operator visibility into what the agent is doing.
- **Provider flexibility:** It supports live provider switching (you're not locked into a single LLM vendor), and it's designed for long-running, autonomous tasks.
- **Maturity:** It's in public preview (version 0.1.x), distributed via PyPI (`openminion`), and hosted on GitHub under the OpenMinion org, along with a standalone evaluation toolkit (`openminion-eval`). The project notes it's usable for focused local work today but still under active development — complex end-to-end prompts and long unsupervised tasks are described as still improving.

In short: OpenMinion is an open-source framework for running AI agents locally with durable state, structured tool use, and operator oversight.

Sources: [OpenMinion website](https://www.openminion.com/), [GitHub repository](https://github.com/OpenMinion/openminion), [PyPI package](https://pypi.org/project/openminion/)
```
Telemetry facts:
```
t=7.16 event=llm.call.completed purpose=reflect provider=openrouter model=xiaomi/mimo-v2.6-flash
t=10.33 event=llm.call.completed purpose=entry provider=openrouter model=xiaomi/mimo-v2.6-flash tool_schema_count=8 exposed_tool_count=8 entry_tool_spec_count=8 finish_reason=tool_calls
t=10.45 event=tool.call.completed status=success
t=12.04 event=llm.call.completed purpose=act provider=openrouter model=xiaomi/mimo-v2.6-flash
t=12.06 event=policy.applied outcome=ALLOW
t=13.04 event=tool.execution.completed tool_name=search.dispatch status=succeeded
t=13.05 event=tool.call.completed status=success
t=16.16 event=llm.call.completed purpose=act provider=openrouter model=xiaomi/mimo-v2.6-flash
t=19.72 event=llm.call.completed purpose=judge provider=openrouter model=xiaomi/mimo-v2.6-flash
t=19.79 event=agent.turn.completed status=completed duration_ms=15292.384983971715
```

</details>

## error_handling_bad_key: PASS

SDK example with an invalid provider key must report a provider failure

Command: `python examples/sdk/error_handling.py`

| Assertion | Result | Observed |
| --- | --- | --- |
| exit code == 1 | ok | exit code 1 |
| stdout matches /provider failed/ | ok | pattern found |
