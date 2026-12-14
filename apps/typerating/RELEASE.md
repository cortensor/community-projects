# Release notes

## v0.1.0 — 2026-12

- Check-ride with six manoeuvres (tool call, tool chain, structured output, session resume, subagent delegation, denied write tool), plus two session follow-ups: one `Agent` with two runs (control) and `run(thread_id=)` (workaround).
- Three arms per manoeuvre: stock OpenMinion SDK, SDK behind a `question_quote` schema shim, and a raw OpenAI-compatible loop with no SDK.
- Wiretap proxy that records every model request with a trial tag, so a card can count requests and prompt tokens per user turn.
- Card builder with per-variant fault attribution (runtime vs model).
- Examiner agent (OpenMinion `Agent` with read-only tools and one approval-gated `record_verdict` tool) that writes the builder verdict, followed by a number-grounding check.
- `--first` to resume an interrupted ride; infrastructure failures are kept apart in `results_infra_errors.jsonl`.
- Offline unit tests (no model, no network).
