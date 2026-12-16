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

All 4 corpus notes extracted on the first pass (`reject=0`, `needs_human=0`):

| Note ID | Metadata `llm_calls_count` | Metadata `total_input_tokens_used` | Metadata `turn_duration_ms` | Grounded Plan Result |
|---|---|---|---|---|
| `2026-W48` | `2` | `4296` | `3546` | `accept=4 reject=0 needs_human=0` (`new c-01..c-04`) |
| `2026-W49` | `2` | `4653` | `3213` | `accept=3 reject=0 needs_human=0` (`move c-01`, `done c-04`, `new c-05`) |
| `2026-W50` | `2` | `4606` | `2988` | `accept=2 reject=0 needs_human=0` (`move c-01 -> 2026-12-18`, `new c-06 due=none`) |
| `2026-W51` | `2` | `4670` | `3034` | `accept=2 reject=0 needs_human=0` (`restate c-01 due=2026-12-11`, `move c-05 -> 2026-12-21`) |

## 2. Live Board vs Golden Offline Board (`board --as-of 2026-12-16`)

See [`board.md`](./board.md) and [`board.json`](./board.json).

- **All 4 expected flags matched the golden baseline** with exact verbatim quotes from the notes:
  1. `[CONFLICT] c-01` (`release-lead`, authoritative ledger due `2026-12-18` vs restated `2026-12-11`)
  2. `[OVERDUE] c-03` (`docs-lead`, due `2026-12-11`, `5d` past `2026-12-16`)
  3. `[MOVED] c-05` (`backend-lead`, moved `1x`: `2026-12-18 -> 2026-12-21`)
  4. `[SILENT] c-02` (`infra-lead`, due `2026-12-22`, last seen `2026-W48`)
- **Delta vs recorded golden fixture (known limitation — extraction precision miss):** live Gemini also extracted `c-06` (`due=none`) from the `2026-W50` note sentence `"The draft runbook was not found in the shared folder; docs-lead will re-link it after sync."` (`open_count=5` live vs `4` in the recorded golden fixture; `tests/test_attribution_rerun.py` tests the 4-item golden corpus). Although the quote is verbatim-grounded, treating a non-scheduled re-link remark as a tracked commitment is an extraction precision miss (unscheduled items remain unflagged on `board.md`).

## 3. Cross-Runtime Memory Handover (`handover`)

See [`handover.json`](./handover.json):

- `"exported_records": 9`
- `"upstream_import_succeeded": false`
- `"upstream_error": "IntegrityError: FOREIGN KEY constraint failed"`
- `"rebuilt_from_ledger": true`
- `"target_active_count": 6`

## 4. Three-Layer Memory Attribution (`attribute`)

See [`attribution.md`](./attribution.md). Running each open commitment in its own isolated session scope yielded `5/5` **`consistent`** rows with `Context Records = 1`, `Truncated = false`, and exact model due-date matches across `c-01..c-06`.

*Live SDK finding during testing:* queries containing `"current"` triggered OpenMinion's `freshness_classify` refusal (`"I couldn't provide resources and an exact date"`); wording the query around `"From saved session memory, what is the recorded due date..."` avoided false web-freshness gating.

## 5. Approval-Gated Dangerous Tool (`nudge`)

- **Deny path (`allow=False`):** Gemini proposed `write_nudge(commitment_id="c-01", ...)`; `approval_callback` returned `allowed=false`; OpenMinion aborted with `"ledger: Confirmation denied. The action was not run."`; `outbox/` remained empty (`0` files).
- **Allow path (`--allow`):** Gemini called `write_nudge(commitment_id="c-01", ...)`; `approval_callback` approved (`allowed=true`, `approval_id="call_15942780283278869007"`); `outbox/c-01.md` was written cleanly (copied to [`nudge_c-01.md`](./nudge_c-01.md)).

## 6. Streaming Q&A (`ask`)

Command:
```powershell
python -m promise_ledger ask "Which due date is authoritative for c-01 and why is there a conflict?" --preset gemini
```

- **Status stream (`stderr`):** `working` -> `analyzing: Preparing turn...` -> `analyzing: Loading memory context...` -> `analyzing: Loading session history...` -> `working` -> `completed`.
- **Grounded `final_text` (`stdout`):**
  > The authoritative due date for c-01 is December 18, 2026 (`2026-12-18`).
  >
  > There is a conflict because the ledger also records a restated due date of December 11, 2026 (`2026-12-11`), reflecting a prior or alternative schedule proposal that differs from the official authoritative deadline.

*Live SDK finding:* OpenMinion's internal console channel logger prints the raw Brain `task_update` fence before `[//]: # (task_update: start)` during `submit_turn`; `ask.py` strips that internal prefix from `StreamResult.final_text`.
