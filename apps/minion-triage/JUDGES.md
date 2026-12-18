# For judges — verify MinionTriage in about 3 minutes

MinionTriage is a GitHub issue triage agent on the OpenMinion 0.1 Python
SDK (`openminion==0.1.25`), submitted for Cortensor Hackathon #5.
Everything below uses only numbers from actual runs recorded in
[`EVIDENCE.md`](EVIDENCE.md) — no estimates, no projections.

## Quantitative summary (measured)

| Item | Measured value |
| --- | --- |
| Live run, 2026-12-15 | Full end-to-end run (fetch → classify → highlights → approval-gated save) against `openminion/openminion`, newest 3 open issues (#1170, #1171, #1173) |
| Model calls in that run | 40 Gemini API calls (Gemini 2.5 Flash, via the bundled OpenAI-compatible shim) |
| Outcome of that run | 1 of 3 issues classified cleanly (#1171, P2 / bug); the other 2 hit the runtime's intermittent structured-output judge refusals, were retried 3 times each, and were carried into the report as explicit "needs manual triage" fallback entries — no issue is silently dropped |
| Live run, 2026-12-09 | 4 issues classified; 326 Gemini API calls logged for the day |
| Offline tests | 7 passed (`pytest`, re-run 2026-12-15; no provider needed) |
| Demo video | 1 min 35 s, a real live run (`demo/demo.mp4`) |

## 3-minute verification path

1. **Watch the demo (≈1.5 min)** — [`demo/demo.mp4`](demo/demo.mp4):
   offline tests, then fetch → classify (including the retry ladder
   absorbing validation failures) → highlights → approval-gated save.
2. **Read the evidence (≈1 min)** — [`EVIDENCE.md`](EVIDENCE.md), plus the
   2026-12-15 run output
   [`evidence/triage-report-20261215.md`](evidence/triage-report-20261215.md)
   and its console log `evidence/run-log-20261215.txt`.
3. **Run the offline tests (≈0.5 min, after setup)** — in this folder:
   `pip install -e .` then `pytest`. Expected: 7 passed, no provider or
   API key needed.

For design and upstream SDK findings, see
[`BUILDING_BLOCKS_TESTED.md`](BUILDING_BLOCKS_TESTED.md) and
[`WHAT_WE_LEARNED.md`](WHAT_WE_LEARNED.md).
