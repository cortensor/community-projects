# Andal

**A reliability layer for OpenMinion agents on open models.** *Andal* is Indonesian for "reliable".

OpenMinion turns one user turn into 7–10 LLM calls: a freshness classifier, a task-context update, the action call, a closure judge, and more. Each of those calls requires the model to emit an exact tool call or JSON shape. Small open models, the ones Cortensor serves (gpt-oss-20b, Gemma 4, Qwen 3.5 9B, gpt-oss-120b), miss that shape often enough that whole turns fail. The failures look like canned replies ("Please restate the current task") or "closure judgment unavailable". We recorded all of these on live traffic.

Andal has four parts:

| Part | What it does | Command |
|---|---|---|
| **Gateway** | OpenAI-compatible proxy between OpenMinion and Cortensor Portal or OpenRouter. It repairs malformed responses, resamples the ones it cannot repair, and writes every call to a JSONL ledger. | `andal gateway` |
| **Bench** | A conformance suite of 7 tasks that exercises the OpenMinion SDK building blocks. Every model runs it twice: `raw` (repairs off) and `andal` (repairs on). | `andal bench`, `andal report` |
| **Trust gate** | An `approval_callback` that asks N independent models to vote before a dangerous tool runs. Every decision goes into a hash-chained receipt log. This is Cortensor's redundant-inference idea applied to agent permissions. | `andal.trust.TrustGate` |
| **Doctor and lint** | Doctor diagnoses each model from the ledger and suggests a gateway profile. Lint statically catches OpenMinion traps that are tracked upstream, each with its issue link. | `andal doctor`, `andal lint` |

The `claude-haiku` alias (Claude Haiku 5.5 through the official `anthropic` SDK, translated to and from the OpenAI format) is a **control arm**, not a Cortensor model. A frontier model running the same tasks shows which failures come from the open models' output format and which come from the tasks themselves. It can also serve as one more trust-gate validator.

No change to OpenMinion is needed. Agents point at the gateway with ordinary `agents.json` provider settings, which `andal setup` writes for you.

## Quick start

```bash
uv venv --python 3.12 && uv pip install -e ".[dev,claude]"
export OPENROUTER_API_KEY=...        # or CORTENSOR_API_KEY (Portal), or HF_TOKEN / `hf auth login` for the hf/ aliases
andal gateway &                      # http://127.0.0.1:8787/v1
andal setup                          # writes .andal/.openminion/agents.json: andal-<model> and raw-<model>
andal bench --models gpt-oss-20b --runs 3
andal bench --models claude-haiku --runs 3   # optional control arm (needs ANTHROPIC_API_KEY or `ant auth login`)
andal doctor
andal lint path/to/your/agent/project
```

To use one of the agents from your own code:

```python
import os; os.environ["OPENMINION_HOME"] = ".andal"
from openminion import Agent
with Agent(agent_id="andal-gpt-oss-20b", tools=[...]) as agent:
    print(agent.run("...").text)
```

`examples/trusted_refund.py` is a support agent whose `refund_order` tool is gated by three validator models.

### Verify offline, no API key needed

```bash
pytest -q                                          # 52 tests; failure shapes come from recorded traffic
andal report evidence/pilot-gpt-oss-20b            # re-derives every number from committed JSONL
andal doctor --ledger evidence/pilot-gpt-oss-20b/ledger.jsonl
```

## How it uses the OpenMinion SDK

| SDK surface | Where |
|---|---|
| `Agent(agent_id=, instructions=, tools=, output_type=, session_id=)`, `.run(timeout_seconds=, approval_callback=)` | `bench.py`: every task; `examples/` |
| `@tool(min_scope=, idempotent=, dangerous=)` | `bench.py`: `lookup_order`, `find_customer`, `list_orders`, `schedule_reminder`, `archive_ticket` |
| `output_type=` (pydantic) and `AgentOutputValidationError` | `bench.py`: `structured` task |
| `approval_callback` | `trust.py`: `TrustGate` is a drop-in callback |
| `subagent(parent, ...)` | `bench.py`: `subagent` task |
| `ProviderError`, `TurnTimeoutError` | `bench.py`: outcome classification |
| `agents.json` providers / `provider_config_overrides` / `model_connections` | `omconfig.py` |

