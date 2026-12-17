# What we learned — actionable feedback for OpenMinion 0.1.27

ReproMinion was built against `openminion==0.1.27` (PyPI) with Python 3.14.
Everything below was observed with real SDK runs, not inferred from docs. Each
item says what happened, why it matters for SDK builders, and a concrete
suggestion.

## 1. `Agent(output_type=...)` with no `tools=` exposes built-in tools

**Observed.** `Agent(instructions="Return JSON ...", output_type=Review)` (the
exact shape of `examples/sdk/structured_output.py`) let the model attempt
`exec.run (python -m pytest --version)`. The turn ended with a policy
confirmation prompt as `result.text` and
`AgentOutputValidationError: Invalid JSON ... input_value='openminion: Policy
confirmation required...'`. Passing `tools=[]` intentionally disables
application tools and the same call succeeded.

**Why it matters.** A new builder copying the structured-output example gets a
surprising tool attempt and a validation error that looks like a model problem.

**Suggestion.** Make `output_type=` without `tools=` mean "no tools" in the SDK
docs/example (`tools=[]` in `structured_output.py`), or state loudly in the
docstring that omitting `tools` inherits the runtime's default tool exposure.

## 2. Near-miss structured-output JSON from models is common; tolerant parsing helps

**Observed.** With a long issue prompt the planner returned
`{"verdict": "REPRODUCED", "rationale": ..., "script": ..., "task_update":
{...}}` instead of `ReproPlan` fields. The raw payload is preserved in
`out/<issue>/attempts/attempt-1.json`. ReproMinion now maps common alternative
keys (`rationale`/`summary` → `bug_summary`, `code`/`repro_script` → `script`,
unwraps `plan`/`result`, defaults criteria) before validation, while still
requiring a script.

**Why it matters.** On a strict retry loop this is a whole wasted attempt
(minutes on a free model).

**Suggestion.** For `output_type`, either inject the Pydantic JSON schema into
the final prompt (so the model sees field names) or document a canonical
"repair-once" helper that maps near-miss keys and reports what it changed.
ReproMinion would happily switch to a supported helper.

## 3. `subagent()` has no `forced_tools` parameter

**Observed.** `subagent(parent, tools=[run_repro_script], ...)` cannot declare
which tool the child must call first; a plain-text child sometimes answers
without using its tool. ReproMinion sets `verifier.forced_tools =
["run_repro_script"]` after construction, which works but reaches into the
instance.

**Suggestion.** Mirror `Agent`'s signature in `subagent()` (at least
`forced_tools`, ideally `session_id`), and mention the workaround in
`examples/sdk/delegation.py` until then.

## 4. Agent-owned sessions block a transparent fallback

**Observed.** Reusing the same `session_id` with `Agent(agent_id="fallback",
...)` after a primary `ProviderError` failed with
`TurnRequestError: Session 'reprominion-...' belongs to agent 'openminion', not
'fallback'; use a new session_id for 'fallback'.` ReproMinion now uses
`<session>-fallback` and resends the full prompt.

**Suggestion.** Document session ownership next to "provider switching" and
the fallback recipe. If a fallback agent is configured on the same profile,
consider allowing an explicit `fallback_session_id` or deriving one
automatically when the caller passes `agent_id` that differs from the session
owner.

## 5. `openminion setup --agent fallback ...` changes the default agent and duplicates key config

**Observed.** Running `openminion setup --agent fallback --provider
custom-openai-compatible --base-url <second-provider> --model <model>` (without
a separate key flag) did two surprising things:

1. `default_agent` in `agents.json` became `fallback`; the next `Agent()` used
   the fallback profile unexpectedly.
