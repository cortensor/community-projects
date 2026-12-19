# Building blocks tested

**Project:** Issue Radar — a repeatable issue-triage and release-notes agent.
**SDK:** `openminion>=0.1.22,<0.2` (Python 3.12, Linux x86_64). The suite was re-run
on **0.1.22, 0.1.24, 0.1.25, 0.1.26 and 0.1.27** (0.1.25 on 2026-12-03, 0.1.26 on
2026-12-13, 0.1.27 on 2026-12-19) and the 38 offline tests pass on all five
(`evidence/verification/tests-matrix-2026-12-19.txt`: 38 passed in each of 0.1.22,
0.1.24, 0.1.25, 0.1.26 and 0.1.27).

**What changed between releases — read this before trusting a verdict:**

| Verdict | 0.1.22 | 0.1.24 | 0.1.25 | 0.1.26 | 0.1.27 |
|---|---|---|---|---|---|
| confirmed-bug | 5 | 5 | **3** | **3** | **3** |
| improvement | 3 | 3 | 3 | 3 | 3 |
| pass | 2 | 2 | 4 | 4 | 4 |

0.1.27 (2026-12-15) is a small release: adaptive Brain recovery now carries a
missing-plan outcome as a typed result, plus notes on Cortensor Router session-ID
resolution and MCP tool publication; behaviour is otherwise unchanged. All ten
probe verdicts are identical to 0.1.26 (`evidence/probes/versions/0.1.27/`).

