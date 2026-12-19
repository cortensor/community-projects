# Project Status

- **Project:** `repro-scribe` (`v0.4.0`), MIT
- **OpenMinion SDK:** `>=0.1.23,<0.1.28`; tested on 0.1.23 and 0.1.27 (CI matrix)
- **Status:** active. 33 offline tests pass (`pytest -q`, no key, no network, venv activated or not) on OpenMinion 0.1.23 and 0.1.27 (the CI workflow runs both). Probe 13/13 offline. 9-case benchmark on real OpenMinion 0.1.27 failures (bench/RESULTS.md; run 3 on the final code: 4/4 duplicate calls right, 0 of 9 reports rejected). Dedup benchmark: 18 failures, 34 runs with hold-outs, against keyword and single-model baselines (bench/dedup/). Real runs on Gemini (19 Nov) and a complete Cortensor Portal run (20 Nov).

## Implemented
- Reproduces a failing command in a fresh temp directory with an empty OpenMinion home (allow-listed programs only, no shell, 60 s timeout).
- Captures versions and platform; searches the target repo's issues for duplicates (public GitHub API, no auth).
- Writes a structured `BugReport` and cross-checks it against the recorded tool calls; overclaiming reports are saved as `*.REJECTED.md`.

- Portal gateway with routing, retries, circuit breaker and a request-id ledger; offline loopback model. Also a standalone tool: `repro-scribe-gateway`.
- Duplicate-hunter sub-agents with 2-model consensus; Handoff to a needs-info peer; approval-gated publisher; MemoryBundle dedup.
- `repro-scribe probe`: 13 building-block checks.

## Upstream
- openminion#811 (long `Agent(instructions=...)` cut at the identity budget with nothing shown to the caller; in our test after ~865 characters, the budget depends on purpose): filed from finding F3, acknowledged and assigned to us.
- openminion#812 (bounded fix, refs #811): **merged** into OpenMinion `dev` on 27 Nov 2026 (merge commit `0d08e96`, all checks green). #811 stays open by maintainer choice for the caller-facing part.
- openminion#855 (refs existing issue #567, reply body kept exact, speaker moved to metadata): source changes accepted by the maintainer on 24 Nov; merge held on their code-size policy decision.

## Known issues / next
- Free-tier limits: Groq answers 413 on the default tool set (finding F1); Gemini flash-lite through `--backend openai` is the tested path.
- Dedup recall: run 3 found 4 of 6 known duplicates as DUP, one more as RELATED, and missed #573 (bench/RESULTS.md); the dedup benchmark shows the same trade: consensus gives up recall for no false duplicates.
- Upstream: F12 (`status tools` leaves a daemon running) and F13 (INFO logs on `tasks list`, with a proposed fix), found by the benchmark; reported as openminion#1289 and openminion#1290.
- Portal: slow (minutes per turn) and 502s on model-output errors (F10); the gateway retries and reroutes. On 18 Dec a new run timed out (41 min, 10 requests, 4 answered) and a dedup run got 2 answers in 51 attempts (bench/dedup/runs/2026-12-18-portal/NOTE.md); the 20 Nov run is the complete one.
