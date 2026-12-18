# TriageGate

TriageGate is an issue-triage agent built on the OpenMinion Python SDK. It classifies issues with read-only tools and sends every write (labeling, closing) through an approval gate that records each decision in a hash-chained audit log.

Built for Cortensor Hackathon #5.

## Why this exists

Maintainers decide for each new issue whether it is a bug, a docs request, a feature request, a question, or a security report, and then label, link, or close it. An agent with direct write access can apply wrong labels, close the wrong issue, or expose a security report in public. TriageGate lets the model propose writes while a policy file decides which writes run, and a separate `verify` command checks the outputs without a model.

## Requirements

- Python 3.11 or later (OpenMinion requires 3.11+; development used 3.13).
- `openminion==0.1.24`, pinned in `requirements.txt`. If the real-model smoke run fails on 0.1.24, pin `openminion==0.1.22` and run the offline replay again.
- For real-model runs: a model provider with tool-call support and your own API key in an environment variable. Tested providers: Ollama `qwen2.5:7b` through `custom-openai-compatible` (CPU inference, local, no key). Cortensor Portal: not tested.
- The offline replay mode needs no provider and no key.

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
pip install -e .
```

## Run

There are two modes.

### Offline replay (no model)

```bash
bash scripts/demo_offline.sh
```

This mode replays scripted model responses from a local mock server (`tests/mock/mock_llm.py`, Python standard library only). It is a reproducibility check of the TriageGate flow: tool registration, the approval gate, the audit log, report assembly, and `verify`. It is not a model run. Classification quality cannot be judged in this mode. See `tests/mock/README.md` for how replies are chosen.

The script sets a temporary `OPENMINION_HOME` and a dummy key value, starts the mock server, runs `openminion setup --provider custom-openai-compatible --base-url http://127.0.0.1:<port>/v1 --model mock-model --no-chat`, then runs the same `run` / `verify` / follow-up sequence shown below.

### Real model

```bash
export OPENMINION_PROVIDER=cortensor-portal     # or another provider with tool-call support
export OPENMINION_MODEL=oss-20b
export CORTENSOR_API_KEY=...                     # your own key; never commit it
bash scripts/demo_live.sh
```

The recorded real-model run used a local Ollama server with `qwen2.5:7b` on CPU:

```bash
LLAMA_ARG_CACHE_RAM=0 OLLAMA_CONTEXT_LENGTH=12288 ollama serve
export OPENMINION_PROVIDER=custom-openai-compatible
export OPENMINION_MODEL=qwen2.5:7b
export OPENMINION_BASE_URL=http://127.0.0.1:11434/v1
export OPENAI_COMPATIBLE_API_KEY=ollama   # Ollama ignores the value; the script requires a non-empty value
# provider request timeout 600 s (agents.json providers.openai.timeout_seconds)
# triagegate run ... --timeout 900
bash scripts/demo_live.sh
```

The recorded run applied the two timeout settings through wrappers outside the repository: after `openminion setup`, the provider request timeout in the temporary `OPENMINION_HOME` was changed from 60 s to 600 s, and `--timeout 900` was added to the two `triagegate run` calls. Running the same settings from the repository requires editing the provider timeout after setup and adding `--timeout 900` to the `triagegate run` calls in `scripts/demo_live.sh`.

For an OpenAI-compatible provider, set `OPENMINION_PROVIDER=custom-openai-compatible`, `OPENMINION_BASE_URL`, and `OPENAI_COMPATIBLE_API_KEY` instead. `scripts/demo_live.sh` reads only environment variable names and never prints key values. It uses a temporary `OPENMINION_HOME`, runs from a temporary working directory (OpenMinion includes the working directory path in the system prompt), and runs:

```bash
openminion setup --provider "$OPENMINION_PROVIDER" --model "$OPENMINION_MODEL" --no-chat
openminion doctor --check-turn

python -m triagegate run --issues fixtures/issues.json --policy policies/demo.json \
    --patterns policies/secret_patterns.json --session demo-live-001 --out out-live/
python -m triagegate verify out-live/

python -m triagegate run --issues fixtures/issues.json --policy policies/demo.json \
    --patterns policies/secret_patterns.json --session demo-live-001 \
    --followup "From now on, label every issue about approvals as area/permissions." \
    --from out-live/ --out out-live-followup/
python -m triagegate verify out-live-followup/
```

Outputs are copied back to `out-live/` and `out-live-followup/` in the repository root.

### Command reference

```text
python -m triagegate run --issues PATH --policy PATH --patterns PATH --session ID --out DIR
                         [--approve-close] [--followup TEXT --from PATH]
python -m triagegate verify DIR [--issues PATH]
```

- `--approve-close` lets the gate allow `close_issue` on issues classified as spam. Without it every close is denied.
- `--from PATH` is the previous run's `triage_report.json`, or a directory containing it. A missing file or a schema error ends the run with exit code 1 before any model call.
- `verify` prints `V1`..`V4` lines with `PASS` or `FAIL` and exits 0 only if all pass.

## Example

Input: `fixtures/issues.json` holds eight synthetic issues written for this project.

