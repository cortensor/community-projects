# What we learned

Actionable feedback from building **Issue Radar**, a two-tool maintainer agent, on
OpenMinion `0.1.22` (2026-12-02), re-checked on `0.1.24`, on **`0.1.25`
(2026-12-03)**, `0.1.26` (2026-12-13) and **`0.1.27` (2026-12-19)**. Every item has a reproduction we ran ourselves and an evidence file.
Items marked **new** were not in the upstream issue tracker when we checked; known ones
are cross-referenced.

**Status on 0.1.27:** two of the findings below were fixed upstream between 0.1.24 and
0.1.25 — §3 (missing `default_channel` refused the turn) by
[PR #864](https://github.com/openminion/openminion/pull/864), which also cured §4 (the
poisoned session), because the turn no longer fails before the session is bound.
Both probes now pass on 0.1.25, 0.1.26 and 0.1.27. The remaining
findings still reproduce on all three; the per-release verdicts are in
`evidence/probes/versions/`. 0.1.27 is a small adaptive-recovery/typing release and
changed none of the ten probe verdicts.

Environment: Python 3.12, OpenAI-compatible provider (Pollinations free tier) behind a
45 s throttle proxy, Linux x86_64. Every probe was re-run on `0.1.24`, `0.1.25`,
`0.1.26` and `0.1.27` (2026-12-19); the fixes suggested below are still absent from those releases
except where noted.

---

## The ledger: every finding in one table

Everything we would say to the maintainers, in the order we would say it. "Cost" is what
the behaviour costs a builder, measured where we could measure it; each row points at the
section that carries the reproduction.

