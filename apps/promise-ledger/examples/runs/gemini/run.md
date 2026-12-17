# Live Run Evidence: `gemini` (`gemini-3.5-flash-lite`)

- **Date:** `2026-12-16`
- **Preset / Endpoint:** `gemini` (`https://generativelanguage.googleapis.com/v1beta/openai`)
- **Configured Model:** `gemini-3.5-flash-lite` *(Note: `AgentRunResult.metadata["model"]` in OpenMinion `0.1.27` reports `"brain-orchestrator"` rather than the provider model ID; `gemini-2.5-flash` returned HTTP `404` for new Google AI Studio keys on this date.)*
- **Runtime Version:** `openminion==0.1.27` on Windows 10 Pro (`10.0.19045`), Python `3.14.7`

## 1. Ingestion & Grounded Reconciliation (`ingest`)

Command:
```powershell
python -m promise_ledger ingest examples/corpus --preset gemini --yes
```

All 4 corpus notes extracted cleanly with server-side grounding and closure/subject reconciliation (`reject=0`, dateless `2026-W50` remark safely routed to `needs_human:new_without_due`):

| Note ID | Metadata `llm_calls_count` | Metadata `total_input_tokens_used` | Metadata `turn_duration_ms` | Grounded Plan Result |
|---|---|---|---|---|
| `2026-W48` | `2` | `4288` | `3144` | `accept=4 reject=0 needs_human=0` (`new c-01..c-04`) |
| `2026-W49` | `2` | `4602` | `2853` | `accept=3 reject=0 needs_human=0` (`move c-01`, `done c-04`, `new c-05`) |
| `2026-W50` | `2` | `4553` | `4600` | `accept=1 reject=0 needs_human=1` (`move c-01 -> 2026-12-18`; `new_without_due` withheld non-scheduled `docs-lead` re-link remark) |
| `2026-W51` | `2` | `4539` | `3786` | `accept=2 reject=0 needs_human=0` (`restate c-01 due=2026-12-11`, `move c-05 -> 2026-12-21`) |

## 2. Live Board vs Golden Offline Board (`board --as-of 2026-12-16`)

See [`board.md`](./board.md) and [`board.json`](./board.json).

- **Exact 1:1 parity with the recorded golden baseline (`open_count=4`, `flagged=4`):**
  1. `[CONFLICT] c-01` (`release-lead`, authoritative ledger due `2026-12-18` vs restated `2026-12-11`)
  2. `[OVERDUE] c-03` (`docs-lead`, due `2026-12-11`, `5d` past `2026-12-16`)
  3. `[MOVED] c-05` (`backend-lead`, moved `1x`: `2026-12-18 -> 2026-12-21`)
  4. `[SILENT] c-02` (`infra-lead`, due `2026-12-22`, last seen `2026-W48`)
- `c-04` (`qa-lead`) closed cleanly as `done` in `2026-W49`, and `2026-W50`'s non-scheduled re-link remark stayed safely gated under `needs_human:new_without_due` instead of polluting the ledger.

## 3. Cross-Runtime Memory Handover (`handover`)

See [`handover.json`](./handover.json):

- `"exported_records": 9`
- `"upstream_import_succeeded": false`
- `"upstream_error": "IntegrityError: FOREIGN KEY constraint failed"`
- `"rebuilt_from_ledger": true`
- `"target_active_count": 4`
- `"open_count": 4`
- `"partial_import_records": 0`

## 4. Three-Layer Memory Attribution (`attribute`)

See [`attribution.md`](./attribution.md). Running each open commitment in its own isolated session scope yielded `4/4` **`consistent`** rows (`c-01`, `c-02`, `c-03`, `c-05`) with `Context Records = 1`, `Truncated = false`, and exact model due-date matches.

*Live SDK finding during testing:* queries containing `"current"` triggered OpenMinion's `freshness_classify` refusal (`"I couldn't provide resources and an exact date"`); wording the query around `"From saved session memory, what is the recorded due date..."` avoided false web-freshness gating.

## 5. Approval-Gated Dangerous Tool (`nudge`)

- **Deny path (default):** Gemini proposed `write_nudge(commitment_id="c-01", ...)`; `approval_callback` returned `allowed=false` (`approval_id="call_628de3aaa35d45e3a7089ea889fd7ad6_1"`); OpenMinion aborted with `"ledger: Confirmation denied. The action was not run."`; `outbox/` remained empty (`0` files).
- **Allow path (`--allow`):** Gemini called `write_nudge(commitment_id="c-01", ...)`; `approval_callback` approved (`allowed=true`, `approval_id="call_580036269395451114"`); `outbox/c-01.md` was written atomically (copied to [`nudge_c-01.md`](./nudge_c-01.md)).

## 6. Streaming Q&A (`ask`)

Command:
```powershell
python -m promise_ledger ask "Which due date is authoritative for c-01 and why is there a conflict?" --preset gemini
```

- **Status stream:** `working` -> `analyzing: Preparing turn...` -> `analyzing: Loading memory context...` -> `analyzing: Loading session history...` -> `working` -> `respond` -> `completed`.
- **Parsed answer (`ask_streaming` via `envelope.parse_reply`, `envelope_kind="respond_json"`, `unverified_dates=[]`):**
  > The authoritative due date for c-01 is December 18, 2026. There is a conflict because the ledger entry also records a conflicted restated due date of December 11, 2026.

*Live SDK findings during testing:* `gemini-3.5-flash-lite` under OpenMinion `0.1.27` intermittently emits `[respond(...)]`, raw `{"answer": ..., "freshness": ...}`, or a bare `task_update` tool-call JSON array; `src/promise_ledger/envelope.py` normalizes all of those shapes cleanly and `ask.py` retries once on bare `task_update`-only emissions before answer-date verification runs against SQLite commitments.