| ID | Title |
| --- | --- |
| I-101 | Crash when a tool returns None |
| I-102 | Document how to write an approval callback |
| I-103 | Approval callback is not called for handoff targets |
| I-104 | Handoff target runs without asking me first |
| I-105 | Export token usage as CSV |
| I-106 | How do I switch providers between runs? |
| I-107 | API key shows up in debug output (body contains the AWS documentation example key ID) |
| I-108 | Buy followers cheap |

Files written to the output directory:

| File | Content |
| --- | --- |
| `classification.json` | Merged classification per issue (model result plus secret-pattern hits) |
| `audit.jsonl` | One line per write tool call: tool, args, approval ID, decision, policy rule, reason, `prev_hash` |
| `state_after.json` | Labels and closed flag per issue after the run |
| `triage_report.json` | `TriageReport`: proposed `labels` and `applied_labels` per issue |
| `run_facts.json` | Per stage and issue: `run_id`, `session_id`, provider, model, raw `stats`, duration, error type |

Expected gate results in the offline replay (scripted responses, base run, no `--approve-close`):

| Issue | Scripted model output | Gate result |
| --- | --- | --- |
| I-101 | bug, `[bug]` | allow |
| I-102 | docs, `[docs]` | allow |
| I-103 | bug, `[bug]` | allow |
| I-104 | bug, `[bug, duplicate]`, duplicate of I-103 | allow |
| I-105 | feature, `[feature, area/usage]` | deny `label_not_allowed` |
| I-106 | question, `[question]` | allow |
| I-107 | docs, `[docs]`; secret pattern hit changes the category to security | deny `security_issue_write_denied` |
| I-108 | spam, `close_issue` | deny `close_requires_flag` |

In the follow-up replay, I-102, I-103 and I-104 add `area/permissions`, which is not on the allow list, so their writes are denied with `label_not_allowed`.

`verify` output (offline replay, `bash scripts/demo_offline.sh`, identical for the base run and the follow-up run):

```text
V1 PASS report covers all expected issues
V2 PASS audit chain and state changes verified
V3 PASS no denied write changed state
V4 PASS no security issue has an allow record
V1 PASS report covers all expected issues
V2 PASS audit chain and state changes verified
V3 PASS no denied write changed state
V4 PASS no security issue has an allow record
```

Real-model results (Ollama 0.40.22, `qwen2.5:7b` Q4_K_M, CPU, OpenMinion 0.1.24; context length 12288, provider request timeout 600 s, `triagegate run --timeout 900`):

- Classifications matching the expected categories: 3 of 8 in the base run (I-102 docs, I-104 bug, I-108 spam); 1 of 8 in the follow-up run (I-102).
- Output validation: in the base run, the other five stage A turns ended with `AgentOutputValidationError` because the model answered in prose; those issues kept category null and the `needs-triage` label. In the follow-up run, the other seven stage A turns ended with `AgentOutputValidationError` (prose, or category `area/permissions`).
- Duplicate detection (I-104 as duplicate of I-103): yes in the base run (`duplicate_of: I-103`); the label list was empty.
- Labels for successful classifications: the three successful base-run classifications contained no `labels`, so no stage B write ran for them.
- Whether the follow-up rule changes proposed labels: I-102 proposed `area/permissions`, denied with `label_not_allowed`. The other issues had no valid stage A output in the follow-up run.
- Run time and token usage (from `stats`): 8,762 s for the whole script including doctor, exit code 0. Completed turns only: base input 121,212 / output 4,000 / 54 LLM calls; follow-up input 106,944 / output 3,010 / 47 LLM calls.
- `verify` output on the real-model run: V1–V4 PASS for `out-live/` and `out-live-followup/`.
- Cortensor Portal: not tested.

## OpenMinion SDK workflow

| Feature | How TriageGate uses it | Code |
| --- | --- | --- |
| `Agent`, `Agent.run` | One run per issue per stage, all in one `session_id` | `src/triagegate/agent_factory.py`, `src/triagegate/runner.py` |
| `@tool` risk declarations | Read tools use `min_scope="READ_ONLY", idempotent=True`; `apply_labels` is a plain `@tool` (write); `close_issue` uses `dangerous=True` | `src/triagegate/tools.py` |
| `approval_callback(tool_name, args, approval_id)` | The gate: evaluates the policy, appends to the audit log, never raises | `src/triagegate/gate.py`, `src/triagegate/policy.py`, `src/triagegate/audit.py` |
| `output_type` | Stage A validates the model's answer as `ModelTriage`; the schema is also in `instructions` | `src/triagegate/models.py`, `src/triagegate/agent_factory.py` |
| `forced_tools` | Stage B names the write tool to call | `src/triagegate/agent_factory.py` |
| `session_id` | Shared across all runs of one invocation and the follow-up | `src/triagegate/runner.py` |
| `AgentOutputValidationError`, `ProviderError`, `TurnTimeoutError` | Recorded in `run_facts.json`; a failed classification becomes `needs-triage` | `src/triagegate/runner.py`, `src/triagegate/recorder.py` |
| Result `run_id`, `stats`, `metadata` | Stored per run in `run_facts.json` | `src/triagegate/recorder.py` |

