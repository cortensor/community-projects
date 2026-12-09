# OpenMinion triage lab

A reproducible lab built on the OpenMinion 0.1 Python SDK. One workflow — triage an issue in a
tracker — exercised end to end, with a diagnostics report that names every SDK building block
that was exercised and every rough edge that was found.

The point of the lab is not the triage. It is the evidence: which SDK features work, how they
behave, and where they surprise you.

Demo video: https://youtu.be/MsJ6ud71jJY

The live path of this project completed the whole corpus against `gpt-6.2-sol`: five issues,
five completed runs, five validated decisions. The SDK called `read_issue` through its own
tool registry every time, and the run receipt ties every claim of a decision back to that
tool call `[VERIFIED: local file reports/runs/]`.

## Results at a glance

| | |
|---|---|
| Live runs | 5 of 5 issues completed, 5 validated decisions, `gpt-6.2-sol` |
| Live probe list | 18 probes, 16 exercised, 0 failed, 2 skipped, 6 agent runs |
| Offline probe list | 18 probes, 15 exercised, 1 failed, 2 skipped, 6 agent runs |
| Rough edges found | 14, each with a reproduction, cross-checked against the upstream tracker |
| Tests | 78, all offline, ruff and mypy strict clean |
| SDK | `openminion` 0.1.24, pinned: 0.1.25 stops every live structured-output turn at the closure judge, rough edge 14 |
| Cost to reproduce the offline path | no key, no network |

The two skipped live probes are skipped for a recorded reason, not for convenience:
`agent_output_validation_error` was skipped because the live reply validated, and
`delegated_memory` because SDK v1 refuses to bind a developer subagent memory grant
`[VERIFIED: local file reports/diagnostics-live.json]`.

## What it uses from the SDK

| Building block | Where | Probe |
|----------------|-------|-------|
| `Agent` with `instructions`, `tools`, `output_type`, `session_id`, `model` | `src/openminion_triage/agent.py` | `agent_creation_instructions`, `agent_creation_tools` |
| `forced_tools` to pin the first tool call | `run_triage(..., force_tools=True)` | `agent_creation_forced_tools`, `forced_tools` |
| `subagent(parent, ...)` for delegation | `src/openminion_triage/probes.py` | `subagent_delegation` |
| `ProviderError`, `TurnTimeoutError`, `AgentOutputValidationError` | `classify_error` in `agent.py` | `provider_error_path`, `turn_timeout_path`, `agent_output_validation_error` |
| `ConfigError` and `UnknownProfileError` | `classify_error` in `agent.py` | `unknown_agent_profile` |
| `run_state` and `stats` on the run result | `src/openminion_triage/agent.py` | `run_state_and_stats` |
| `@tool(min_scope="READ_ONLY", idempotent=True)` custom tools | `src/openminion_triage/tools.py` | `custom_read_only_tool_scope`, `tool_idempotency` |
| The SDK policy classifier for a tool risk | `src/openminion_triage/probes.py` | `tool_idempotency` |
| `openminion doctor --check-turn` | `openminion-triage doctor` | not probed, it needs a live provider |
| The offline `echo` provider | `write_offline_config` in `agent.py` | every offline probe |

The probe list is the claim list: every building block above has a probe, a recorded status
and a test that pins the status. `tests/test_probes.py` pins the offline statuses and
`tests/test_live_report.py` pins the live ones.

## Install and run

```bash
uv sync --all-groups
uv run pytest -q
uv run ruff check .
uv run mypy src
```

Offline, no API key, no network:

```bash
uv run openminion-triage list-issues
uv run openminion-triage run --issue ISS-101
uv run openminion-triage probe --out reports/diagnostics-echo.json
uv run openminion-triage report --in reports/diagnostics-echo.json
```

Live, against a real provider:

```bash
openminion setup --provider openai --model gpt-4o-mini --no-chat
uv run openminion-triage run --issue ISS-101 --live --config ~/.openminion/agents.json
uv run openminion-triage probe --live --config ~/.openminion/agents.json --out reports/diagnostics-live.json
uv run openminion-triage doctor --config ~/.openminion/agents.json --check-turn
```

Live mode reads the key from the environment through the OpenMinion config. This project never
reads, writes or logs a key. The full walkthrough, with the expected output shapes and what to
put on screen, is in `docs/LIVE-RUN.md`.

### A provider that only speaks the Responses API

No provider adapter in the SDK posts to `/v1/responses`, so a gateway that serves only the
Responses API needs a transport in front of it
`[VERIFIED: local file
openminion/modules/llm/providers/openai/adapter.py]`.
This project ships one, `src/openminion_triage/bridge.py`. It is a protocol translator, not an
agent: the SDK still runs the agent, the tool loop and the policy layer.

```bash
export OPENAI_API_KEY=...
uv run openminion-triage bridge --port 8765 --upstream https://agentrouter.org/v1
cp examples/agents-agentrouter.example.json .openminion/agents-agentrouter.json
uv run openminion-triage run --issue ISS-101 --live \
  --config .openminion/agents-agentrouter.json --model gpt-6.2-sol --timeout 1800
```

The example config names the key environment variable and points at the bridge. It holds no
secret, and this project never writes a key to disk.

## The one command workflow

```bash
uv run openminion-triage run --issue ISS-101
```

It takes an issue id, runs the triage through the SDK, prints the structured decision and
writes a run receipt to `reports/runs/ISS-101-<UTC timestamp>.json`. The receipt records the
decision, the tool observations and the SDK facts of that run, and links every claim in the
decision back to the tool call that produced the fact:

```text
issue ISS-101
  mode     offline
  provider echo / echo
  session   ddd0ffd9279345ce8611341fb668476b
  run id    ae3d883a212a43f5ae178b76252e0028
  state     completed
  tools     ['read_issue', 'list_issues', 'issue_stats']
  stats     {'input_tokens': 0, 'output_tokens': 0, 'cache_read_tokens': 0, 'llm_calls': 3, ...}
  schema    not checked: the offline echo provider cannot emit a TriageDecision, run with --live for a validated decision
  reply     triage: Triage issue ISS-101: Crash on startup when the config file is missing. ...
  receipt   reports/runs/ISS-101-<UTC timestamp>.json
```

Offline, the echo provider repeats the prompt, so the run proves the SDK path (session, run id,
run state, stats) but cannot produce a decision. `--structured` turns the schema check on
offline, and it fails, which is the recorded `output_type_validation` failure. A live run checks
the schema by default; `--plain` turns it off.

A claim that cannot be traced to a tool is printed as `unlinked`, never silently dropped. A
claim links as `verbatim` or `partial` when it repeats text from a tool result, and as `values`
when it restates structured values from it: two or more of its labels, or a number together
with the name of its field, such as "a 100% reproduction rate". Absence claims such as "the
record does not report an outage" stay `unlinked`, because no tool result can show what is
missing. `openminion-triage receipt --in <receipt> --relink` recomputes the links of a recorded
receipt with the current linker without changing the file. Across the ten recorded live
receipts that carry a decision, it links 38 of 41 claims, against 26 when they were recorded;
the three left are the absence claims and one loose paraphrase.

The whole demo is one command as well, and it is what the recording runs:

```bash
uv run openminion-triage demo --issue ISS-101 --live \
  --config .openminion/agents-agentrouter.json --model gpt-6.2-sol --timeout 1800
```

It prints the corpus, the model backed run, the receipt, the diagnostics report and what we
learned, in five numbered steps. The script is in `docs/DEMO.md`.

## The two modes

- **Offline** (default): the lab writes an `agents.json` whose agent profile uses the SDK's
  `echo` provider. A turn completes, a session id is returned, the run stats are populated.
- **Live**: the lab points at an existing OpenMinion config with a real provider. Tools are
  called, the answer is validated against the `TriageDecision` schema, and the decision is
  returned as structured data.

The offline mode is not a mock of the SDK. It is the SDK, with the SDK's own echo provider.

## Diagnostics

`openminion-triage probe` exercises eighteen building blocks and writes a report with a table
of probe statuses, the rough edges found, and one line per agent run. Two reports are
recorded in this environment:

- `reports/diagnostics-echo.json`, the offline run: 18 probes, 15 exercised, 1 failed, 2
  skipped, 6 agent runs `[VERIFIED: local file reports/diagnostics-echo.json]`
- `reports/diagnostics-live.json`, the live run against `gpt-6.2-sol`: 18 probes, 16
  exercised, 0 failed, 2 skipped, 6 agent runs
  `[VERIFIED: local file reports/diagnostics-live.json]`

A probe that failed stays failed and a probe that could not be exercised stays skipped with the
reason recorded. The fourteen rough edges, each with a reproduction, are in
`docs/BUILDING-BLOCKS.md`. One of them is an original bug this project found and reported
upstream `[VERIFIED: https://github.com/openminion/openminion/issues/912]`. The maintainer
reproduced it independently and invited a bounded fix `[VERIFIED:
https://github.com/openminion/openminion/issues/912#issuecomment-7295339732]`, our scope proposal
is in the same thread `[VERIFIED:
https://github.com/openminion/openminion/issues/912#issuecomment-7371247602]`, and the fix pull
request against `dev` received a changes-requested review on 2026-12-03
`[VERIFIED: https://github.com/openminion/openminion/pull/975]`. It is not merged. The review
points and how each one is answered are in `docs/UPSTREAM-PR.md`. The other thirteen rough edges
were checked against the upstream tracker, and four of them were already reported there.

## The submission package

| Deliverable | Where |
|-------------|-------|
| Public README with setup and run instructions | this file |
| Short explanation of the SDK workflow | this file and `docs/LIVE-RUN.md` |
| One working example | `uv run openminion-triage run --issue ISS-101` |
| A 1 to 5 minute demo script | `docs/DEMO.md` |
| Building blocks tested, what worked and what did not | `docs/BUILDING-BLOCKS.md` |
| What we learned, with actionable product feedback | `docs/WHAT-WE-LEARNED.md` |
| Ready to paste submission text | `docs/SUBMISSION.md` |
| The original bug we found, and the fix attempt | `docs/UPSTREAM-PR.md` |
| Evidence | `reports/diagnostics-live.json`, `reports/runs/` |

The event asks for exactly these items `[VERIFIED:
https://docs.cortensor.network/community-and-ecosystem/hackathon/hackathon-5]`.

## Layout

```
src/openminion_triage/models.py       Issue and TriageDecision schemas
src/openminion_triage/store.py        issue corpus loader
src/openminion_triage/observations.py tool observation log and claim to tool matching
src/openminion_triage/tools.py        the three read-only tools
src/openminion_triage/agent.py        agent construction, offline config, run wrapper
src/openminion_triage/probes.py       the diagnostics probes
src/openminion_triage/diagnostics.py  report model and markdown rendering
src/openminion_triage/receipt.py      run receipt model and markdown rendering
src/openminion_triage/bridge.py       chat completions to responses protocol bridge
src/openminion_triage/cli.py          command line interface
fixtures/issues.json                  the sample corpus
examples/                            an OpenMinion config that names the key env var
tests/                                unit tests, all offline
docs/DEMO.md                          the demo script, about 3 minutes 45 seconds
docs/WHAT-WE-LEARNED.md                the product feedback note
```

## Facts

Every external claim is tagged in `docs/FACTS.md`. The building blocks that were tested and the
rough edges that were found are in `docs/BUILDING-BLOCKS.md`.