P02 (a turn without `default_channel` is refused) and P03 (a failed turn binds the
session to `channel=''` for good) **were fixed in 0.1.25** by
[PR #864](https://github.com/openminion/openminion/pull/864) — the profile now falls
back to `console`. Both probes pass there and fail on 0.1.22/0.1.24, which is why the
probe suite now prints and stores the version it ran on
(`evidence/probes/versions/0.1.25/probes.meta.json`). Three findings still reproduce on the
latest releases checked, 0.1.25, 0.1.26 and 0.1.27: P04, P09 and P10. P07 and P08 are recorded as rough edges rather than
defects, because measuring the full turn showed a well-formed call is not lost: the
runtime repairs the injected control key before dispatch, and `forced_tools` only
narrows the *entry* request (§2, §3).

**Method:** ten deterministic probes (`probes/run_probes.py`, ≈10 s, no model
calls) plus real model-backed runs recorded under `evidence/`. Every claim below
has a command that reproduces it.

```bash
PYTHONPATH=src:probes .venv/bin/python probes/run_probes.py   # writes evidence/probes/
```

Verdicts: **works** = behaved as documented; **bug** = reproducible defect;
**rough** = works but the ergonomics cost a builder real time.

| # | Building block | What Issue Radar does with it | Verdict | Finding |
|---|---|---|---|---|
| 1 | `APIRuntime` + `Agent` execution loop | one runtime, two agents, per-batch sessions | works (costly) | 6 model calls per trivial turn (§1.1) |
| 2 | `@tool` + typed args | 1 triage tool, 1 release tool, nested Pydantic | bug | invalid `task_update` discards the call (P10, #719); schema/instruction mismatch (P07) |
| 3 | `forced_tools` | not used in production (see finding) | rough | narrows the entry request to the forced tool (P08) |
| 4 | `output_type` | attempted for release notes and duplicate verdict | bug | schema never sent (P09); agent-id prefix breaks JSON (#567) |
| 5 | Sessions | stable per-repo session, per-batch isolation | bug on ≤0.1.24, fixed in 0.1.25 | failed turn poisoned the session (P03) |
| 6 | Memory | SQLite decisions keyed by issue revision + runtime memory | rough | 1,600-char capsule, silent truncation |
| 7 | Action policy / approvals | 3 gated write tools (`WRITE_SAFE`, `ask`) behind `approval_callback`; `submit_triage` stages proposals | works | allow_once runs once, deny never runs, no operator never applies (§7) |
| 8 | Delegation | `subagent()` duplicate auditor (verified live) | rough | `Handoff` unbounded (#774), so not wired |
| 9 | Cortensor Portal | preset + config included, not exercised | not tested | no access — documented honestly |
| 10 | Diagnostics | `runtime_posture`, `capability_report`, `tool_inventory_report` | works | undocumented shapes (P01) |
| 11 | Config / profiles | `agents.json`, `default_channel`, action rules | bug on ≤0.1.24, fixed in 0.1.25 | channel required (P02) |
| 12 | Provider failures | 402/413 handling with retry + proxy | rough | opaque `ProviderError` |

---

## 1. Execution loop (`APIRuntime`, `Agent`)

**Run.** `make demo` → `Agent.run("Triage …")` with one tool.

**Observed (from `AgentRunResult.stats`).** A turn that makes one tool call reports
`llm_calls=6`, `tool_calls=1`, `input_tokens≈12k`. The metadata shows the split:
`entry`, two `act` steps, `freshness_classify`, `judge`, `reflect`, plus a memory
fact-extraction call. On a 45 s-per-call free tier the turn takes ~4.5 minutes.

**A related gap:** when the post-turn call fails (413 on the free tier), the
exception carries no run stats, so the run record shows `calls=0` even though ten
upstream calls happened (`evidence/provider-calls.jsonl` is the independent
receipt). The report simply omits the statistics line rather than printing zeros.

**Verdict:** works, but there is no documented way to turn off freshness/judge/
reflect for a programmatic, tool-driven agent. A `lean` profile would cut ~3× cost.
**Finding:** `docs/WHAT_WE_LEARNED.md` §8.

---

## 2. Tools (`@tool`, typed arguments)

- **Nested Pydantic models work.** `SubmitTriageArgs.decisions: list[TriageDecision]`
  produces a `$defs`-based schema (probe P06). Providers that only accept a flat
  schema (GBNF/llama.cpp) need a conversion step the SDK does not document.
- **Two functions may share a tool name** inside one Agent and silently shadow each
  other (P04, known #918). A constructor-time check would prevent it.
- **`forced_tools` accepts an unregistered name** (P05) — the mistake surfaces only
  at run time.
- **The `task_update` contract is stated three different ways (P07, rough).** The
  entry instruction tells the model to include `task_update` in the tool arguments;
  `@tool` builds an `extra="forbid"` args model, so the key is not part of any tool's
  declared contract and a direct `handler({..., "task_update": ...})` raises; and a
  tool that *declares* the argument is refused outright before any model call
  (*“The selected tool uses the reserved entry argument task_update”*).

  Probe P07 measures all three facets in one run, because only one of them is a bug:

  | Facet | Measured result | Consequence |
  |---|---|---|
  | args model | `ValidationError: task_update` | the SDK's own contract excludes the key |
  | real turn, valid `task_update` | **tool ran** | the runtime repairs the payload before dispatch |
  | tool declares the key | turn refused, 0 provider calls | a builder cannot make the contract explicit |

  So a well-formed call is not lost — the cost is diagnoseability plus one refusal path
  that cannot be discovered from the docs. We keep `sdk_tools.permissive_tool` (the
  same `ToolDecl`/`ToolFamilySpec` with runtime keys stripped) as defence in depth, and
  the prompt tells the model not to send the key.

  **P10 is the user-visible half of this story, and it is a real defect.** The runtime
  validates `task_update` *before* the tool: omitted → the decision is stored; valid →
  stored; invalid (`operation: start` with no objective, or a `user_quote` that does
  not match the latest message) → the turn answers “I could not safely update the task
  conditions” and the tool never runs. A correct-looking tool call vanishes, and the
  model cannot know which quote the validator wants. Reproduced on 0.1.22, 0.1.24 and
  0.1.25 with the same three-variant script (`evidence/review/` in the submission
  package; upstream #719 describes the same failure).

---

## 3. `forced_tools`

Probe P08 records the exact `tools` array per call:

```
tools per call: [['alpha_tool'], ['submit_output'], ['submit_output'],
                 ['alpha_tool', 'beta_tool'], ['alpha_tool', 'beta_tool'],
                 ['submit_output'], ['submit_output']]
```

An Agent built with `tools=[alpha, beta], forced_tools=["alpha_tool"]` sends **only**
`alpha_tool` on the entry call, and the call after the tool result carries the full set
again. So the forced tool is guaranteed without permanently hiding the rest — the
limitation is that the model cannot choose a different tool *on the entry call*, for
example to fetch detail before submitting. We removed `forced_tools` from production
and put the instruction in the prompt instead, which also avoids the extra narrowing.
**Finding:** §2 (documented, not a defect).

---

## 4. Structured output (`output_type`)

Probe P09 builds `Agent(output_type=TriageSummary)` against a mock provider and
searches every message for the schema field names: absent. The model must guess the
JSON shape, so first-attempt validation usually fails (also true for #853).

A second failure mode appears when the model does return JSON: the console channel
prefixes the final text with `default: `, so validation reports
`Invalid JSON … input_value='default: {...}'` (upstream #567). The duplicate
auditor reproduced this; `agents.parse_structured_reply` strips the prefix and any
`task_update` key.

**Consequences for the design:** every decision-bearing result travels through a
tool whose arguments are Pydantic models (`submit_triage`,
`submit_release_notes`), so validation happens at the tool boundary and the SQLite
store — not the final text — is the source of truth. `output_type` remains in the
code path for the duplicate auditor as an experiment and is documented as unusable
on this version.

---

## 5. Sessions

- **Stable session:** `issue-radar:<owner>-<repo>:triage`; later batches use
  `issue-radar-b<n>-<run>` so a long batch never drags the whole history.
- **Isolation works:** a second `Agent` with a fresh id cannot see the first one's
  messages (`session_history_available=false` on a new id).
- **Bug (P03, fixed in 0.1.25):** a turn rejected for a missing `default_channel`
  persisted a session row bound to `channel=''`. After fixing the config, the same
  `session_id` raised `ValueError: Session '…' belongs to channel '', not 'console'`.
  The operator had to invent a new id — losing exactly the continuity sessions
  promise. On 0.1.25 the same probe passes; the recorded failure on 0.1.22/0.1.24 is
  in `evidence/probes/versions/`.

Reproduce: `probes/run_probes.py --only P03`.

---

## 6. Memory

Two layers were exercised:

1. **Runtime memory.** With `memory_enabled=true`, every turn runs a fact-extraction
   call (`submit_output` + `UserMessageCandidateItem` schema) and stores a capture
   bundle. The capsule injected into later turns is capped at
   `memory_envelope_limit_chars=1600` and truncation is silent in the prompt.
2. **Project memory.** `Store` (SQLite) keys every decision by
   `(repo, issue, issue.updated_at)`, so a re-run is incremental and the report can
   diff against the previous run. This is the memory that matters for the product:
   it survives session loss and a provider change.

`issue-radar status` is the audit surface; `tests/test_store.py` covers revision
re-keying (`new_revision_makes_issue_pending_again`).

---

## 7. Action policy and approvals

Triage separates deciding from writing. `submit_triage` (rule `auto`) stores the
decision and stages `label`, `reply_draft` and `send_reply` proposals with status
`staged`. Only the three gated write tools apply them:

| Tool | Declaration | Config rule | Writes |
|---|---|---|---|
| `apply_label` | `min_scope="WRITE_SAFE"`, `dangerous=True`, `idempotent=False` | `ask` | label plan row |
| `write_reply_draft` | `min_scope="WRITE_SAFE"`, `idempotent=False` | `ask` | `artifacts/replies/<proposal>.md` |
| `send_reply` | `min_scope="WRITE_SAFE"`, `idempotent=False` | `ask` | `artifacts/outbox/<proposal>.md` |

Measured on 0.1.27 with a scripted mock model through the shipped
`config/agents.json` (`tests/test_approval_gate.py`, `scripts/demo_gate.py`):

- **deny** — `approval_callback` returns False. OpenMinion answers *"Confirmation
  denied. The action was not run."*; the handler never runs; the proposal is recorded
  `denied` with an approval event.
- **allow_once** — callback returns True. OpenMinion creates a one-time grant
  (`max_uses=1`) and runs the handler once; the proposal becomes `applied`. A second
  gated call is a new question and asks again (measured: first `apply_label` applied,
  second `apply_label` denied).
- **no callback** — the turn reports `Policy confirmation required. … Risk:
  destructive … Reason: CONFIG_RULE_ASK … Choices: allow_once`; nothing is applied.
- `propose_label` (with `--apply`) only stages a label proposal (rule `auto`);
  applying it still needs `apply_label` + approval.
- **Handler check (defence in depth):** each gated handler looks up the proposal's
  recorded approval event and refuses unless it is an `allow_once` answer for that
  tool (`tests/test_approval_gate.py::test_handlers_refuse_a_staged_proposal_without_an_allow_once_approval`).
  A direct call that bypasses the runtime cannot apply a staged proposal.

Note: `approval_callback` is not invoked for tools whose policy resolves to `auto`
(`submit_triage`, `submit_release_notes`); this is correct but worth documenting,
since a builder may expect the callback to be a universal audit hook. The approval
trail lives in the `approvals` table and appears in the report, the JSON artifacts
and the dashboard.

---

## 8. Delegation (`subagent`, `Handoff`)

`agents.duplicate_auditor` creates a child agent with isolated context, its own
instructions, and a timeout. The parent lends its runtime. Live evidence:
`issue-radar audit-duplicate 922 918` → `{"same_problem": false, "canonical": 922,
"reason": "...", "confidence": 0.99}` (`evidence/live/runD.log`).

`Handoff` was implemented during development and removed from the default path:
upstream #774 shows the peer's `target.run(message)` carries no timeout or approval
callback, so a handoff cannot be bounded by the peer's settings.

Known upstream issue #774: `build_delegate_tool` calls `target.run(message)` with no
timeout or approval callback, so a peer handoff cannot be bounded by the peer's own
settings. We keep handoffs off the default path for that reason and use
`subagent(timeout_seconds=…)` instead, which does honour the timeout.

**Evidence:** `issue-radar audit-duplicate <a> <b>` writes the typed verdict; the
call is recorded in `evidence/live/…-audit.json` (see `evidence/`).

---

## 9. Cortensor Portal and Gemma4

Not tested: Portal access is coordinated with the hackathon team and was not
available to this builder, and the task says uncoordinated participants are not
penalised. Both provider presets are included
(`config/agents.cortensor.example.json`) so the integration is a two-line change for
someone with a key:

```bash
export CORTENSOR_API_KEY=...
issue-radar --config config/agents.cortensor.example.json triage --limit 8
```

We did verify that `api.cortensor.app/v1/models` rejects an unauthenticated request
with `invalid_api_key` (expected) and that the OpenMinion preset resolves to the
`openai` adapter with a 480 s timeout.

---

## 10. Diagnostics

Probe P01 calls `runtime_posture()`, `capability_report()` and
`tool_inventory_report()` on a fresh runtime — all return without a model call.
This is what makes the probe suite cheap and is the basis for the run summary in
`artifacts/*.json`. The payload shapes are undocumented; we pin the keys we use in
probe evidence.

---

## 11. Config and profiles

- A profile needs `default_channel` on 0.1.22 and 0.1.24 (P02, #874); 0.1.25 falls
  back to `console`. Our config sets it explicitly so it behaves the same everywhere.
- Action-policy rules match the exact tool name; `"record_triage"` vs
  `"record-triage"` silently fails open to "ask" (covered by tests).
- `runtime.log_level=WARNING` is necessary for readable CLI output; the default
  INFO stream includes a memory-migration log line per table on first run.

---

## 12. Provider failures

- 402 (free-tier rate limit) and 413 (16k-char prompt cap) both arrive as
  `ProviderError` with the upstream sentence in `message` and `code=PROVIDER_ERROR`.
  Nothing distinguishes "retry in 32 s" from "shrink the request".
- Measured request sizes with the same prompt: 7 tools → 25,303 chars; 3 → 15,218;
  2 → 14,665; 1 → 13,054. The runtime duplicates every tool schema into the system
  prompt, so tool count is paid for twice.
- The cap also applies to the *post-tool* call: a two-issue batch (≈15k) plus the
  assistant tool-call message crosses 16k, so even two issues fail after the tool
  result. One issue per turn is the free-tier ceiling; the workflow degrades
  honestly ("post-turn self-check skipped … all decisions were already stored").
- Mitigation in this project: one tool, inline evidence, and a 120-line
  OpenAI-compatible proxy that serialises calls and caches identical requests
  (`tools/pollinations_proxy.py`). Any OpenAI-compatible provider can replace it.

---

## Reproduction index

| Evidence | Path |
|---|---|
| Probe results (JSON + Markdown), current pin | `evidence/probes/probes.json`, `probes.md` |
| Probe results per release, with the version each ran on | `evidence/probes/versions/{0.1.22,0.1.24,0.1.25,0.1.26,0.1.27}/` |
| Approval-gate turns (real Agent.run, scripted mock model) | `tests/test_approval_gate.py`, `scripts/demo_gate.py` |
| Single-file dashboard built from the store | `docs/index.html` |
| Raw request/response for the live run | `evidence/requests/` |
| Provider call log (status, latency, sizes) | `evidence/provider-calls.jsonl` |
| Run report + decisions | `artifacts/triage-*.md`, `.json` |
| Unit tests | `tests/` (38 tests, no model) |
| The 2026-12-03 measurements behind the re-scoped findings | `evidence/review/measure_variants.py` |
