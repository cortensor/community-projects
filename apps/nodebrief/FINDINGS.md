# What We Learned

Four things found while building NodeBrief. Each one was hit by accident and
reproduced, not inferred from reading the source alone.

## 1. The freshness verifier only recognises seven key names

`verify_freshness_answer` rejects an answer when the turn is classed as
time-sensitive and the tool result carries no "dated evidence". Dated evidence
means a dict key in exactly this set: `current_datetime`, `date`, `evidence_date`,
`observed_at`, `published_at`, `query_time`, `retrieved_at`, `utc`.

A tool that returns 200 ISO-8601 timestamps under `ts` and window ids like
`2026-12-12` has no dated evidence by that rule. The user then gets a canned
refusal ("Missing exact-date evidence for an exact-date freshness answer")
instead of the analysis, and with `output_type` set that refusal arrives as
`AgentOutputValidationError`. Adding an `observed_at` key to the same payload
fixes it. Two suggested changes: accept ISO-8601 values under any key, and
document the required key names next to `@tool`.

Reproduce: `python -m nodebrief.demo` with a tool payload that has `ts` but no
`observed_at`.

## 2. A policy prompt can come back as the assistant's answer

Run a turn that reaches a write tool with no `approval_callback`. The runtime
returns its confirmation prompt ("Policy confirmation required. write_brief ...
Reply exactly yes or allow_once ...") as the assistant text. With
`output_type` set, the caller sees `AgentOutputValidationError` with that prompt
as `raw_text`, which reads like a model failure rather than an approval request.
A distinct `ApprovalRequiredError` carrying the tool name and arguments would
make this unambiguous.

## 3. A killed run holds its session for about 40 seconds

Interrupt a run mid-turn and the next turn on the same `session_id` fails with
`RuntimeSessionTurnBusyError: session ... already has an active turn; retry after
38s`. The lease is not released when the process dies. Long-running operators
need a documented way to clear a stale lease, or a shorter default.

## 4. Turn deadlines and multi-tool turns collide

With a slow hosted model, one turn that calls three tools plus a final answer
takes about 100 seconds. `timeout_seconds` applies to the whole turn, so a
deadline tuned for a single call kills a legitimate multi-tool turn, and the
timeout path also logs
`brain.tool_transcript.recovery_failed ... error_type=ProgrammingError`.
Collapsing the tool surface into one `node_report` call halved the wall time.
Two suggestions: document a per-tool-call budget instead of a per-turn one, and
fix the transcript recovery path so a timeout does not also log a programming
error.

## Fixes in this submission

Each fix below is a real patch against OpenMinion 0.1.25, in
`patches/openminion-runtime-fixes.patch`, with regression tests in
`patches/test_nodebrief_runtime_fixes.py` (5 tests, all passing after the patch;
before it, three of them fail at import or assert).

1. Freshness verifier: `_DATED_EVIDENCE_KEYS` gains the timestamp keys tools
   already use (ts, started_at, exported_at, created_at, updated_at, timestamp,
   window_date) and `_contains_dated_evidence` now accepts any ISO-8601 date in
   any string value. Before: a tool returning 200 ISO timestamps under `ts` was
   treated as undated and the answer was replaced by a refusal. After: the same
   payload counts as dated evidence.
2. Approval: new `ApprovalRequiredError` carrying `tool_name`, `tool_args` and
   `approval_id`. The tool runtime raises it when a turn has no approval callback
   and the runtime is in strict mode, which the SDK sets automatically when
   `Agent.run` is called without one. Before: the policy prompt came back as the
   assistant text. After: a typed error the caller can catch.
3. Session lease: leases record the owning pid in the owner string, and
   `acquire` reclaims a lease whose owner process is gone instead of making the
   next turn wait out the TTL. Before: a killed run blocked the session for ~38s.
   After: the next turn starts immediately.
4. Turn deadline: `run_with_idle_timeout` keeps the deadline on silence rather
   than total wall time, so a multi-tool turn that keeps making progress is not
   killed. Before: a legitimate four-tool turn died at the deadline. After: only
   a turn with no progress times out.