| # | Finding | What it costs a builder | Upstream | Evidence here | Suggested fix |
|---|---|---|---|---|---|
| 1 | An imperfect *optional* `task_update` throws away a correct tool call (§1) | A correct-looking call silently never runs, and the caller sees a canned sentence; only a store reconciliation reveals it | known #719, reproduced on 0.1.22–0.1.27 | P10, three variants, per release | apply the tool first, then the task update |
| 2 | The `task_update` contract is stated three ways, and a tool that declares it is refused before any model call (§1) | One undiscoverable refusal path, and no way to make the contract explicit in the tool signature | new (measured) | P07, three facets | one description of the key, and a schema that shows it |
| 3 | `output_type` validates output the model was never shown (§5) | First attempt fails *after* the tool work is paid for; with the console channel the agent-id prefix also breaks the JSON | known #853 / #567 | P09, whole serialised request searched | send the schema, or a compact field list |
| 4 | Two `@tool` functions may share one name in one Agent (§9) | One silently shadows the other; the wrong function answers | known #918 | P04 | fail at `Agent.__init__` and name both |
| 5 | `forced_tools` accepts a name that was never registered (§9) | The mistake surfaces at run time, mid-turn | rough, measured | P05 | validate against the run-scoped registry |
| 6 | `forced_tools` narrows the *entry* request to the forced tool (§2) | The model cannot fetch detail before submitting on that first call | rough, measured | P08, exact `tools` array per call | document it, or force with the provider's `tool_choice` |
| 7 | A missing `default_channel` failed the turn even in `warn` mode, and poisoned the session id (§3, §4) | A copy-paste quickstart config could not run, then the session id had to be abandoned | **fixed in 0.1.25** (PR #864) | P02, P03 | — (kept as a regression check) |
| 8 | A one-tool turn costs six model calls (§8) | On a 45 s-per-call tier that is a 4.5-minute turn for one triage decision | measured, no upstream issue | `AgentRunResult.stats` | a `lean` profile that skips freshness/judge/reflect |
| 9 | Tool schemas are paid for twice (§7) | ~1.5k characters per tool before any content: 13,054 (1 tool) → 25,303 (7 tools) | measured | request sizes on one prompt | prefer the native `tools` array for OpenAI-compatible providers |
| 10 | Provider limits arrive as one opaque `ProviderError` (§6) | "retry in 32 s" and "shrink the prompt" look identical; the 413 also hits the post-tool call | measured | request/response dumps | map 402/429 and 413 to distinct codes with the limit |
| 11 | The runtime memory capsule truncates at 1,600 characters, silently (§6, §9) | Context disappears with no signal in the prompt or the run record | measured | request metadata | expose the cap and log truncation |
| 12 | Diagnostics payloads are undocumented and their keys move between releases (§10) | Anything pinned to them breaks quietly; we diff ours in CI | measured | P01 (`posture_keys=9 capabilities=7 tools=106` on 0.1.26 and 0.1.27) | publish the schemas |
| 13 | `Handoff` runs the peer without a timeout or approval callback (§8) | A delegated run cannot be bounded, so we keep delegation on `subagent()` | known #774 | `docs/BUILDING_BLOCKS_TESTED.md` §8 | pass the caller's limits through |
| 14 | `approval_callback` is only reached for `REQUIRE_CONFIRMATION` decisions — an `auto` rule skips it, so it is not a universal audit hook (§10) | A builder that wires the callback as its audit log sees only the gated calls; auto tools leave no callback event | measured on 0.1.27 | `tests/test_approval_gate.py` | document it, or emit a decision event for auto-allowed tools too |
| 15 | With `action_policy.mode: "auto"` (→ `enforce_safe`) every non-READ tool needs confirmation unless an exact-tool `auto` rule matches; the reason code is `ENFORCE_SAFE_CONFIRM`, not `DEFAULT_CONFIRM` (§10) | A quickstart config with one tool but no `auto` rule pauses on the first call with “Policy confirmation required” | measured on 0.1.27 | `scripts/demo_gate.py` | document the `auto` → `enforce_safe` mapping next to `mode` |

Version note: the reference Patch for #1 lives in `docs/PATCH_PROPOSAL.md`, including the
correction of our own first draft — the runtime repairs a *valid* `task_update` before
dispatch, so the defect is the discarded-call path, not the key itself.

---

## 1. An imperfect optional `task_update` throws away a correct tool call (known #719, still present)

**What happens.** On the first turn of a session `task_update` is optional in the tool
schema, and the system message invites the model to include it. When the model
volunteers one that the entry validator dislikes — `operation: start` without a
resolved `objective`, or a `user_quote` that does not match the latest user message —
the runtime validates it **before** the tool runs and answers instead:

> I could not safely update the task conditions. Please restate the current task and its required conditions.

The tool call is discarded. The model has no way to know which quote the validator
wants, so a correct-looking call disappears and the caller only sees the canned
sentence (probe P10).

**Evidence (measured, three variants of the same turn on 0.1.22, 0.1.24 and 0.1.25).**

| `task_update` in the call | Tool ran? |
|---|---|
| omitted | yes |
| valid (`objective` + matching `user_quote` + conditions) | yes |
| `start` with no `objective`, or a mismatched quote | **no** — canned answer, call dropped |

**Why it matters.** The failure is indistinguishable from a model that ignored the
tool, and it only appears on runs where the model volunteers a partial patch. Our
report records a fallback decision when a call is lost, so the damage is visible, but
the cause is not.

**Suggested fix.** Run the tool, then apply the task update; or downgrade a bad
*optional* update to a warning and let the call through. Upstream #719 proposes the
same shape for the first-turn case.

**Related contract confusion (P07, rough, not a defect).** The same key is described
three ways: the entry instruction asks for it, `@tool`'s `extra="forbid"` args model
excludes it, and a tool that *declares* it is refused before any model call
(*“The selected tool uses the reserved entry argument task_update”*). We measured a
real turn with a valid `task_update` and the tool ran — the runtime repairs the
payload before dispatch — so the cost is diagnoseability, not a lost call. One place
that describes the key, and a schema that shows it, would remove the whole trap. The
`reserved entry argument` refusal is the part we would most like documented: it is
undiscoverable and it fails the entire turn, not the one tool.

**Workaround used here.** Two layers: the prompt tells the model not to send
`task_update` at all (omitting it is valid), and `sdk_tools.permissive_tool` strips it
before validation if it appears anyway — defence in depth, since the runtime also
repairs the payload. The batch itself is one `submit_triage(decisions=[...])` call, and
the workflow treats the tool result — not the model text — as the source of truth, so
a discarded call is visible as a fallback in the report.

## 2. `forced_tools` narrows the entry request, then restores the toolset (rough edge)

**What happens.** `forced_tools=["alpha_tool"]` sends an entry request whose `tools`
array contains **only** `alpha_tool`; the other registered tools are absent from that
call. The call *after* the tool result carries the full set again, so a model can still
look things up — but it cannot choose a different tool on the entry call, for example
to fetch detail before submitting. That narrowness is not documented next to
"guarantees the first call is a tool".

**Evidence.** Probe P08, one full turn against a mock provider:

```
tools per call: [['alpha_tool'], ['submit_output'], ['submit_output'],
                 ['alpha_tool', 'beta_tool'], ['alpha_tool', 'beta_tool'],
                 ['submit_output'], ['submit_output']]
```

**Suggested fix.** Document the narrowing, or keep the full toolset and force the first
call with the provider's `tool_choice`. A warning when `forced_tools` is a strict
subset of `tools` would name the trade-off at construction time.

---
## 3. A missing `default_channel` fails the turn even in `warn` mode (known #874 — **fixed in 0.1.25**)

`Agent.run()` with a config whose profile has no `default_channel` raises
`RuntimeError: inbound authenticity denied (reason=invalid_channel, mode=warn)`
**before** any model call on 0.1.22 and 0.1.24. The mode says warn; the code denies.
The Python SDK quickstart does not mention `default_channel`, so a copy-paste config
could not run.

**Evidence.** Probe P02, recorded for 0.1.22 and 0.1.24 in
`evidence/probes/versions/`. **Fixed upstream** in 0.1.25 (PR #864): the profile now
falls back to `console` and the same probe passes.

---

## 4. A rejected turn poisons the session id for later reuse (**new** — fixed in 0.1.25)

**What happens.** After the failure in #3, the session row is already persisted
with `channel=''`. Fixing the config and reusing the same `session_id` raises:

> `ValueError: Session 'poisoned-session' belongs to channel '', not 'console'`

The operator must invent a new session id, silently losing the continuity that
sessions exist to provide.

**Evidence.** Probe P03 (`evidence/probes/probes.json`). **Fix:** resolve the
channel before persisting the session, or allow an explicit channel migration when
the stored channel is empty. On 0.1.25 the turn no longer fails before the session is
bound, so the probe passes there.

---

## 5. `output_type` is enforced but never described to the model (known #853)

`Agent(output_type=TriageSummary)` validates the final text, but neither the
request nor the system prompt contains the schema (probe P09: the field names do
not appear in any message, measured on the whole serialised request — messages,
`tools` and provider fields — not only the text of one message). The model has to
guess the JSON shape, so a first attempt can fail `AgentOutputValidationError` —
and the exception arrives *after* the tool work is done. We did not measure how
often: in our runs the auditor hit it once and the triage tool path avoided it by
validating at the tool boundary instead, so this is an avoidable risk rather than
a failure rate.

There is a second failure mode once the model *does* answer with JSON: the console
channel prefixes the final text with `<agent-id>: ` (known #567), so
`AgentOutputValidationError` reports `Invalid JSON … input_value='default: {...}'`.
The duplicate auditor hit exactly this (`evidence/requests/req-00*.resp.json`).

**Fix:** append the model's JSON schema (or a compact field list) to the request,
set `response_format={"type": "json_schema"}` where supported, and strip the agent
prefix before parsing. **Workaround here:** the product delivers typed data through
a tool whose arguments are Pydantic models (validated at the tool boundary) and
parses free-text verdicts with `agents.parse_structured_reply`, which strips the
prefix and any `task_update` key.

---

## 6. Provider limits are surfaced as opaque `ProviderError` with no backoff (**improvement**)

A free-tier 402 ("1 reply / 45 s") and a 413 ("16,000 characters") both arrive as
`ProviderError` with the whole upstream sentence in `message` and no retry hint.
For a builder on a free tier the difference between "retry in 32 s" and "shrink
the prompt" matters, but `code` is `PROVIDER_ERROR` in both cases.

**Suggested fix:** map HTTP 429/402 to `RATE_LIMITED` with `details.retry_after`,
map 413 to `CONTEXT_TOO_LARGE` with the limit, and document that
`provider_retry_max_attempts` does not retry either. **What we built:** a 120-line
OpenAI-compatible proxy (`tools/pollinations_proxy.py`) that serialises calls,
caches identical requests, and logs every upstream call — enough to make a real
run reproducible on a free tier.

---

## 7. The tool schema is paid for twice

The runtime copies every tool schema into the system prompt (`[TOOL SCHEMAS]`)
**and** sends the native `tools` array. Measured on the same prompt:

| tools in Agent | request size (chars) |
|---|---|
| 7 | 25,303 |
| 3 | 15,218 |
| 2 | 14,665 |
| 1 | 13,054 |

On the free tier we used (16,000 characters, counting messages **and** tools) the
request that failed was the four-tool triage payload; the three-tool measurement
of 15,218 characters is under the cap, so the line that crossed it was a later
request, not the schema block alone. What the table establishes is the slope, not
a hard ceiling: each tool adds about 1.5k characters before any content. **Fix:**
for OpenAI-compatible providers, prefer the native `tools` array and skip the
duplicated text block (or make it opt-in).

---

## 8. A trivial one-tool turn costs six model calls

`Agent.run("…", forced_tools=[…])` on 0.1.22 reports `llm_calls=6` for one tool
call: entry, act, a freshness classifier, a closure judge, a reflect pass, and a
fact-extraction call (`run stats`: `{"llm_calls": 6, "tool_calls": 1,
"input_tokens": 12092}`). On a 45 s-per-call free tier that is a 4.5-minute turn.

This is the difference between an interactive assistant and a batch agent. A
`lean` profile (skip freshness/judge/reflect when `output_type` is set and all
tools are deterministic) would remove three of those six calls — half — without
changing correctness. We have not measured the token or dollar effect of that
change; the call count is the evidence, and the cost figure is a hypothesis.

---

## 9. Smaller findings

| Finding | Evidence | Suggested fix |
|---|---|---|
| The `reserved entry argument` guard is undiscoverable and refuses the whole turn when a tool declares `task_update` | P07 facet 3 | drop the property from the generated schema and warn, instead of refusing the request |
| Two different `@tool` functions may share one name in a single Agent and silently shadow each other (known #918) | P04 | fail at `Agent.__init__` and list both functions |
| `forced_tools` accepts a name that is not registered (P05) | P05 | validate against the run-scoped registry at construction |
| Nested Pydantic models survive `@tool`, but only through `$defs` | P06 | document the required conversion for GBNF/flat-schema providers |
| The memory capsule is capped at 1,600 characters and truncates quietly | request metadata `memory_envelope_limit_chars=1600` | expose the cap in config and log truncation to the run record |
| `runtime_posture()` / `capability_report()` are useful but undocumented | P01 | publish their schemas; we diff them in CI |

---

## 10. The approval path (`WRITE_SAFE`, ActionPolicy, `approval_callback`)

We wired the human gate for real writes in v1.1.0 and measured the path on 0.1.27.
Facts a builder should know before relying on it:

- **Risk classification comes from the tool declaration.** `@tool(dangerous=True)`
  is classified destructive/irreversible (`Risk: destructive` in the confirmation
  text); `min_scope="WRITE_SAFE"` with `idempotent=False` is a local write with
  unknown reversibility; `idempotent=True` alone does not make a write
  confirmation-free.
- **`mode: "auto"` maps to `enforce_safe`.** In that mode every non-READ tool
  resolves to `REQUIRE_CONFIRMATION` unless an exact-tool rule says `auto`. Our
  shipped config therefore lists `auto` for `submit_triage` / `submit_release_notes`
  and `ask` for the gated writes.
- **The callback is only called for a confirmation.** A tool resolved by an `auto`
  rule never calls `approval_callback`, so it cannot double as a full audit log
  (ledger #14).
- **`allow_once` is a one-time grant.** `approval_callback(name, args, approval_id)`
  returning True creates a grant with `max_uses=1`: the handler runs once, and the
  next gated call asks the callback again (measured with two `apply_label` calls:
  the first applied, the second denied when the operator said no).
- **A deny is clean.** Returning False yields *"Confirmation denied. The action was
  not run."* and the handler never runs; with no callback at all the turn ends with
  *"Policy confirmation required. … Choices: allow_once"* and nothing is applied.
- **The `approval_id` is the tool call id** (`call-1`), which is handy for joining
  the approval trail to the provider request dump.
- **The runtime gate does not protect a handler called directly.** Python can call the
  decorated function without `Agent.run`; a builder who wants defence in depth must
  check the recorded approval in the handler itself. We do: a handler refuses a
  proposal with no recorded `allow_once` answer for that tool.

Reproduce: `PYTHONPATH=src:probes .venv/bin/python scripts/demo_gate.py` (one
scripted model turn, three approval questions, writes the dashboard) or
`.venv/bin/python -m pytest -q tests/test_approval_gate.py`.

---

## What we would change in the SDK if we had one week

1. Make a failed *optional* `task_update` a warning instead of a dropped tool call
   (item 1) — the failure mode is invisible unless the caller reconciles the store.
2. State the `task_update` contract in one place, and let a tool declare (or at least
   see) the key instead of refusing the request (`reserved entry argument`).
3. A `lean` run profile (item 8) and honest provider error codes (item 6).
4. Send the `output_type` schema to the model (item 5) and stop duplicating tool
   schemas in the prompt (item 7).

None of these require architectural change; each is a contained patch with a
reproduction already in `probes/`.
