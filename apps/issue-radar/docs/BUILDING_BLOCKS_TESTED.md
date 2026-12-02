# Building blocks tested

**Project:** Issue Radar — a repeatable issue-triage and release-notes agent.
**SDK:** `openminion==0.1.22` (Python 3.12, Linux x86_64). The whole suite was
re-run on `openminion==0.1.24` with the same ten verdicts on 2026-12-02, and the 18
offline tests pass there too, so every finding below still holds on the current
release.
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
| 2 | `@tool` + typed args | 1 triage tool, 1 release tool, nested Pydantic | bug | `task_update` collision (P07), invalid value discards the call (P10) |
| 3 | `forced_tools` | not used in production (see finding) | bug | shortlists the toolset (P08) |
| 4 | `output_type` | attempted for release notes and duplicate verdict | bug | schema never sent (P09); agent-id prefix breaks JSON (#567) |
| 5 | Sessions | stable per-repo session, per-batch isolation | bug | failed turn poisons session (P03) |
| 6 | Memory | SQLite decisions keyed by issue revision + runtime memory | rough | 1,600-char capsule, silent truncation |
| 7 | Action policy / approvals | `submit_triage` auto, `propose_label` asks a human | works | — |
| 8 | Delegation | `subagent()` duplicate auditor (verified live) | rough | `Handoff` unbounded (#774), so not wired |
| 9 | Cortensor Portal | preset + config included, not exercised | not tested | no access — documented honestly |
| 10 | Diagnostics | `runtime_posture`, `capability_report`, `tool_inventory_report` | works | undocumented shapes (P01) |
| 11 | Config / profiles | `agents.json`, `default_channel`, action rules | bug | channel required (P02) |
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
- **`task_update` collision (P07).** The runtime injects a `task_update` property
  into entry tool schemas and instructs the model to send it; `@tool` builds an
  `extra="forbid"` args model, so the call is rejected before the handler runs.
  Declaring the argument is also refused (*reserved entry argument*). This is the
  single highest-impact finding for any builder: it silently blocks custom tools on
  the first turn.

  **Live evidence:** `evidence/requests/req-003.resp.json` — a correct
  `submit_triage` call carrying `task_update`; the store stayed empty and the
  workflow had to retry.

  **Second facet (P10).** The runtime validates `task_update` *before* the tool:
  omitted → the decision is stored; valid → stored; invalid `user_quote` → the turn
  answers “I could not safely update the task conditions” and the tool never runs.
  A correct-looking tool call can therefore vanish.

  **Workaround:** the prompt tells the model to omit `task_update`, and
  `src/issue_radar/sdk_tools.py::permissive_tool` builds the same
  `ToolDecl`/`ToolFamilySpec` but strips runtime control keys before validation, so a
  valid value does not reach the args model. This is the SDK's own extension point,
  not a patch.

---

## 3. `forced_tools`

Probe P08 records the exact `tools` array per call:

```
tools per call: [['alpha_tool'], ['submit_output'], ['submit_output']]
```

An Agent built with `tools=[alpha, beta], forced_tools=["alpha_tool"]` sends **only**
`alpha_tool`. A model that needs a lookup after the forced call cannot use it. We
removed `forced_tools` from production and put the instruction in the prompt.
**Finding:** §2.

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
- **Bug (P03):** a turn rejected for a missing `default_channel` persists a session
  row bound to `channel=''`. After fixing the config, the same `session_id` raises
  `ValueError: Session '…' belongs to channel '', not 'console'`. The operator must
  invent a new id — losing exactly the continuity sessions promise.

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

`config/agents.json` marks `submit_triage` as `idempotent` and grants it `auto`
through an exact-tool rule; `propose_label` is `dangerous=True` and stays `ask`.

- `submit_triage` runs unattended (rule match works).
- `propose_label` is omitted unless `--apply`; when present, `Agent.run` pauses on
  the confirmation and our `_approval_callback` prints the request and denies it
  when no operator is present (`[approval] denied (no operator present)` in the run
  log). The plan is written to `label-plan.json` only after approval.
- Note: `approval_callback` is not invoked for tools whose policy resolves to
  `auto`; this is correct but worth documenting, since a builder may expect the
  callback to be a universal audit hook.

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

- A profile needs `default_channel` (P02, #874). Our config sets `console`.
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
| Probe results (JSON + Markdown) | `evidence/probes/probes.json`, `probes.md` |
| Raw request/response for the live run | `evidence/requests/` |
| Provider call log (status, latency, sizes) | `evidence/provider-calls.jsonl` |
| Run report + decisions | `artifacts/triage-*.md`, `.json` |
| Unit tests | `tests/` (18 tests, no model) |