## What the gateway repairs

Every repair below comes from a failure shape we captured from a real model. The test fixtures reproduce each one.

| Repair id | Observed failure |
|---|---|
| `retry:upstream_tool_validation_400` | Groq behind OpenRouter rejects a sampled tool call with HTTP 400 `tool_use_failed`. A resample passes. |
| `retry:upstream_tool_contract` + `forced_tool_emulated` | **Cortensor Portal** validates sampled tool arguments server-side and returns HTTP 502 `model_tool_contract_violation`, without the rejected arguments. Andal re-asks the forced call as plain JSON without native tools, then rebuilds and schema-conforms the call itself. |
| `unknown_tool_call_dropped` | The model calls a tool that was not offered, usually an OpenMinion internal named in the system prompt (openminion#1273). |
| `forced_tool_call_from_content` | `tool_choice` forces `submit_output`, and the model writes the arguments as text. |
| `tool_call_recovered_from_text` | The model writes `{"tool_calls":[...]}` or `<tool_call>` in content. |
| `tool_args_schema_conformed` | The closure judge sends `"memory_use_refs": null` against a non-nullable schema, so OpenMinion reports "closure judgment unavailable". |
| `task_update_normalized` | `operation:"update"` on an absent task, or a missing objective, makes OpenMinion return "Please restate the current task" (openminion#719, #895). |
| `tool_args_json_repaired`, `tool_name_matched`, `json_content_extracted` | Fenced or trailing-comma JSON, namespaced or misspelled tool names, prose-wrapped JSON. |
| `retry:empty`, `retry:forced_tool_missing`, `max_tokens_escalated` | Empty replies; a forced tool that was skipped; reasoning that ate the whole token budget. |

The gateway repairs only what it can repair unambiguously. Everything else it resamples. The `raw/` arm logs `would_repair` without acting, so the same ledger measures how often each model needs help.

## Security notes

- The gateway holds upstream API keys, so it only accepts `application/json` requests with a loopback `Host`. That blocks cross-site requests and DNS rebinding. Set `ANDAL_GATEWAY_KEY` to require a bearer key; it is required before the gateway will listen on a non-loopback address.
- Text is promoted to a tool call only when the whole message is the call. JSON inside prose, such as a quoted injected tool result, stays text. Dangerous tools still go through OpenMinion's approval policy.
- Trust-gate validators must reply with exactly one JSON object, or they abstain. The task and arguments reach them JSON-encoded inside `<untrusted>` markers.

## Evidence

| Run | Upstream | Calls delivered as HTTP 200 (raw → andal) | Task pass (raw → andal) |
|---|---|---|---|
| `evidence/portal-oss-20b-t900/` | **Cortensor Portal** `oss-20b`, during its "Partial service disruption" | **6/24 (25%) → 13/16 (81%)** | 0/4 → 0/4 (turns hit the 900 s timeout: p50 latency 112 s per call, about 8 calls per turn) |
| `evidence/pilot-gpt-oss-20b/` | OpenRouter `gpt-oss-20b` | see REPORT.md | 6/7 → 6/7 (N=1). It found the closure-judge null-argument and `task_update` failure modes, which are now repaired |

The Portal run shows what the gateway is for: the same agent traffic, where Andal turned three out of four failed upstream calls into responses OpenMinion could use. This includes live `forced_tool_emulated` recoveries from Portal's `model_tool_contract_violation`. A longer-timeout Portal run is in progress (see `STATUS.md`). Every number can be re-derived with `andal report <dir>`.

## Layout

```
src/andal/  gateway.py repairs.py omconfig.py bench.py report.py trust.py doctor.py lint.py cli.py
tests/      repairs, gateway (mock transport), trust, lint, doctor
evidence/   committed bench results and ledgers
examples/   trusted_refund.py
```

MIT licensed. Built for Cortensor Hackathon #5 on `openminion==0.1.27`.
