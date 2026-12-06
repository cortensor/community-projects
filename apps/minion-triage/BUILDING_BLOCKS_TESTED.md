# Building Blocks Tested — OpenMinion 0.1.25

Everything below was produced by running the code in this repository against
`openminion==0.1.25` (installed from the public repository at
`github.com/openminion/openminion`, default branch `main`, 2026-12-06). Each
finding states the command that reproduces it and the log file that holds the
evidence, under `runs/`. Nothing here is inferred from reading the source alone.

Environment: Linux container, Python 3.12.16, no GPU, no Cortensor Portal
access. Model backend: a key-less OpenAI-compatible gateway serving
`gpt-oss-20b` (the same model family as Portal's `oss-20b`) for the live runs,
and a scripted local model (`tests/scripted_model.py`) for protocol-level runs.

---

## 1. Agent execution

**What I exercised.** `openminion.Agent` as a context manager, one `run()` per
turn, both with application tools and without:

```python
with Agent(config_path=..., agent_id="openminion", tools=build_tools(ctx),
           output_type=TriageReport, session_id="minion-triage-demo") as agent:
    result = agent.run("Triage the newest 4 untriaged open issues …",
                       timeout_seconds=600,
                       approval_callback=my_policy)
```

**What worked.** The facade is small and predictable. `with` closes the runtime
cleanly; a second process can open a new `Agent` with the same `session_id` and
run another turn. `result.stats` and `result.metadata` are unusually rich for a
0.1 release (`llm_calls`, `tool_calls`, `llm_call_counts_by_purpose`,
`tool_loop_termination_reason`, `elapsed_ms`).

**What broke.** See F-01, F-03, F-06: a single turn is expensive in model calls,
carries a large fixed prompt, and can return a runtime diagnostic as the
answer text. A tool-using turn that produced correct work still ended with
`"[act] closure judgment unavailable; turn marked unverified and stopped."`
(F-05).

---

## 2. Models and providers

**What I exercised.** `openminion setup --list-providers` (20 presets),
`custom-openai-compatible` setup with `--base-url`, `tool_call_strategy`
`native` vs `hybrid`, `openminion doctor --check-turn --json`, and failure
handling for HTTP 402/413.

**What worked.** Presets are complete and the custom OpenAI-compatible path
accepted an arbitrary base URL, model id, and API-key env var without touching
source. Switching `tool_call_strategy: hybrid → native` removed a contradictory
text-level tool contract (F-07) and 501 characters from every tool-turn prompt.
`doctor --check-turn` correctly caught a provider that could not serve the
turn and reported `PROVIDER_ERROR` with the upstream status.

**What broke.** Retries ignore `Retry-After` and do not respect the configured
attempt budget (F-04); oversized prompts are discovered only by the provider
(F-02); the hybrid tool contract tells the model to answer with
`{"tool_calls": […]}` *and* passes native `tools` in the same request (F-07).

Evidence: `runs/gateway-requests.jsonl` (statuses, attempts, body sizes),
`runs/prompt-budget.txt` (per-call sizes), `runs/doctor.json` (doctor output,
reproduced by `openminion doctor --check-turn --json`).

---

## 3. Tools

**What I exercised.** Two `@openminion.tool` functions:

```python
@tool(min_scope="READ_ONLY", idempotent=True)
def fetch_new_issues(limit: int = 5) -> str: ...

@tool(idempotent=False)                     # → WRITE, unknown reversibility
def propose_label_change(number: int, labels: list[str], reason: str) -> str: ...
```

**What worked.** The risk classification from `min_scope` / `idempotent` is
clear and matched the documented table exactly: the read tool ran without a
prompt, the write tool paused for confirmation. Argument schemas were derived
from type hints (`list[str]`, `int`) without extra annotations. Workspace-scoped
file writes stayed inside the project.

**What broke.** Tool exposure is all-or-nothing on the SDK surface (F-02): if
`tools=` is omitted, the agent gets the entire built-in catalog (106 tools,
47.2 KB of schema in the first request); `Agent.run()` has no `allowed_tools`
argument even though `APIRuntime.submit_turn()` documents one. The tool schema
block sent to the model includes internal metadata warnings (F-08).

Evidence: `runs/tools-prompt-47210.txt` (request size with the default
catalog), `tests/probe_approval.py` and its output in `runs/approval-probe.txt`.

---

## 4. Permissions and approvals

**What I exercised.** A policy callback on the turn plus a write tool:

```python
def decide(tool_name, args, approval_id) -> bool:
    ...
agent.run(prompt, approval_callback=decide)
```

**What worked — this is the best part of the runtime.** The callback fired once
per write call with the exact arguments and a stable approval id:

```
APPROVAL REQUESTED: propose_label_change {'number': 1012, 'labels': ['bug', 'area:api'],
                                          'reason': 'critical replay bug'} call_propose_label_change
```

Approving once let the tool run (`ctx.calls` recorded the execution); the
`allow_once`/`deny` distinction behaves as documented, and a read tool never
asked.

**What broke.** The approval arrives *after* the read tool already ran, which is
correct, but the failure mode of the turn (F-05) means an operator can approve a
side effect and then receive a failed run with no rollback and no pointer to
what executed.

---

## 5. Sessions

**What I exercised.** One session id across turns and processes; a 31-message
session (`minion-triage-demo`) followed by a new process asking what the earlier
turn decided.

**What worked.** Messages persist correctly. `messages` holds 31 rows for the
demo session, and a later process reuses the session without error. The session
metadata records the per-turn tool allowlist (`turn_tool_allowlist`), which is a
useful audit trail.

**What broke.** Recall did not survive the process boundary: the follow-up turn
in the same session answered *"I can't reliably identify which issue I marked as
the top priority or what severity I gave it"* although those messages are on
disk. The turn's request was 12,361 characters, i.e. runtime scaffolding plus
the new prompt only — prior messages were not in the prompt. Whether this is
intended (memory-capsule only) or a context-assembly defect is exactly the
question I would ask the team; `runtime.memory_dynamic_retrieval_enabled` is
`false` in the generated config and may be the switch.

Evidence: `runs/session-probe.jsonl`, `reports/reply-1012-2026-12-06-2227.md`.

---

## 6. Memory

**What I exercised.** `memctl list --agent-id openminion --json`,
`memctl list --scope session`, after several runs.

**What worked.** Memory is on by default and records are queryable: 28 records
were written by the runs in this workspace.

**What broke.** All 28 are `type: "decision"` (routing telemetry), not durable
facts — a project that wants "this issue was already triaged" must keep its own
ledger, which is why `state/seen.json` exists here. `memctl list` without a
namespace id fails with `Error: --scope or at least one namespace id is
required`, and the obvious follow-up `--scope session` fails with
`Error: invalid scope: 'session'` without listing the accepted values (F-09).

---

## 7. Skills

**What I exercised.** `skillctl list`, and the documented bundle layout
(`AGENT.md`, `SOUL.md`, `SKILLS/`).

**What worked.** `skillctl list` returns valid JSON (`{"ok": true, "skills": []}`).

**Not tested.** Attaching a `SKILL.md` to an SDK-created agent: the SDK has no
skill parameter, so a skill can only reach a turn through operator configuration
or the CLI. I did not run a skill-selection turn; this section is honest scope,
not a finding.

---

## 8. Tasks and planning

**What I exercised.** The `task_update` contract that the runtime injects into
every tool-using turn, and the built-in task tools (`agent.get`, `agent.list`,
…, 106 in total) that appear when `tools=` is omitted.

**What worked.** Nothing failed: task tools are discoverable and the contract is
internally consistent.

**What broke.** The contract text ("include exactly one task_update across the
entry response … expected_revision must match CURRENT TASK … user_quote …") is
part of the 9,248-character system prompt on *every* tool turn, even when the
turn has a single deterministic tool call and no plan (F-03).

---

## 9. Delegation

**Not tested live.** The shipped `examples/sdk/delegation.py` was read, and
`subagent()`/`Handoff` are exported from the root package, but a delegated turn
needs another full provider chain and the demo backend allows one reply per 45
seconds, so a delegation run cannot finish inside a session. I am flagging the
gap rather than claiming behaviour I did not observe.

---

## 10. Diagnostics

**What I exercised.** `openminion doctor --check-turn --json`,
`openminion tools list`, `openminion agent ls`, `sessctl list`, `memctl`,
`skillctl`.

**What worked.** `doctor` is genuinely useful: it checks config, storage
migrations, provider key presence, channel posture, security findings, and runs
one real turn. It caught the provider failure in this workspace and reported
`summary: {fail: 1, ok: 23, warn: 3}` with per-finding remediation text.
`tools list` and `agent ls` returned machine-readable output.

**What broke.** `sessctl list` — a documented operator entrypoint — crashes on a
default install:

```
ModuleNotFoundError: No module named 'web3'
  openminion/tools/blockchain/resolution.py:10
```

The optional `blockchain` extra is imported unconditionally by the session CLI
(F-10). `doctor` also reports `WARN identity.bundle: Identity profile is
missing in IdentityCtl for agent 'openminion'` on a fresh setup without saying
whether that matters for a plain SDK run.

---

# Findings, in priority order

| ID | Finding | Impact | Evidence |
| --- | --- | --- | --- |
| F-01 | A tool-using SDK turn costs **8 provider calls** (entry 1, act 3, freshness_classify 2, judge 1, reflect 1); a text turn costs 4. | 8× cost and latency per turn; unusable on rate-limited or small-quota providers | `stats.metadata.llm_call_counts_by_purpose` from any tool run |
| F-02 | Omitting `tools=` gives the agent **106 built-in tools / 47.2 KB** of schema; the same turn with `tools=[]` is 11.0 KB. `Agent.run()` has no per-turn tool allowlist. | 413 from providers; the default SDK turn cannot run on a 16 K-character gateway | `runs/tools-prompt-47210.txt`, `runs/scripted-call-chain.jsonl` |
| F-03 | The brain `decide` contract plus style overrides add a **9,248-character system prompt to every tool turn** (7,423 characters for the entry call alone). `complex_request_plan_policy=off` does not remove it. | Even a 3-tool agent needs a ≥16 K-token context; small models see mostly scaffolding | `runs/prompt-budget.txt` |
| F-04 | Provider retries ignore `Retry-After` and overshoot the configured budget: **9 identical requests in 12 s** against a 402 that asked for 33 s, and a 413 retried three times unchanged. | Hammers rate-limited endpoints; turns die far from their cause | `runs/retry-storm-proxy.jsonl` (attempts at 21:53:02–21:53:08) |
| F-05 | When the closure judge's own model call fails, the turn is **discarded and the body replaced** by `"[act] closure judgment unavailable; turn marked unverified and stopped…"` — even though tool side effects already ran and a final answer existed. | Silent data loss for the caller; side effects without a result | `tests/probe_approval.py`, `runs/approval-probe.txt` |
| F-06 | `AgentRunResult.text` carries an agent-name prefix (`"openminion: …"`) and structured output validates that prefixed text verbatim, so `output_type=TriageReport` raised `AgentOutputValidationError` with a truncated input string. | Typed output is unusable when the prefix or a diagnostic is present; the error hides the real payload | `tests/test_minion_triage.py::test_parse_accepts_agent_name_prefix` reflects the workaround |
| F-07 | `tool_call_strategy: hybrid` sends native `tools` **and** a text system message "return `{"tool_calls":[…]}`". | contradictory instructions; +501 characters per request | `runs/prompt-budget.txt` |
| F-08 | Tool schemas sent to the model include internal bookkeeping: `"metadata_complete": false, "metadata_warnings": ["missing_capability_tags","missing_feasibility_descriptors"]`. | model tokens spent on runtime metadata; encourages the model to reason about the framework | `runs/prompt-budget.txt` |
| F-09 | `memctl` rejects `--scope session`/`--scope global` with `invalid scope`, listing nothing; every record written by these runs is `type: decision`. | operators cannot discover the namespace contract from the CLI | `memctl list --scope session` |
| F-10 | `sessctl list` fails on a default install with `ModuleNotFoundError: No module named 'web3'`. | a documented entrypoint is broken unless the `blockchain` extra is installed | `sessctl list` |

## What the runtime got right

- **Policy classification from tool metadata** (`min_scope`, `idempotent`,
  `dangerous`) is simple to author and behaved exactly as documented: the read
  tool never prompted, the write tool always did.
- **The approval callback signature** `(tool_name, args, approval_id) -> bool`
  is enough for a real operator UI; the id is stable and the arguments arrive
  parsed.
- **`doctor`** found a real provider failure in one command and gave per-finding
  remediation text.
- **Stats metadata** (`llm_calls`, `tool_calls`, `llm_call_counts_by_purpose`)
  made every finding in this document measurable from the SDK itself; that is
  rare at 0.1 and is the reason this report exists.
