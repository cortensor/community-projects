# FINDINGS — what we measured in OpenMinion 0.1.25

> Environment: `openminion==0.1.25`, Python 3.12, Linux, isolated `OPENMINION_HOME`.
> F1–F5 were measured 2026-12-13 with the deterministic fixture serving every model
> call through the capture proxy; F6 was measured 2026-12-15 with a live free-tier
> model (`gemini-3.5-flash-lite`) through the same proxy.
>
> Every number below is reproducible with the command in the "reproduce" line.
> Numbers that a real model could change are marked **[fixture-dependent]**.

Summary:

| # | Finding | Status | Evidence |
|---|---|---|---|
| F1 | Agent instructions are cut at ~621 characters with a silent marker; a runbook capsule appended after the rules never reaches the provider | **duplicate** of [openminion#811](https://github.com/openminion/openminion/issues/811); our number is a second data point | `bench/results/instruction-cap.json`, `bench/results/sdk-s3/capture.jsonl` |
| F2 | The injected capsule is the unit of context: multi-runbook questions lose their second runbook, and the selector prompt permits four skills while the docs describe one | **original** (no matching issue found 2026-12-13) | `bench/results/fixture-k1/summary.md` |
| F3 | Routing did not degrade 3→20 on this set, but the near-duplicate traps are only safe because the *policy* layer refuses — the router alone returns a plausible wrong runbook | **measurement** (not a bug report) | `bench/results/fixture-k2/summary.md` |
| F4 | `skill list --json` has no content digest or source path; drift cannot be detected from the SDK alone, and `refresh` is a separate step that can be forgotten | **original** (no matching issue found); best small-PR candidate | `tests/test_sdk.py::test_skill_list_has_no_content_hash` |
| F5 | When skills are selected, the turn becomes an act loop; without a satisfying closure the runtime returns `[act] closure judgment unavailable` instead of the typed `output_type` answer, with no field saying the skill path failed | **duplicate** of [openminion#1021](https://github.com/openminion/openminion/issues/1021); our contribution is the trigger condition and rate | `bench/results/sdk-s3/summary.md` |
| F6 | With a live model the pipeline stops being perfect, and the failure is *sentence selection*, not fabrication: 0/112 quoted sentences were invalid, while 2–3 answerable items cited a real sentence that does not answer the question; identical prompts also disagree between runs | **measurement** on a live model (new 2026-12-15) | `bench/results/gemini-k2/summary.md`, `bench/results/gemini-k2-run2/summary.md` |

### Duplicate check (2026-12-13, `gh search issues --repo openminion/openminion`)

| Query | Result |
|---|---|
| `closure judgment` | #1021 (open) — "closure judgment unavailable is returned as result.text instead of a typed run state" — **F5 covered**; #1130, #1119, #1087, #925 are related closure failures |
| `identity budget`, `instructions truncated` | #811 (open) — "Agent(instructions=...) longer than ~860 characters is truncated silently" — **F1 covered** |
| `skill list content hash`, `content_sha256 skill` | none — **F4 open** |
| `Maximum skills to select`, `skill_selection telemetry` | none — **F2 open** |

Consequence for the submission: F1 and F5 should be **cited and measured**, not refiled.
The original contribution is the measurement set (F2/F3 and the four ablations) plus F4 as a
small, testable fix proposal.

---

## F1 — Agent instructions are truncated at ~621 characters (silent)

> **Upstream duplicate.** [openminion#811](https://github.com/openminion/openminion/issues/811)
> (2026-11-19) documents the same mechanism with a ~860-character cap for a different
> purpose. What we add: the cap measured for the default agent purpose in 0.1.25
> (621 characters, 622 fails) and the consequence for a retrieval app — a 4,286-character
> capsule produced zero runbook markers in the request. Cite, do not refile.

**Reproduce**

```bash
python tools/probe_instruction_cap.py
# instructions=621 tail_present=True
# instructions=622 tail_present=False
# → bench/results/instruction-cap.json
```

**Expected**: `Agent(instructions=...)` text reaches the provider, or the run result
reports that it was cut.

**Actual**: the identity block is cut and a literal `...[truncated]` is inserted at
the cut point; nothing in `AgentRunResult.metadata` reports truncation. Measured
boundary: 621 characters keep a unique tail marker, 622 do not.

**Impact**: the natural implementation of a retrieval app — put the runbook capsule
in the agent instructions — silently sends *no runbook at all*. In our first SDK run
the capsule was 4,286 characters; the capture proxy found zero runbook markers in
the request, and the model refused for lack of context while the run was reported
`completed`. The app now sends capsules in the user message
(`ask.build_prompt`) and asserts the marker is present in the captured body.

**Suggested direction**: expose `identity.truncated`, `identity.original_chars` and
`identity.included_chars` on the run metadata (and a `[truncated]` count), or raise
when an explicit `identity_budget` is exceeded instead of dropping text silently.

---

## F2 — The injected skill capsule is the unit of context

**Reproduce**

```bash
runbook-router bench --k 1 --out bench/results/fixture-k1
runbook-router bench --k 2 --out bench/results/fixture-k2
```

| condition | route_hit_all (k=2) | route_hit_all (k=1) | coverage mean |
|---|---|---|---|
| s3 | 5/5 | 5/5 | 1.000 / 1.000 |
| s8 | 11/11 | 10/11 | 0.955 / 0.955 |
| s20 | 14/14 | **11/14** | 0.893 / 0.893 |

**Actual**: with one capsule per turn, the three multi-runbook items (Q12, Q13, Q14)
never see their second runbook; the items still pass because the dataset's rule is
"any target with a valid citation passes", and the shortfall is recorded as
`coverage = 0.5`. The SDK's own selector prompt allows up to four skills
(`Maximum skills to select: 4` in the captured selection request), so "one skill per
turn" is not a runtime constant — but the app's capsule budget is what decides how
much of each skill is actually sent.

**Impact**: an assistant built on "inject the selected skill" answers half of a
two-runbook question and looks correct. `coverage` is the honest metric; a product
has to decide whether 0.5 is acceptable and say so.

---

## F3 — Near-duplicate runbooks: routing is not the safety net

**Reproduce**: `bench/results/fixture-k2/summary.md` (s20 block), items Q11, Q15, Q17.

**Actual**: on s20 the duplicate pair rb-01/rb-09 routes correctly for Q11
(`Settlement did not finish … How do I rerun yesterday?` → rb-09), and the
near-miss refund questions Q15/Q17 are refused by the policy layer, not by an
abstaining router. The router alone returns rb-02 for Q15 (it is the
"too many clients" runbook) — a plausible but wrong route.

**Impact**: "routing accuracy" alone would report success on Q15 while the answer
would have been a procedure for the wrong problem. The refusal layer is what makes
the near-miss safe, and it is visible in the results as `policy refusals 12` and
`silent_wrong 0/26`.

---

## F4 — No content digest in `skill list --json`, so drift is invisible

**Reproduce**

```bash
openminion skill list --json | jq '.skills[0] | keys'
# agent_id, display_name, name, one_liner, repository_root, risk_class, scope,
# short_description, skill_id, status, tags, tools, updated_at, version_hash
pytest -q tests/test_sdk.py::test_skill_list_has_no_content_hash
```

**Actual**: the catalog reports `version_hash` (content-derived) but no
`content_sha256`, no source path and no file mtime. `skill refresh` re-reads the
source and produces a new `version_hash`, but nothing tells an operator that a file
changed since the last ingest.

**Impact**: an app that quotes a runbook cannot answer "is the file I am citing the
file on disk?" from the SDK. `runbook_router.ledger` keeps the missing half
(file sha256 ↔ skill id ↔ version) locally; the ledger table prints drift after an
edit and before a refresh, and that is what the demo scene 6 shows.

**Suggested direction**: add `content_sha256` and `source_path` to
`skill list --json` (both are already known at ingest time); a `drift` boolean per
skill would let every consumer skip the local ledger.

---

## F5 — The skill path returns a narrative, not the typed answer (no failure signal)

> **Upstream duplicate.** [openminion#1021](https://github.com/openminion/openminion/issues/1021)
> (2026-12-07) reports `result.text` carrying the closure message instead of a typed state.
> What we add: it is triggered by the *skill* path (skills selected → act loop → closure
> contract), and it costs 4 of 5 answerable items in the s3 condition. Cite, do not refile.

**Reproduce**

```bash
runbook-router bench --provider sdk --conditions s3 --out bench/results/sdk-s3
# cite_hit 1/5, over_refusal 4/5, p50 1006 ms
```

Captured turn (Q02, `bench/results/sdk-s3/capture.jsonl`): 7 provider calls — entry, skill selection,
act entry, freshness ×2, closure, final entry. The final body is:

```
openminion: [act] closure judgment unavailable; turn marked unverified and stopped.
Inspect the closure judge before retrying; earlier tool side effects may exist.
```

and `Agent(output_type=Answer)` raises `AgentOutputValidationError` carrying that
text. Four of the five answerable questions in s3 ended this way.

**Expected**: either the typed answer, or a typed failure with a reason field
(`skill_selection_failed`, `closure_unavailable`, …).

**Actual**: a narrative string; the only signal is that it cannot be validated. The
run itself is reported as finished, and with `tools` enabled the message warns about
"earlier tool side effects" that never existed.

**Impact**: this is the difference between "the assistant refused" and "the runtime
gave up". The app records `termination_reason` and `backend_error` in the run record
and refuses with that reason instead of showing the narrative as an answer
(`trace.parse_error`), but a builder who trusts `output_type` will show the narrative
to a user as if it were an answer.

**Caveat [fixture-dependent]**: the deterministic fixture does not implement the
closure judgment schema, so 4/5 is an upper bound on the failure rate. A real model
may satisfy the contract; the *shape* of the failure (narrative instead of a typed
answer, no signal) does not depend on the model, and is reproducible with any
provider that answers the closure prompt imperfectly.

**Suggested direction**: put the closure verdict in the run result as structured
fields (`act.closure.status`, `act.closure.reason`, `act.skill_selection.reason`),
and keep `output_type` validation independent of the act loop so a typed refusal can
still be returned.

---

## F6 — A live model fails by quoting the wrong sentence, and not the same way twice

**Reproduce**

```bash
export RR_BASE_URL=https://generativelanguage.googleapis.com/v1beta/openai
export RR_MODEL=gemini-3.5-flash-lite RR_API_KEY=…
runbook-router bench --provider openai --conditions s3,s8,s20 --out bench/results/gemini-k2
runbook-router bench --provider openai --conditions s3,s8,s20 --out bench/results/gemini-k2-run2
```

**Expected**: with the validator in place, a live model either cites a sentence that
answers the question or is refused; the same prompt at temperature 0 gives the same
answer.

**Actual** (two passes, 56 scored turns each, one free-tier Gemini model):

| pass | s3 | s8 | s20 | cite_hit | abstain_ok | hallucinated | silent_wrong | p50 |
|---|---|---|---|---|---|---|---|---|
| 1 | 9/9 | 20/21 | 25/26 | 28/30 | 26/26 | 0/56 | 0/56 | 975–1490 ms |
| 2 | 9/9 | 20/21 | 24/26 | 27/30 | 26/26 | 0/56 | 0/56 | 1242–1586 ms |

Three things are worth the maintainers' time:

1. **The validator, not the model, is what keeps the answer honest.** Not one quoted
   sentence failed validation in 112 turns, and every refusal item was refused with
   the missing subject named. The residual failures are items where a *real* sentence
   from the *right* runbook was cited but does not answer the question — Q06 in both
   passes (heading `Fixes`, quote = the numbered steps, question asks for the
   backoff/jitter fix), Q12 in one pass (both citations went to the first of the two
   runbooks although both were retrieved). A citation contract therefore needs a
   second check — "does the quote contain the answer" — that no deterministic
   validator can do; we report the gap rather than claim it away.
2. **Quote fidelity is a formatting problem before it is a faithfulness problem.**
   The first live answer was refused because the model dropped the backticks around
   `payments_webhook_http_5xx_ratio` while keeping every word. `normalize_text` now
   ignores inline markdown as the scorer already did; words, order and punctuation
   still have to match (`tests/test_cite.py`). Without this, 5/5 on s3 was 0/5.
3. **Temperature 0 is not repeatability.** The same command moved one s20 item
   between passes. A single pass over a fixed set is not a measurement of a model's
   rate; `bench/results/README.md` keeps both passes for that reason.

**Impact**: for a retrieval app the honest claim is narrow — the pipeline routes and
validates deterministically, and the model's residual error is choosing the right
runbook but not always the answering sentence. Publishing one pass would have made
that error look smaller than it is.

---

## Secondary observations (measured, not yet filed)

1. **Ingest alone is not enough.** `skill ingest` leaves a version in
   `admission_state: pending`, `status: draft`; `skill list --json` shows nothing in
   `skills` until `skill admit` runs. `admission.pending` and
   `frontmatter.status_non_authoritative` appear as warnings, and a fresh app that
   only ingests will answer with an empty catalog. (`tests/test_sdk.py::test_ingest_leaves_a_draft_until_admitted`)
2. **`admit` needs `--expected-active-version-hash`**, i.e. a compare-and-swap. A
   second ingest of a changed file fails admission with
   `The active skill version changed before this admission completed` unless the
   caller re-reads the active hash. Our `ingest._admit` retries once with the freshly
   observed hash.
3. **Capsule budget behaviour** (`bench/results/truncation.json`): at 6000 chars a
   4,067-character runbook survives intact (3,915 chars), an 8,142-character one is
   cut to 6,056 and loses its end marker and tail heading. At 1,200 chars everything
   ≥2,000 characters loses the tail. Truncation is recorded by the app
   (`capsule.truncated`, `marker_end_present`) but the runtime itself does not report
   how much of a skill it sent.
