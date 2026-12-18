# Live run evidence

MinionTriage is not a mock-up: it has been run end-to-end, repeatedly,
against a real repository (`openminion/openminion`) with a real model
(Gemini 2.5 Flash, via the bundled OpenAI-compatible shim).

## Runs

| Date | Target | Result |
| --- | --- | --- |
| 2026-12-09 | `openminion/openminion`, newest open issues | Full runs completed (fetch → classify → highlights → approval-gated save). Output: [`triage-report.md`](triage-report.md) (4 issues classified). 326 Gemini API calls logged for the day. |
| 2026-12-15 | `openminion/openminion`, newest 3 open issues (#1170, #1171, #1173) | Full run completed again on the then-current issues. Output: [`evidence/triage-report-20261215.md`](evidence/triage-report-20261215.md); console log: [`evidence/run-log-20261215.txt`](evidence/run-log-20261215.txt). 40 Gemini API calls in this run. |

In the 2026-12-15 run, one issue (#1171) classified cleanly as P2/bug;
the other two hit the runtime's intermittent structured-output judge
refusals, were retried three times each, and were carried into the report
as explicit "needs manual triage" fallback entries — a run never silently
drops an issue (see `STATUS.md` / `WHAT_WE_LEARNED.md`).

## Tests

Offline test suite re-run on 2026-12-15: **7 passed** (`pytest`, no
provider needed).

## Demo

[`demo/demo.mp4`](demo/demo.mp4) (1 min 35 s) is a screen recording of a
real live run: offline tests, then fetch → classify (including the retry
ladder absorbing validation failures) → highlights → approval-gated save.
