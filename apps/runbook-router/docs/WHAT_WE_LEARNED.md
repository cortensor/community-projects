# WHAT WE LEARNED — proposals for OpenMinion 0.1.x

Each proposal names the observation, the impact, the design-level change, and the
priority we would give it if we maintained the runtime. Numbers refer to
`docs/FINDINGS.md` and `bench/results/`.

## 1. Make the identity budget observable (priority: high)

**Observed**: instructions are cut at ~621 characters and a literal `...[truncated]`
appears; nothing in the run result reports it (F1, `instruction-cap.json`).
**Impact**: the obvious way to build a retrieval app — put retrieved text in the
agent instructions — silently sends no retrieved text. Our first SDK run sent a
4,286-character capsule and the provider received zero runbook markers.
**Proposal**: `AgentRunResult.metadata.identity = {original_chars, included_chars,
truncated: bool, budget}`; optionally raise when an explicit budget is exceeded
instead of cutting. Cheap: the renderer already computes the cut point
(`modules/identity/runtime/renderer.py`).

## 2. Return a typed failure from the act loop, not a sentence (priority: high)

**Observed**: with skills selected, `output_type=Answer` raises with
`[act] closure judgment unavailable; turn marked unverified and stopped…` as the
"reply" (F5, 4/5 answerable questions in s3).
**Impact**: an app cannot distinguish "the assistant declined" from "the runtime gave
up", and the text mentions tool side effects that never happened.
**Proposal**: structured outcome (`status: unverified_closure`, `reason`,
`stage`, `skill_ids`, `tool_calls`) on the run result, and keep the typed-output
contract usable for a typed refusal in the same turn.

## 3. Expose a content digest and source path on the skill catalog (priority: medium)

**Observed**: `skill list --json` returns 14 fields and none of them is a file
digest or a source path (F4).
**Impact**: every consumer that quotes a skill needs its own ledger to answer
"has the source changed since ingest?".
**Proposal**: add `content_sha256` and `source_path` (both known at ingest) and a
derived `drift: bool` compared against the file system when it is reachable.

## 4. Report what part of a skill was injected (priority: medium)

**Observed**: capsule truncation is invisible from outside; our probe shows an
8,142-character runbook cut to 6,056 characters with its tail heading and end marker
gone (`bench/results/truncation.json`), and `render_snippet` elsewhere is called with
`max_tokens=200`.
**Impact**: a model can be asked to quote a step that was never sent, and the
citation validator then refuses an answer the model could not have produced
correctly — the failure looks like model error.
**Proposal**: a `skill_selection` event with `{skill_id, version_hash, capsule_bytes,
truncated, sections_included}`; the app can then decide to re-request a section
instead of guessing.

## 5. Say when skill selection fails closed (priority: medium)

**Observed**: selection is "fail-closed" by design; when the selector's reply cannot
be parsed, the turn proceeds with no skill and no signal (our first run:
`run_state: completed`, zero markers in the body).
**Impact**: "no skill was needed" and "the selector failed" are indistinguishable,
which makes routing quality unmeasurable without a capture proxy.
**Proposal**: `skill_selection.reason` (`no_catalog`, `parse_error`, `timeout`,
`empty_result`, `selected`) on the run result; the selection code already carries a
`fail_closed_reason`, it just does not surface.

## 6. Give multi-skill turns a first-class shape (priority: low/medium)

**Observed**: the selector prompt permits up to four skills, while the app's
one-capsule-per-turn budget limits a two-runbook question to coverage 0.5
(F2: route_hit_all 14/14 → 11/14 at k=1).
**Impact**: questions that genuinely need two runbooks pass "on any target" and hide
their missing half.
**Proposal**: expose `coverage` (fraction of selected skills that were cited) from
the runtime's own turn record, so a caller does not have to infer it. The runtime
already knows which skills it injected and which tool/skill runs happened.

## 7. Document the admission CAS in the ingest example (priority: low)

**Observed**: a second ingest of a changed file fails admission with "The active
skill version changed before this admission completed" unless the caller re-reads
the active hash (`tests/test_sdk.py::test_refresh_after_edit_produces_a_new_version`
passes only with `expected_active`).
**Impact**: the documented three-line example (`ingest → admit`) works once and then
fails on every refresh, which is exactly the drift workflow an ops tool needs.
**Proposal**: show `expected_active_version_hash` in the docs example, or have
`skill admit --latest` resolve it under a lock.

## 8. Separate "the quote is real" from "the quote answers it" (priority: medium)

**Observed**: with a live model (`gemini-3.5-flash-lite`, free tier) the validator
never had to reject a fabricated sentence — 0/112 turns — yet two to three answerable
items still failed, because the model cited a real sentence from the right runbook
that does not answer the question (Q06 quotes the numbered steps instead of the
`backoff with jitter` / `cap 5s` sentence). The same prompt at temperature 0 also
disagreed between two passes on one item.
**Impact**: a citation contract guarantees provenance, not relevance. Reporting only
"0 hallucinated citations" would overstate the quality of a retrieval app; the honest
metric pair is *provenance* (deterministic) and *answer containment* (model-side).
**Proposal**: ask for a machine-checkable answer key alongside the citation — e.g. the
answer schema returns `answer_terms[]` that must also appear in the quoted sentence,
so the app can check containment deterministically instead of trusting the model's
step text. Pair it with a repeated-run harness in the docs, since a single pass over a
fixed set is not a model's error rate (F6).