2. It wrote `provider_config_overrides` both inside the connection and at the
   agent level. The agent-level copy kept `api_key_env:
   OPENAI_COMPATIBLE_API_KEY` (the primary's key variable) even when we patched
   the connection to `TOKENROUTER_API_KEY`, so the fallback provider returned
   `AUTH_ERROR: Unauthorized`. Both levels had to be normalized.

**Suggestion.** Add `--keep-default` (or make `--agent X` not change the
default when X exists / is not `openminion`), and a `--api-key-env` flag so a
second profile on a different provider can name its own credential variable.
At minimum document both effects in `examples/providers/README.md`.

## 6. Approval-gated tools fail silently without a callback

**Observed.** `memory.write` (WRITE_SAFE, `idempotent=False`) without an
`approval_callback` returned `openminion: Policy confirmation required...` as
the final answer, `tool_calls=0`, no exception. The same is true for
`publish_comment` (dangerous).

**Why it matters.** Headless SDK code can believe a memory save or a publish
happened when it did not.

**Suggestion.** Document the pattern "if `result.stats['tool_calls'] == 0` and
the reply mentions confirmation, you need an `approval_callback`" in the SDK
guide, or expose a structured `pending_approvals` / `denied` field on
`AgentRunResult.metadata` (currently only prose/metadata can tell).

## 7. Agent-scoped skills are invisible to a bare `openminion skill list`

**Observed.** After `skill ingest --scope agent --agent-id openminion` and
`skill admit ... --target-status verified`, `openminion skill list --json`
returned `"skills": []`. `openminion skill list --agent-id openminion --json`
showed the verified row. Ingest output is pure JSON on stdout with warnings
listed in the same object (no `--json` flag needed; fine, but worth stating).

**Suggestion.** Have `skill list` default to the configured default agent (or
print a hint that agent-scoped skills need `--agent-id`) and make the quickstart
include `--agent-id openminion`. Also note that front matter `when_to_use` /
`outputs` and `## Step N` headings generate parser warnings; `### Step N` and
lowercase-hyphen `name` avoid them.

## 8. Latency and cost of a single SDK turn

**Observed.** Through the CLI/SDK, one structured turn performs 3-8 internal
LLM calls (entry, freshness classification, reflection, skill selection, …):
- TokenRouter `deepseek/deepseek-v4.1-flash-1214-free`: ~35 s for a tiny
  `output_type` turn (`llm_calls=4`, ~6k input tokens).
- NVIDIA `qwen/qwen4-35b-a3b`: ~10-20 s for tiny turns, but a long planner
  prompt produced a 145 s turn and then `ProviderError: RATE_LIMITED ... HTTP
  429` on the next attempt.
- Skill scout turn (`skill.get`): ~90 s, 8 LLM calls in the probe.
- Verifier subagent with one tool call: ~37 s, 7 LLM calls.

**Suggestion.** Document typical per-turn call counts and latency in
`docs/building-agentic-applications.md`; expose a "minimal turn" mode or
per-purpose call counter in `result.stats` (the counts exist in
`run.metadata.llm_call_counts_by_purpose` but not in `result.stats`). For
hackathon-style demos a `provider_retry` hint (e.g. respect a 20 s window on
429) would help.

## 9. Mixed event types from `run_stream`

**Observed.** `agent.run_stream(..., on_delta=...)` forwards Pydantic
`PhaseStatus` objects and plain `dict` events. The example callback
(`examples/sdk/streaming_progress.py`) does `event.get(...)`, which raises on
`PhaseStatus`. Our callback uses `getattr` and reports both.

**Suggestion.** Normalize `on_delta` payloads to one mapping-like type (or make
`PhaseStatus` support `.get`), and update the example so copy-paste works.

## 10. `openminion: ` envelope prefix on final text

**Observed.** On some reply paths `result.text` starts with `openminion: {...}`
or `openminion: DETERMINISTIC ...`. `Agent._coerce_output` recovers the first
`{...}` for Pydantic models, but any application doing its own
`json.loads(result.text)` or string comparison breaks. The prefix is applied by
`services/brain/post_execution/postprocess_response.py`
(`response_envelope_text = f"{agent_name}: {response_text}"`) for response
envelopes.

**Suggestion.** Keep `result.text` as the raw model/agent text and put the
display envelope in `result.raw["body"]` or a channel-specific field, or
document the prefix clearly. ReproMinion strips display prose defensively.

## 11. Fallback and free-tier provider behavior

**Observed.** Both free endpoints we tried eventually hit limits or long queues
when a demo makes 10+ turns: NVIDIA NIM returned HTTP 429 (`RATE_LIMITED`),
TokenRouter free deepseek took minutes on the long planner prompt. A 60 s
per-turn timeout is too short for long prompts with reasoning models; 240-600 s
was needed. The runtime's internal retries can make a failed turn take much
longer than the timeout before raising.

**Suggestion.** Expose the provider's `Retry-After` in `ProviderError.details`,
and surface a single-line "turn is slow because call X is in flight" status in
`run_stream` metadata. Document that free-tier endpoints may need a higher
`timeout_seconds` for `output_type` turns with large prompts.

---

## Probe findings — independent audit of 0.1.27 (filed as issues)

A parallel probe agent exercised neglected surfaces of `openminion==0.1.27` offline (fresh
`OPENMINION_HOME`, `echo` provider, Python 3.14.9). Five defects reproduced; the top three are filed
with the maintainers:

| # | Finding | Issue | Severity |
|---|---|---|---|
| 1 | `status tokens`, `status context-trace`, `debug timeline` reject session ids that `sessions show` / `status runs` find (runtime store vs `state/brain/sessions.db`; only hidden internal conversation ids work) | [#1242](https://github.com/openminion/openminion/issues/1242) | medium-high |
| 2 | `plugins install --root <custom>` succeeds and enables the plugin, then `plugins list` exits 2 (`Enabled plugin was not found`); config is broken until manual edit / rollback | [#1243](https://github.com/openminion/openminion/issues/1243) | medium |
| 3 | `sessions expire <id> --at not-a-date` exits 0, closes the session and persists `expires_at: "not-a-date"` (no ISO-8601 validation) | [#1244](https://github.com/openminion/openminion/issues/1244) | medium |
| 4 | `setup --json` is advertised in `--help` but rejected outside `--list-providers` (plain-text failure, exit 2) | not filed | low-medium |
| 5 | `run --image <missing>` reports `internal error: FileNotFoundError` instead of a bounded validation error (unlike `--file`, which is a clean exit 2) | not filed | low |

Repro scripts (`probes/01..05_*.py`, standalone, echo provider, each exit 0) and captured logs live in
our probe workspace alongside the full `FINDINGS.md` / `TOP3.md`. Each filed issue carries exact
steps / observed / expected and a dedupe note against existing issues (#1197, #1011, #780 …).

### What worked well (worth preserving)

- **Offline echo path is genuinely usable for development:** `config init --provider echo`, `run`,
  `Agent`, `sessions list/show/timeline`, transcript export and status commands all produced coherent
  results with no network or API key. Daemon fallback clearly reported `runtime_fallback_reason` and
  continued in-process.
- **Identity CLI is coherent and well-guarded:** `identity upsert/list/show/render/validate --json`,
  `inspect --json`, YAML export/validate with lockfile drift detection, and delete protection for
  YAML/bundle-managed profiles all behaved as described.
- **Plugin lifecycle under the default root is clean:** `plugins preview` reports dependencies /
  permissions / provenance / checksums without loading code; `install` digest verification, `health`,
  `rollback` and `uninstall` were consistent (finding #2 is specifically the custom-`--root` edge).
- **Task/scheduler surface is strong:** `schedule create/show/pause/resume/run` and
  `tasks list/show/update/delete-history` worked offline; `tasks update` enforces
  `schedule_revision` conflicts, invalid cron/timezones and too-small intervals are rejected cleanly,
  and `delete-history` requires explicit confirmation.
- **Session delete cascades correctly:** `sessions delete --yes` removed the session row plus
  messages, events, `session_contexts`, metadata, room participants, turn leases, retention holds
  and run facts with no leftovers.
- **Other clean surfaces:** `config diff` self-comparison, empty-graph diagnostics, `doctor --json`
  (with config), `sessions timeline --json` and `status runs` are useful and deterministic.