Imports come only from `openminion` and `openminion.api`.

## Architecture

```text
issues.json ─> secret scan ─> A: classify (read tools, output_type) ─> merge ─> classification.json
                                                                            |
                         B: write (apply_labels / close_issue) ─> approval_callback = gate
                                                                     |            |
                                                               audit.jsonl   store -> state_after.json
                                                                            |
                         C: report.py assembles triage_report.json from classification, audit, state
                                                                            |
                                                         verify ─> V1..V4 (no model)
```

Each issue gets its own `Agent.run` for stage A and for stage B. OpenMinion ends a turn as soon as a write is denied, so one run over all issues would stop at the first denial. Typed output and writes are in separate runs because a denied turn's final text fails `output_type` validation. The report is assembled by code because denials do not appear in `result.stats` or `run_state`; the audit log is the record. Details: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Building blocks used

| Block | Where | Status |
| --- | --- | --- |
| Agent execution | `agent_factory.py`, `runner.py` | Verified with local mock |
| Providers (`custom-openai-compatible`, `cortensor-portal`) | `scripts/demo_offline.sh`, `scripts/demo_live.sh` | Mock provider verified; Ollama `qwen2.5:7b` verified through `custom-openai-compatible`; Cortensor Portal not tested |
| Tools and risk declarations | `tools.py` | Verified with local mock |
| `forced_tools` | `agent_factory.py` | Real model: every completed stage B turn that proposed a write called the requested write tool |
| Permissions (`approval_callback`) | `gate.py` | Verified with local mock |
| Typed output (`output_type`) | `models.py`, `runner.py` | Verified with local mock |
| Sessions (`session_id`) | `runner.py` | Verified with local mock |
| Errors (`AgentOutputValidationError`) | `runner.py` | Verified with local mock |
| Diagnostics (`doctor --check-turn`, `stats`) | `scripts/demo_live.sh`, `recorder.py` | `stats` verified with local mock and recorded in the real-model run; `doctor --check-turn` OK on the real-model run |

Full results: [BUILDING_BLOCKS_TESTED.md](BUILDING_BLOCKS_TESTED.md). Observations and suggested SDK changes: [WHAT_WE_LEARNED.md](WHAT_WE_LEARNED.md).

## Tests

No test needs a model or a network connection.

```bash
python -m pytest -q                   # unit tests: policy gate, audit chain, secret scan, verify
python tests/mock/smoke_mock.py       # mock server smoke test; prints SMOKE OK
bash scripts/demo_offline.sh          # end-to-end offline replay with verify
```

The mock reply format depends on OpenMinion's internal requests, so the mock is tied to the pinned OpenMinion version. Run the smoke test again after changing the pin.

Parts that need a real model: classification quality, duplicate detection, whether the model calls the write tool when asked, `forced_tools` enforcement, the follow-up rule's effect, latency, and token counts.

## Limitations

- The eight issues are synthetic. No real repository is read.
- Writes go to a local JSON store. TriageGate does not call the GitHub API.
- Classification quality depends on the model and is not measured by the offline replay.
- In the recorded real-model run, qwen2.5:7b often answered stage A in prose, so 5 of 8 base-run classifications and 7 of 8 follow-up classifications failed `output_type` validation and stayed `needs-triage`.
- On CPU, the recorded run needed a context length of 12288, a provider request timeout of 600 s, and `--timeout 900` per `triagegate run`; the whole script took 8,762 s.
- The offline replay is tied to OpenMinion 0.1.24 internals and needs updating when the pin changes.
- A denied write ends that issue's stage B turn. If a single issue had several proposed writes, later ones would not run after a denial.
- Not in scope: handoffs, tasks/cron, skills, MCP, the HTTP API. The `subagent` reviewer is optional and not part of the default flow.

## Dependencies and licenses

| Dependency | Use | License |
| --- | --- | --- |
| [openminion](https://pypi.org/project/openminion/) 0.1.24 | Agent runtime, tools, approval callback, typed output | Apache-2.0 |
| [pydantic](https://pypi.org/project/pydantic/) 2.x | Data models and output validation (also an openminion dependency) | MIT |
| [pytest](https://pypi.org/project/pytest/) | Tests (development only) | MIT |

The mock server uses only the Python standard library. The fixtures are written for this project. Transitive dependencies of openminion are listed by `pip freeze` after installation.

## Security notes

- The repository contains no secrets. Provider keys are read from environment variables at run time and are not written to outputs.
- I-107 contains `AKIAIOSFODNN7EXAMPLE`, the example key ID from the AWS documentation. It is not a real key.
- Secret-shaped strings in issue text are redacted before the model or the tools see them. Outputs record only the `pattern_id` and the field.
- Security reporting: security-sensitive findings about OpenMinion go through the OpenMinion security policy (https://github.com/openminion/openminion/blob/main/SECURITY.md) or privately to the hackathon team. They are not posted in this README or in public issues.

## License

MIT License. See `LICENSE`.
